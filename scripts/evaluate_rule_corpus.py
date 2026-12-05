"""Evaluate reviewed excerpts and context fixtures without downloading or executing code."""

import argparse
import hashlib
import json
import re
from collections import Counter
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, Literal
from uuid import uuid4

from pydantic import Field

from mxready.models import Finding, Severity, StrictModel
from mxready.resources import default_rules_directory
from mxready.scanning.analyzer import ScanAnalyzer
from mxready.scanning.facts import extract_project_facts
from mxready.scanning.indexer import build_file_index
from mxready.scanning.regex_process import RegexWorkerCache
from mxready.scanning.rule_engine import evaluate_rules
from mxready.scanning.rule_loader import load_rule_catalog

_SHA = r"^[a-f0-9]{40}$"
_SAFE_PATH = re.compile(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*")


class Project(StrictModel):
    commit: str = Field(pattern=_SHA)
    license: str = Field(min_length=1)
    license_url: str


class Source(StrictModel):
    path: str
    excerpt: str = Field(min_length=1)
    excerpt_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    source_blob_sha: str | None = Field(default=None, pattern=_SHA)
    source_lines: tuple[int, int] | None = None


class Signal(StrictModel):
    path: str
    rule_id: str
    severity: Severity
    count: int | None = Field(default=None, ge=1)


class Case(StrictModel):
    id: str = Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    repository: str | None = None
    files: list[Source] = Field(min_length=1)
    expected: list[Signal]
    final: list[Signal] | None = None
    forbidden: list[str]
    warnings: list[str] = Field(default_factory=list)
    review_note: str = Field(min_length=1)

    def expected_final(self) -> list[Signal]:
        return self.expected if self.final is None else self.final


class Manifest(StrictModel):
    schema_version: Literal[2]
    scope: str = Field(min_length=1)
    projects: dict[str, Project]
    cases: list[Case] = Field(min_length=1)


def _validate(manifest: Manifest, rules: set[str]) -> None:
    for repo, project in manifest.projects.items():
        if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo) or not project.license_url.startswith(
            f"https://github.com/{repo}/blob/{project.commit}/"
        ):
            raise ValueError(f"Unpinned repository or license link: {repo}")
    ids: set[str] = set()
    for case in manifest.cases:
        if case.id in ids:
            raise ValueError(f"Duplicate corpus case: {case.id}")
        ids.add(case.id)
        if case.repository is not None and case.repository not in manifest.projects:
            raise ValueError(f"Unknown repository: {case.id}")
        paths = {source.path for source in case.files}
        if len({path.casefold() for path in paths}) != len(case.files):
            raise ValueError(f"Duplicate source path: {case.id}")
        for source in case.files:
            if not _SAFE_PATH.fullmatch(source.path) or any(
                segment in {".", ".."} for segment in source.path.split("/")
            ):
                raise ValueError(f"Invalid source path: {case.id}")
            digest = hashlib.sha256(source.excerpt.encode("utf-8")).hexdigest()
            if digest != source.excerpt_sha256:
                raise ValueError(f"Excerpt digest mismatch: {case.id}:{source.path}")
            if case.repository is not None:
                if source.source_blob_sha is None or source.source_lines is None:
                    raise ValueError(f"Missing upstream evidence: {case.id}:{source.path}")
                start, end = source.source_lines
                if start < 1 or end - start + 1 != len(source.excerpt.splitlines()):
                    raise ValueError(f"Invalid source lines: {case.id}:{source.path}")
        for expected in (case.expected, case.expected_final()):
            keys = {(item.path, item.rule_id, item.severity) for item in expected}
            if len(keys) != len(expected) or any(key[0] not in paths for key in keys):
                raise ValueError(f"Duplicate mark or unknown path: {case.id}")
            marked_rules = {item.rule_id for item in expected}
            if marked_rules & set(case.forbidden) or (marked_rules | set(case.forbidden)) - rules:
                raise ValueError(f"Conflicting mark or unknown rule: {case.id}")


