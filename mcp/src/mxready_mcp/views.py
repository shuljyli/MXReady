"""Return structured pages using the same identities and policies as offline reports."""

from typing import Any

from mxready.i18n import tr
from mxready.models import ScanReport
from mxready.reporting.finding_detail import HITS_PER_PAGE, REFERENCES_PER_PAGE
from mxready.reporting.migration import TASKS_PER_PAGE, migration_tasks, verification_advice
from mxready.reporting.rescan import PAGE_SIZE, Rescan
from mxready.sanitize import bounded_field


def _window(page: int, size: int, pages: int) -> slice:
    if not 1 <= page <= pages:
        raise ValueError(f"Page must be between 1 and {pages}.")
    return slice((page - 1) * size, page * size)


def metadata(report: ScanReport) -> dict[str, Any]:
    return {
        "scan_id": str(report.scan_id),
        "repository": report.repository.model_dump(mode="json"),
        "ruleset_digest": report.ruleset_digest,
        "source": report.source.model_dump(mode="json") if report.source else None,
        "coverage": report.coverage.model_dump(mode="json") if report.coverage else None,
    }


def detail(report: ScanReport, number: int, page: int) -> dict[str, Any]:
    if not 1 <= number <= len(report.findings):
        raise ValueError("Use the original finding number returned by get_report.")
    finding = report.findings[number - 1]
    hits, refs = finding.occurrences, finding.references
    pages = max(
        1,
        (len(hits) + HITS_PER_PAGE - 1) // HITS_PER_PAGE,
        (len(refs) + REFERENCES_PER_PAGE - 1) // REFERENCES_PER_PAGE,
    )
    return {
        "scan_id": str(report.scan_id),
        "number": number,
        "page": page,
        "pages": pages,
        "rule_id": finding.rule_id,
        "rule_version": finding.rule_version,
        "severity": finding.severity.value,
        "file": finding.relative_path,
        "line_start": finding.line_start,
        "line_end": finding.line_end,
        "evidence": bounded_field(finding.evidence, 440),
        "occurrences": finding.count,
        "recorded_hits": len(hits),
        "hits": [
            {
                "line_start": h.line_start,
                "line_end": h.line_end,
                "evidence": bounded_field(h.evidence, 440),
            }
            for h in hits[_window(page, HITS_PER_PAGE, pages)]
        ],
        "recommendation": bounded_field(finding.recommendation, 900),
        "references": [
            r.model_dump(mode="json") for r in refs[_window(page, REFERENCES_PER_PAGE, pages)]
        ],
    }


def plan(report: ScanReport, page: int, language: str) -> dict[str, Any]:
    tasks = migration_tasks(report)
    pages = max(1, (len(tasks) + TASKS_PER_PAGE - 1) // TASKS_PER_PAGE)
    window = _window(page, TASKS_PER_PAGE, pages)
    return {
        **metadata(report),
        "total": len(tasks),
        "page": page,
        "pages": pages,
        "tasks": [
            {
                "rank": rank,
                "rule_id": task.first.rule_id,
                "rule_version": task.first.rule_version,
                "severity": task.first.severity.value,
                "category": task.first.category,
                "review": tr(language, *task.review.label),
                "files": task.files,
                "hits": task.hits,
                "finding_count": len(task.entries),
                "locations": [
                    {"number": n, "file": f.relative_path, "line": f.line_start, "count": f.count}
                    for n, f in task.entries[:3]
                ],
                "recommendation": bounded_field(task.first.recommendation, 900),
                "check": tr(language, *task.review.check),
            }
            for rank, task in enumerate(tasks[window], window.start + 1)
        ],
        "next_check": verification_advice(report, language),
        "verification_status": report.verification_status.value,
    }


def comparison(
    before: ScanReport, after: ScanReport, group: str, page: int, language: str
) -> dict[str, Any]:
    review = Rescan(before, after)
    diff = review.difference
    items = review.items(group, language)
    pages = max(1, (len(items) + PAGE_SIZE - 1) // PAGE_SIZE)
    numbers = {(f.rule_id, f.relative_path, f.severity): i for i, f in enumerate(after.findings, 1)}
    return {
        "baseline": metadata(before),
        "current": metadata(after),
        "conditions_status": diff.conditions_status,
        "different_fields": [d.field for d in diff.condition_differences],
        "counts": {
            "added": len(diff.added),
            "removed": len(diff.removed),
            "retained": len(diff.retained),
            "severity_changed": sum(c.severity_changed for c in diff.changes),
            "count_changed": sum(c.count_changed for c in diff.changes),
        },
        "new_blockers": len(review.regressions) if review.regressions is not None else None,
        "summary": review.summary(language, highlight=False),
        "group": group,
        "page": page,
        "pages": pages,
        "total": len(items),
        "items": [
            {
                "change": label,
                "number": numbers.get((f.rule_id, f.relative_path, f.severity)),
                "rule_id": f.rule_id,
                "file": f.relative_path,
                "line": f.line_start,
                "severity": f.severity.value,
                "count": f.count,
                "previous_severity": old.severity.value if old else None,
                "previous_count": old.count if old else None,
            }
            for label, f, old in items[_window(page, PAGE_SIZE, pages)]
        ],
    }
