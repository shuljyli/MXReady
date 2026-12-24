"""Bounded evidence pages shared by the terminal and the optional assistant."""

from __future__ import annotations

from mxready.i18n import DEFAULT_LANGUAGE, tr
from mxready.models import ScanReport
from mxready.sanitize import safe_text

HITS_PER_PAGE = 10
REFERENCES_PER_PAGE = 5


def _clip(text: str, limit: int) -> str:
    value = safe_text(text[:limit]).replace("\n", r"\n").replace("\t", r"\t")
    return value[:limit] + ("…" if len(text) > limit or len(value) > limit else "")


def finding_detail(
    report: ScanReport, number: int, page: int = 1, language: str = DEFAULT_LANGUAGE
) -> str:
    """Numbers are 1-based positions in this report, independent of filters or sorting."""

    def t(zh: str, en: str) -> str:
        return tr(language, zh, en)

    if not report.findings:
        raise ValueError(t("报告没有发现。", "The report contains no findings."))
    total = len(report.findings)
    if not 1 <= number <= total:
        raise ValueError(t(f"发现编号范围为 1–{total}。", f"Finding number range: 1–{total}."))
    item = report.findings[number - 1]
    hits = item.occurrences
    refs = item.references
    pages = max(
        1,
        (len(hits) + HITS_PER_PAGE - 1) // HITS_PER_PAGE,
        (len(refs) + REFERENCES_PER_PAGE - 1) // REFERENCES_PER_PAGE,
    )
    if not 1 <= page <= pages:
        raise ValueError(t(f"详情页码范围为 1–{pages}。", f"Detail page range: 1–{pages}."))
    path = _clip(item.relative_path, 320)
    rows = [
        f"#{number}  {_clip(item.rule_id, 100)} v{item.rule_version}  "
        f"{item.severity.value}  ·  {page}/{pages}",
        _clip(item.title, 200),
        _clip(item.message, 800),
    ]
    if hits:
        distinct = len({hit.line_start for hit in hits})
        rows.append(
            t(
                f"{item.count} 次命中 · 已记录 {len(hits)} 次，涉及 {distinct} 个不同起始行",
                f"{item.count} hits · {len(hits)} recorded on {distinct} distinct starting lines",
            )
        )
        start = (page - 1) * HITS_PER_PAGE
        for hit in hits[start : start + HITS_PER_PAGE]:
            end = f"-{hit.line_end}" if hit.line_end != hit.line_start else ""
            rows.append(f"{path}:{hit.line_start}{end}  {_clip(hit.evidence, 440)}")
    elif page == 1:
        rows.append(
            t(
                f"{item.count} 次命中 · 旧报告仅保留聚合证据，未记录逐次位置。",
                f"{item.count} hits · aggregate only, individual locations unavailable.",
            )
        )
        rows.append(f"{path}:{item.line_start}  {_clip(item.evidence, 440)}")
    rows.append(t("建议", "Recommendation") + " · " + _clip(item.recommendation, 900))
    offset = (page - 1) * REFERENCES_PER_PAGE
    for ref in refs[offset : offset + REFERENCES_PER_PAGE]:
        rows.append(t("引用", "Reference") + f" · {_clip(ref.title, 150)}  {_clip(ref.url, 600)}")
    if page < pages:
        rows.append(t(f"下一页 {page + 1}/{pages}", f"Next page {page + 1}/{pages}"))
    return "\n".join(rows)
