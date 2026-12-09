from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from mxready import __version__
from mxready.models import (
    AnalysisWarning,
    Finding,
    FindingOccurrence,
    MigrationChecklistItem,
    RepositorySnapshot,
    ScanReport,
    ScanSource,
    ScanStatus,
    Severity,
    VerificationStatus,
    calculate_static_status,
    summarize_findings,
)
from mxready.repository.identity import parse_repository_url
from mxready.scanning.facts import extract_project_facts
from mxready.scanning.indexer import FileIndex, build_file_index
from mxready.scanning.path_context import apply_path_context
from mxready.scanning.regex_process import RegexWorkerCache
from mxready.scanning.rule_engine import evaluate_rules, prefilter_status
from mxready.scanning.rule_loader import RuleCatalog
from mxready.scanning.toolchain import apply_toolchain_profile


class ScanAnalyzer:
    def __init__(
        self,
        catalog: RuleCatalog,
        providers: Mapping[str, str] | None = None,
        *,
        max_findings: int = 10_000,
        rule_timeout_seconds: float = 30,
        enable_prefilter: bool = True,
        reuse_regex_worker: bool = False,
    ) -> None:
        self.catalog = catalog
        self.providers = providers
        self.max_findings = max_findings
        self.rule_timeout_seconds = rule_timeout_seconds
        self.enable_prefilter = enable_prefilter
        self._regex_workers = RegexWorkerCache() if reuse_regex_worker else None

    def close(self) -> None:
        if self._regex_workers is not None:
            self._regex_workers.close()

    def analyze(
        self,
        repository_root: Path,
        *,
        repository_url: str,
        commit: str,
        scan_id: UUID,
        stage_callback: Callable[[ScanStatus], None],
        source: ScanSource | Callable[[FileIndex], ScanSource] | None = None,
    ) -> ScanReport:
        stage_callback(ScanStatus.INDEXING)
        index = build_file_index(repository_root)
        if callable(source):
            source = source(index)

        stage_callback(ScanStatus.ANALYZING)
        facts = extract_project_facts(index)
        comment_warnings: list[AnalysisWarning] = []
        findings = evaluate_rules(
            self.catalog,
            index,
            facts,
            max_findings=self.max_findings,
            timeout_seconds=self.rule_timeout_seconds,
            enable_prefilter=self.enable_prefilter,
            worker_cache=self._regex_workers,
            analysis_warnings=comment_warnings,
        )
        # 路径上下文先于工具链画像生效：测试/示例/文档路径上的命中先封顶为提示，
        # 工具链画像随后只需处理交付路径，避免出现"从 blocker 降为 warning"
        # 这种对一条早已是提示的 finding 的错误说明。
        findings, path_warnings = apply_path_context(findings)
        # 严重级别取决于"项目是否已接入 MXMACA 兼容层"这一前提；工具链画像要在
        # 汇总之前生效，否则 summary 计数与 findings 的级别会对不上。
        findings, toolchain_warnings = apply_toolchain_profile(findings, facts)
        findings = _aggregate_findings(findings)
        summary = summarize_findings(findings)
        identity = parse_repository_url(repository_url, self.providers)

        return ScanReport(
            scan_id=scan_id,
            repository=RepositorySnapshot(
                provider=identity.provider,
                owner=identity.owner,
                name=identity.name,
                url=identity.clone_url.removesuffix(".git"),
                commit=commit,
            ),
            tool_version=__version__,
            ruleset_version=self.catalog.version,
            ruleset_digest=self.catalog.digest,
            extra_ruleset_version=self.catalog.extra_version,
            analysis_config={
                "scanner_revision": 2,
                "max_findings": self.max_findings,
                "rule_timeout_seconds": self.rule_timeout_seconds,
                "index_max_files": 10_000,
                "index_max_file_bytes": 1_048_576,
                # 记录实际生效状态而非配置意图：解析器探测失败时为 "unavailable"。
                "prefilter": prefilter_status() if self.enable_prefilter else "off",
            },
            scanned_at=datetime.now(UTC),
            summary=summary,
            findings=findings,
            coverage=index.coverage,
            source=(
                source.model_copy(
                    update={
                        "input_digest": "sha256:"
                        + hashlib.sha256(
                            json.dumps(
                                [(f.relative_path, f.sha256) for f in index.files],
                                ensure_ascii=False,
                                separators=(",", ":"),
                            ).encode("utf-8")
                        ).hexdigest()
                    }
                )
                if source is not None
                else None
            ),
            migration_checklist=_build_migration_checklist(findings),
            analysis_warnings=[
                AnalysisWarning(
                    code=warning.code,
                    relative_path=warning.relative_path,
                    message=warning.message,
                )
                for warning in index.warnings
            ]
            + (
                [
                    AnalysisWarning(
                        code="NO_ANALYZABLE_SOURCE",
                        message="没有可分析的源码或配置文件；零命中不代表兼容性通过。",
                    )
                ]
                if not index.files
                else []
            )
            + comment_warnings
            + path_warnings
            + toolchain_warnings,
            static_status=calculate_static_status(summary),
            verification_status=VerificationStatus.NOT_RUN,
        )


def _aggregate_findings(findings: list[Finding]) -> list[Finding]:
    """同一规则、文件和严重级别的命中合并为一条，并保留逐处证据。"""
    grouped: dict[tuple[str, str, Severity], list[Finding]] = defaultdict(list)
    for finding in findings:
        grouped[finding.rule_id, finding.relative_path, finding.severity].append(finding)

    result: list[Finding] = []
    for group in grouped.values():
        first = group[0]
        occurrences = [
            occurrence
            for finding in group
            for occurrence in (
                finding.occurrences
                or [
                    FindingOccurrence(
                        line_start=finding.line_start,
                        line_end=finding.line_end,
                        evidence=finding.evidence,
                    )
                ]
            )
        ]
        result.append(
            first.model_copy(
                update={
                    "count": sum(finding.count for finding in group),
                    "occurrences": occurrences,
                    "line_start": min(finding.line_start for finding in group),
                    "line_end": max(finding.line_end for finding in group),
                    "message": "\n".join(dict.fromkeys(finding.message for finding in group)),
                }
            )
        )
    return result


def _build_migration_checklist(findings) -> list[MigrationChecklistItem]:
    grouped: dict[str, dict[str, Any]] = {}
    for finding in findings:
        if finding.severity not in {Severity.BLOCKER, Severity.WARNING}:
            continue
        item = grouped.setdefault(
            finding.rule_id,
            {
                "title": finding.title,
                "action": finding.recommendation,
                "files": set(),
            },
        )
        item["files"].add(finding.relative_path)

    return [
        MigrationChecklistItem(
            rule_id=rule_id,
            title=item["title"],
            action=item["action"],
            affected_files=sorted(item["files"]),
        )
        for rule_id, item in grouped.items()
    ]
