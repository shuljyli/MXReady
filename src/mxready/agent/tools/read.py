"""Read-only tools: files, directory listing, text search, and report queries."""

from __future__ import annotations

import fnmatch
import os
from collections.abc import Callable
from pathlib import Path

from mxready.agent.tools.base import (
    SENSITIVE_NAMES,
    SKIP_DIRECTORIES,
    ToolError,
    WorkspaceGuard,
    int_argument,
    text_argument,
)
from mxready.i18n import tr
from mxready.models import ScanReport
from mxready.reporting.finding_detail import finding_detail
from mxready.reporting.source import describe_source
from mxready.sanitize import safe_text

MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_OUTPUT = 64 * 1024
MAX_SEARCH_FILE_BYTES = 1024 * 1024
MAX_SEARCH_FILES = 5000
MAX_RESULTS = 100
MAX_FINDINGS = 50


def _is_sensitive(name: str) -> bool:
    folded = name.casefold()
    return folded in SENSITIVE_NAMES or folded.startswith(".env")


def _read_text(path: Path, limit: int) -> str:
    try:
        size = path.stat().st_size
    except OSError as error:
        raise ToolError(f"Cannot stat {path.name}: {error}") from error
    if size > limit:
        raise ToolError(f"The file exceeds the {limit} byte limit")
    try:
        data = path.read_bytes()
    except OSError as error:
        raise ToolError(f"Cannot read {path.name}: {error}") from error
    if b"\x00" in data[:8192]:
        raise ToolError("Binary files are not supported")
    return data.decode("utf-8-sig", errors="replace")


def _bound(value: str, limit: int = MAX_OUTPUT) -> str:
    if len(value) <= limit:
        return value
    return value[:limit] + "\n[output truncated]"


class ReadFileTool:
    name = "read_file"
    description = "Read a UTF-8 text file inside the workspace, with optional line paging."
    parameters = {
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "Workspace-relative file path"},
            "offset": {"type": "integer", "minimum": 1, "description": "First line (1-based)"},
            "limit": {"type": "integer", "minimum": 1, "maximum": 2000},
        },
        "required": ["path"],
        "additionalProperties": False,
    }

    def __init__(self, guard: WorkspaceGuard) -> None:
        self.guard = guard

    def run(self, arguments: dict[str, object]) -> str:
        value = text_argument(arguments, "path")
        path = self.guard.resolve(value, must_exist=True)
        if not path.is_file():
            raise ToolError("The path is not a file")
        offset = int_argument(arguments, "offset", default=1, minimum=1, maximum=10_000_000)
        limit = int_argument(arguments, "limit", default=400, minimum=1, maximum=2000)
        lines = _read_text(path, MAX_FILE_BYTES).splitlines()
        selected = lines[offset - 1 : offset - 1 + limit]
        if not selected:
            return "(no lines in this range)"
        numbered = [
            f"{number:>6}  {safe_text(line)}" for number, line in enumerate(selected, start=offset)
        ]
        suffix = ""
        if offset - 1 + limit < len(lines):
            suffix = f"\n[file has {len(lines)} lines; page with offset]"
        return _bound("\n".join(numbered) + suffix)


class ListDirTool:
    name = "list_dir"
    description = "List workspace files and directories, skipping caches and virtualenvs."
    parameters = {
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "Workspace-relative directory"},
            "depth": {"type": "integer", "minimum": 1, "maximum": 3},
        },
        "additionalProperties": False,
    }

    def __init__(self, guard: WorkspaceGuard) -> None:
        self.guard = guard

    def run(self, arguments: dict[str, object]) -> str:
        value = text_argument(arguments, "path", required=False)
        path = self.guard.resolve(value, must_exist=True, default_root=True)
        if not path.is_dir():
            raise ToolError("The path is not a directory")
        depth = int_argument(arguments, "depth", default=2, minimum=1, maximum=3)
        entries: list[str] = []
        count = 0
        base_depth = len(path.parts)
        for root, directories, files in os.walk(path, followlinks=False):
            current = Path(root)
            directories[:] = sorted(
                name
                for name in directories
                if name.casefold() not in SKIP_DIRECTORIES
                and not _is_sensitive(name)
                and not (current / name).is_symlink()
            )
            level = len(current.parts) - base_depth
            for name in directories:
                if count >= 500:
                    break
                entries.append(f"d  {safe_text((current / name).relative_to(path).as_posix())}")
                count += 1
            for name in sorted(files):
                if count >= 500:
                    break
                if _is_sensitive(name):
                    continue
                target = current / name
                if target.is_symlink():
                    continue
                try:
                    size = target.stat().st_size
                except OSError:
                    continue
                entries.append(
                    f"f  {safe_text(target.relative_to(path).as_posix())} ({size} bytes)"
                )
                count += 1
            if level + 1 >= depth:
                directories[:] = []
            if count >= 500:
                break
        if not entries:
            return "(empty directory)"
        suffix = "\n[listing truncated]" if count >= 500 else ""
        return _bound("\n".join(entries) + suffix)


