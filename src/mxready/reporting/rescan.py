"""Explain an explicit report pair without changing scan results or CI policy."""

from __future__ import annotations

from dataclasses import dataclass, field

from mxready.i18n import DEFAULT_LANGUAGE, tr
from mxready.models import Finding, ScanReport
from mxready.reporting.comparison import ReportDifference, compare_reports, new_blockers
from mxready.reporting.migration import migration_tasks, verification_advice
from mxready.reporting.source import describe_source
from mxready.sanitize import bounded_field

PAGE_SIZE = 8
GROUPS = ("changes", "added", "removed", "retained", "blockers")


@dataclass(frozen=True)
class Rescan:
    baseline: ScanReport
    current: ScanReport
    difference: ReportDifference = field(init=False)
    regressions: tuple[Finding, ...] | None = field(init=False)

    def __post_init__(self) -> None:
        diff = compare_reports(self.baseline, self.current)
        object.__setattr__(self, "difference", diff)
        # A missing digest or different conditions preclude a strict baseline judgement.
        regressions = (
            tuple(new_blockers(self.baseline, self.current))
            if diff.conditions_status == "same" and self.baseline.scan_id != self.current.scan_id
            else None
        )
        object.__setattr__(self, "regressions", regressions)

    def summary(self, language: str = DEFAULT_LANGUAGE, *, highlight: bool = True) -> str:
        def t(zh: str, en: str) -> str:
            return tr(language, zh, en)

        diff = self.difference
        added, removed, retained = len(diff.added), len(diff.removed), len(diff.retained)
        levels = sum(c.severity_changed for c in diff.changes)
        counts = sum(c.count_changed for c in diff.changes)
        rows = [
            t(
                f"静态重扫 · 新增 {added} · 消失 {removed} · 保留 {retained}",
                f"Static rescan · added {added} · removed {removed} · retained {retained}",
            ),
            t(
                f"保留项中级别变化 {levels}，次数变化 {counts}，两者可重叠。",
                f"Within retained: severity {levels}, count {counts}. These can overlap.",
            ),
        ]
        if self.baseline.scan_id == self.current.scan_id:
            rows.append(
                t(
                    "两边是同一次扫描，不能据此评估改动。",
                    "Both sides are the same scan. No changes can be assessed.",
                )
            )
        elif self.regressions is None:
            fields = ", ".join(d.field for d in diff.condition_differences)
            if diff.condition_warnings:
                fields += t(" 规则集摘要缺失", " digest missing")
            rows.append(
                t(
                    f"分析条件不同或未知（{diff.conditions_status} · {fields.strip()}）。"
                    "只能浏览差异，不能归因于修改。请统一扫描条件后重扫。",
                    f"Conditions {diff.conditions_status} ({fields.strip()}). "
                    "Do not attribute differences to edits. Align the settings and rescan.",
                )
            )
        else:
            n = len(self.regressions)
            rows.append(
                t(
                    f"分析条件一致 · 新增或命中次数增加的阻塞组 {n}",
                    f"Same conditions · New or increased blocker groups: {n}",
                )
            )
        before, after = self.baseline.coverage, self.current.coverage
        if before is None or after is None:
            rows.append(t("缺少扫描范围记录，请核对输入。", "Coverage unknown. Check the inputs."))
        elif (
            before.analyzed_files != after.analyzed_files
            or before.excluded_directories != after.excluded_directories
            or before.skipped_by_reason != after.skipped_by_reason
            or before.files_by_type != after.files_by_type
        ):
            files = f"{before.analyzed_files} → {after.analyzed_files}"
            excluded = f"{before.excluded_directories} → {after.excluded_directories}"
            rows.append(
                t(
                    f"范围变化，分析文件 {files}，排除目录 {excluded}。请核对文件类型和跳过原因。",
                    f"Scope changed. Files {files}, excluded directories {excluded}. "
                    "Check file types and skipped files.",
                )
            )
        if diff.source_warnings:
            rows.append(
                t(
                    "请核对来源，含工作区修改或来源不完整的报告不能只按提交号判断。",
                    "Check source provenance. A commit alone cannot identify these inputs.",
                )
            )
        rows.append(
            t(
                "消失不等于已修复。请核对改名、排除项和扫描范围。",
                "Removal is not proof of a fix. Check renames, exclusions and scan scope.",
            )
        )
        if highlight:
            if self.regressions:
                rows.append(
                    t("优先复核阻塞", "Review blocker") + " · " + _location(self.regressions[0])
                )
            elif diff.added:
                rows.append(t("新增", "Added") + " · " + _location(diff.added[0]))
            elif diff.changes:
                change = diff.changes[0]
                rows.append(t("变化", "Changed") + " · " + _location(change.after, change.before))
            elif diff.removed:
                rows.append(t("消失", "Removed") + " · " + _location(diff.removed[0]))
            if tasks := migration_tasks(self.current):
                number, item = tasks[0].entries[0]
                rows.append(
                    t("当前计划首项", "First planned task") + f" · #{number} " + _location(item)
                )
        rows.append(verification_advice(self.current, language))
        return "\n".join(rows)

    def items(
        self, group: str, language: str = DEFAULT_LANGUAGE
    ) -> list[tuple[str, Finding, Finding | None]]:
        """Group with stable tags for both terminal output and MCP pagination."""

        def t(zh: str, en: str) -> str:
            return tr(language, zh, en)

        if group not in GROUPS:
            raise ValueError(t("未知差异分组。", "Unknown comparison group."))
        diff = self.difference
        items: list[tuple[str, Finding, Finding | None]] = []
        if group == "blockers":
            if self.regressions is None:
                raise ValueError(
                    t(
                        "需要两次分析条件一致的扫描。",
                        "Two scans with identical conditions required.",
                    )
                )
            items.extend(("new/increased", f, None) for f in self.regressions)
        if group in {"changes", "added"}:
            items.extend(("added", f, None) for f in diff.added)
        if group == "changes":
            items.extend(("changed", c.after, c.before) for c in diff.changes)
        if group in {"changes", "removed"}:
            items.extend(("removed", f, None) for f in diff.removed)
        if group == "retained":
            items.extend(("retained", f, None) for f in diff.retained)
        return items

    def render(
        self, group: str = "changes", page: int = 1, language: str = DEFAULT_LANGUAGE
    ) -> str:
        """Provide only metadata and paths for the baseline, never its evidence or local path."""

        def t(zh: str, en: str) -> str:
            return tr(language, zh, en)

        items = self.items(group, language)
        pages = max(1, (len(items) + PAGE_SIZE - 1) // PAGE_SIZE)
        if not 1 <= page <= pages:
            raise ValueError(t(f"对比页码范围为 1–{pages}。", f"Comparison page range: 1–{pages}."))
        rows = [self.summary(language, highlight=False)]
        for side, report in (
            (t("基线", "Baseline"), self.baseline),
            (t("当前", "Current"), self.current),
        ):
            source = describe_source(report, language)
            scope = report.coverage
            coverage = (
                t(f"{scope.analyzed_files} 个文件", f"{scope.analyzed_files} files")
                if scope
                else t("范围未知", "coverage unknown")
            )
            rows.append(
                f"{side} · {report.scan_id} @ {report.repository.commit[:12]} · "
                f"{source.label} · {coverage}"
            )
        rows.append(f"{group} · {page}/{pages}")
        numbers = {
            (f.rule_id, f.relative_path, f.severity): i
            for i, f in enumerate(self.current.findings, 1)
        }
        start = (page - 1) * PAGE_SIZE
        for label, item, old in items[start : start + PAGE_SIZE]:
            # Only current positions can be looked up using finding_detail.
            index = numbers.get((item.rule_id, item.relative_path, item.severity))
            number = f"#{index}" if index else t("基线", "baseline")
            label = t(
                {
                    "new/increased": "新增或增加",
                    "added": "新增",
                    "changed": "变化",
                    "removed": "消失",
                    "retained": "保留",
                }[label],
                label,
            )
            rows.append(f"{label} · {number} {_location(item, old)}")
        return "\n".join(rows)


def _location(item: Finding, old: Finding | None = None) -> str:
    path = bounded_field(item.relative_path, 320)
    rule = bounded_field(item.rule_id, 100)
    delta = f"{item.severity.value} ×{item.count}"
    if old is not None:
        delta = f"{old.severity.value} ×{old.count} → {delta}"
    return f"{rule} {path}:{item.line_start} · {delta}"