def _check(
    case: Case,
    phase: str,
    findings: list[Finding],
    result: dict[str, Any],
) -> None:
    expected = case.expected if phase == "raw" else case.expected_final()
    counts: Counter[tuple[str, str, Severity]] = Counter()
    levels: dict[tuple[str, str], set[Severity]] = {}
    for finding in findings:
        identity = finding.relative_path, finding.rule_id
        counts[(*identity, finding.severity)] += finding.count
        levels.setdefault(identity, set()).add(finding.severity)

    reviewed: set[tuple[str, str]] = set()
    for signal in expected:
        identity = signal.path, signal.rule_id
        reviewed.add(identity)
        label = f"{case.id}:{phase}:{signal.path}:{signal.rule_id}"
        actual = counts[(*identity, signal.severity)]
        if identity not in levels:
            result["false_negatives"].append(f"{label}:{signal.severity}")
        elif not actual:
            result["severity_changes"].append(f"{label}:expected {signal.severity}")
        elif signal.count is not None and actual != signal.count:
            result["count_changes"].append(f"{label}:{signal.severity}:{actual} != {signal.count}")

    expected_levels = {(item.path, item.rule_id, item.severity) for item in expected}
    for path, rule_id, severity in sorted(counts):
        label = f"{case.id}:{phase}:{path}:{rule_id}:{severity}"
        if rule_id in case.forbidden:
            result["false_positives"].append(label)
        elif (path, rule_id) not in reviewed:
            result["unreviewed"].append(label)
        elif (path, rule_id, severity) not in expected_levels:
            result["severity_changes"].append(f"{label}:unexpected severity")


_FAILURE_FIELDS = (
    "false_positives",
    "false_negatives",
    "severity_changes",
    "count_changes",
    "missing_warnings",
    "prefilter_mismatches",
)


def evaluate(manifest_path: Path) -> dict[str, Any]:
    manifest = Manifest.model_validate_json(manifest_path.read_text(encoding="utf-8"))
    catalog = load_rule_catalog(default_rules_directory())
    known_rules = {rule.id for rule in catalog.rules}
    _validate(manifest, known_rules)
    reviewed_rules = {
        rule
        for case in manifest.cases
        for rule in (*case.forbidden, *(item.rule_id for item in case.expected))
    }
    result: dict[str, Any] = {
        "cases": len(manifest.cases),
        "upstream_cases": sum(case.repository is not None for case in manifest.cases),
        "upstream_projects": len({case.repository for case in manifest.cases if case.repository}),
        "ruleset_digest": catalog.digest,
        **{field: [] for field in (*_FAILURE_FIELDS, "unreviewed")},
        "uncovered_rules": sorted(known_rules - reviewed_rules),
        "scope": manifest.scope,
    }
    with (
        TemporaryDirectory(prefix="mxready-corpus-") as temporary,
        closing(RegexWorkerCache()) as workers,
        closing(ScanAnalyzer(catalog, reuse_regex_worker=True)) as analyzer,
    ):
        for case in manifest.cases:
            root = Path(temporary) / case.id
            for source in case.files:
                destination = root / source.path
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_text(source.excerpt, encoding="utf-8", newline="\n")

            index = build_file_index(root)
            facts = extract_project_facts(index)
            raw = evaluate_rules(catalog, index, facts, worker_cache=workers)
            raw_without_prefilter = evaluate_rules(
                catalog, index, facts, worker_cache=workers, enable_prefilter=False
            )
            if raw != raw_without_prefilter:
                result["prefilter_mismatches"].append(case.id)
            repo = case.repository or "mxready-fixtures/context"
            project = manifest.projects.get(repo)
            report = analyzer.analyze(
                root,
                repository_url=f"https://github.com/{repo}",
                commit=project.commit if project else "0" * 40,
                scan_id=uuid4(),
                stage_callback=lambda _: None,
            )
            _check(case, "raw", raw, result)
            _check(case, "final", report.findings, result)
            actual_warnings = {warning.code for warning in report.analysis_warnings}
            result["missing_warnings"].extend(
                f"{case.id}:{code}" for code in case.warnings if code not in actual_warnings
            )
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--manifest",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "tests/fixtures/corpus/reviewed.json",
    )
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = evaluate(args.manifest)
    output = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(output, encoding="utf-8")
    print(output, end="")
    return int(any(result[field] for field in _FAILURE_FIELDS))


if __name__ == "__main__":
    raise SystemExit(main())