class SearchTextTool:
    name = "search_text"
    description = "Search workspace text files for a literal query (case-insensitive)."
    parameters = {
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "Literal text to find"},
            "glob": {"type": "string", "description": "Optional filename glob, e.g. *.py"},
            "max_results": {"type": "integer", "minimum": 1, "maximum": 100},
        },
        "required": ["query"],
        "additionalProperties": False,
    }

    def __init__(self, guard: WorkspaceGuard) -> None:
        self.guard = guard

    def run(self, arguments: dict[str, object]) -> str:
        query = text_argument(arguments, "query", limit=256)
        assert query is not None
        if not query:
            raise ToolError("The query must not be empty")
        pattern = text_argument(arguments, "glob", required=False, limit=256)
        if pattern and (".." in pattern or "/" in pattern or "\\" in pattern):
            raise ToolError("The glob must be a file name pattern")
        maximum = int_argument(arguments, "max_results", default=50, minimum=1, maximum=MAX_RESULTS)
        needle = query.casefold()
        results: list[str] = []
        scanned = 0
        seen = 0
        for root, directories, files in os.walk(self.guard.root, followlinks=False):
            current = Path(root)
            directories[:] = sorted(
                name
                for name in directories
                if name.casefold() not in SKIP_DIRECTORIES
                and not _is_sensitive(name)
                and not (current / name).is_symlink()
            )
            for name in sorted(files):
                if seen >= maximum:
                    break
                if _is_sensitive(name):
                    continue
                if pattern and not fnmatch.fnmatch(name, pattern):
                    continue
                target = current / name
                if target.is_symlink():
                    continue
                scanned += 1
                if scanned > MAX_SEARCH_FILES:
                    results.append("[search stopped after 5000 files]")
                    return _bound("\n".join(results))
                try:
                    if target.stat().st_size > MAX_SEARCH_FILE_BYTES:
                        continue
                    data = target.read_bytes()
                except OSError:
                    continue
                if b"\x00" in data[:8192]:
                    continue
                try:
                    lines = data.decode("utf-8-sig").splitlines()
                except UnicodeDecodeError:
                    continue
                relative = target.relative_to(self.guard.root).as_posix()
                for number, line in enumerate(lines, start=1):
                    if needle in line.casefold():
                        results.append(
                            f"{safe_text(relative)}:{number}: {safe_text(line.strip()[:300])}"
                        )
                        seen += 1
                        if seen >= maximum:
                            break
                if seen >= maximum:
                    break
            if seen >= maximum:
                break
        if not results:
            return "(no matches)"
        return _bound("\n".join(results))


class ReportSummaryTool:
    name = "report_summary"
    description = "Summarize the scan report currently open in the MXReady scan workspace."
    parameters = {"type": "object", "properties": {}, "additionalProperties": False}

    def __init__(self, report_provider: Callable[[], ScanReport | None], language: str) -> None:
        self.report_provider = report_provider
        self.language = language

    def run(self, arguments: dict[str, object]) -> str:
        del arguments
        report = self.report_provider()
        if report is None:
            return "No scan report is open. Switch to /scan, run a scan, then return to /code."
        summary = report.summary
        source = describe_source(report, self.language)
        snapshot = tr(
            self.language, "导出时快照，当前有效期未知", "export snapshot, current validity unknown"
        )
        lines = [
            f"repository: {safe_text(report.repository.owner)}/{safe_text(report.repository.name)}",
            f"url: {safe_text(report.repository.url)}",
            f"commit: {report.repository.commit}",
            f"scanned_at: {report.scanned_at.isoformat()}",
            f"static_status: {report.static_status.value}",
            f"verification_status ({snapshot}): {report.verification_status.value}",
            f"scan_id: {report.scan_id}",
            f"tool: {safe_text(report.tool_version[:100])} "
            f"ruleset: {safe_text(report.ruleset_version[:100])}",
            f"source: {safe_text(source.label)}",
            "findings: "
            f"total={summary.total_count} blocker={summary.blocker_count} "
            f"warning={summary.warning_count} info={summary.info_count}",
        ]
        lines.extend(f"source_warning: {safe_text(w)}" for w in source.warnings)
        if report.coverage is not None:
            lines.append(
                f"coverage: files={report.coverage.analyzed_files} "
                f"bytes={report.coverage.analyzed_bytes}"
            )
        if summary.top_blockers:
            lines.append("top_blockers:")
            lines.extend(f"  - {safe_text(item)}" for item in summary.top_blockers[:10])
        return _bound("\n".join(lines))


class FindingDetailTool:
    name = "finding_detail"
    description = (
        "Read evidence, occurrence lines and references for a 1-based finding number "
        "from search_findings or the user's #number. Use page to read further occurrences."
    )
    parameters = {
        "type": "object",
        "properties": {
            "number": {"type": "integer", "minimum": 1},
            "page": {"type": "integer", "minimum": 1},
        },
        "required": ["number"],
        "additionalProperties": False,
    }

    def __init__(self, report_provider: Callable[[], ScanReport | None], language: str) -> None:
        self.report_provider = report_provider
        self.language = language

    def run(self, arguments: dict[str, object]) -> str:
        report = self.report_provider()
        if report is None:
            return "No scan report is open. Switch to /scan, run a scan, then return to /code."
        number = int_argument(arguments, "number", default=0, minimum=1, maximum=10_000_000)
        page = int_argument(arguments, "page", default=1, minimum=1, maximum=10_000_000)
        try:
            return finding_detail(report, number, page, self.language)
        except ValueError as error:
            raise ToolError(str(error)) from error


class SearchFindingsTool:
    name = "search_findings"
    description = (
        "Search the open report. Use #number with finding_detail for evidence and references."
    )
    parameters = {
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "Text in title, rule, path, or message"},
            "severity": {
                "type": "string",
                "enum": ["blocker", "warning", "info"],
            },
            "rule": {"type": "string", "description": "Rule ID or prefix"},
            "max_results": {"type": "integer", "minimum": 1, "maximum": 50},
            "offset": {"type": "integer", "minimum": 0, "description": "Matching results to skip"},
        },
        "additionalProperties": False,
    }

    def __init__(self, report_provider: Callable[[], ScanReport | None]) -> None:
        self.report_provider = report_provider

    def run(self, arguments: dict[str, object]) -> str:
        report = self.report_provider()
        if report is None:
            return "No scan report is open. Switch to /scan, run a scan, then return to /code."
        query = text_argument(arguments, "query", required=False, limit=256) or ""
        severity = text_argument(arguments, "severity", required=False, limit=20)
        if severity is not None and severity not in {"blocker", "warning", "info"}:
            raise ToolError("severity must be blocker, warning, or info")
        rule = text_argument(arguments, "rule", required=False, limit=100)
        maximum = int_argument(
            arguments, "max_results", default=20, minimum=1, maximum=MAX_FINDINGS
        )
        needle = query.casefold()
        offset = int_argument(arguments, "offset", default=0, minimum=0, maximum=10_000_000)
        selected: list[str] = []
        matched = 0
        size = 0
        for number, finding in enumerate(report.findings, 1):
            if severity is not None and finding.severity.value != severity:
                continue
            if rule and not finding.rule_id.upper().startswith(rule.upper()):
                continue
            if (
                needle
                and not any(
                    needle in value.casefold()
                    for value in (
                        finding.rule_id,
                        finding.title,
                        finding.relative_path,
                        finding.message,
                        finding.evidence,
                        finding.recommendation,
                    )
                )
                and not any(needle in hit.evidence.casefold() for hit in finding.occurrences)
            ):
                continue
            matched += 1
            if matched <= offset:
                continue
            if len(selected) >= maximum:
                continue
            row = (
                f"#{number} [{finding.severity.value}] {finding.rule_id[:100]} "
                f"{finding.title[:160]} "
                f"@ {finding.relative_path[:300]}:{finding.line_start} (x{finding.count})\n"
                f"    {finding.message[:320]}\n    fix: {finding.recommendation[:320]}"
            )
            row = safe_text(row)
            if size + len(row) + 1 > MAX_OUTPUT - 200:
                maximum = len(selected)
                continue
            selected.append(row)
            size += len(row) + 1
        if not selected:
            return "(no matching findings)"
        end = offset + len(selected)
        more = f"; next offset={end}" if end < matched else ""
        header = f"showing {offset + 1}-{end} of {matched} matching findings{more}"
        return "\n".join([header, *selected])
