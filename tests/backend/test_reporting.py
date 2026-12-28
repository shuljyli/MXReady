from __future__ import annotations

import xml.etree.ElementTree as ElementTree
from uuid import UUID

import pytest

from mxready.models import (
    AnalysisWarning,
    CompatibleAlternative,
    Finding,
    MigrationChecklistItem,
    ScanStatus,
    Severity,
    SourceReference,
    StaticStatus,
    VerificationStatus,
)
from mxready.reporting.badge import COLORS, render_badge
from mxready.reporting.html import render_html
from mxready.reporting.markdown import render_markdown
from mxready.reporting.sarif import render_sarif
from mxready.reporting.terminal import render_terminal_summary


def test_reports_include_commit_and_escape_untrusted_evidence(
    report_factory,
) -> None:
    report = report_factory(
        repository_name="unsafe-project",
        findings=[
            Finding(
                rule_id="MXR-PATH-001",
                rule_version=1,
                severity=Severity.WARNING,
                category="path",
                title="Unsafe <title> | table",
                relative_path="setup`bad.py",
                line_start=2,
                line_end=2,
                evidence="<script>alert(1)</script> | ```",
                message="Hard-coded <path>",
                recommendation="Make the path configurable.",
                references=[],
            )
        ],
        static_status=StaticStatus.WARNINGS,
    )

    markdown = render_markdown(report)
    badge = render_badge(report)

    assert report.repository.commit in markdown
    assert "<script>" not in markdown
    assert "<title>" not in markdown
    assert "\\| table" in markdown
    assert "静态扫描不能替代" in markdown
    assert "<script>" not in badge
    assert "warnings" in badge
    ElementTree.fromstring(badge)


def test_html_report_escapes_untrusted_content_and_unsafe_reference_urls(report_factory) -> None:
    report = report_factory(
        repository_name="unsafe-project",
        findings=[
            Finding(
                rule_id="MXR-PATH-001",
                rule_version=1,
                severity=Severity.WARNING,
                category="path",
                title="Unsafe <title> | table",
                relative_path="setup`bad.py",
                line_start=2,
                line_end=2,
                evidence="<script>alert(1)</script>",
                message="Hard-coded <path>",
                recommendation="Make the path configurable.",
                references=[SourceReference(title="Ref", url="javascript:alert(1)")],
            )
        ],
    )

    html_text = render_html(report)

    assert "<script>alert" not in html_text
    assert "&lt;script&gt;" in html_text
    assert "Unsafe &lt;title&gt;" in html_text
    assert '<a href="javascript' not in html_text
    assert "<li>Ref</li>" in html_text
    assert "javascript:alert(1)" not in html_text
    assert "静态扫描不能替代" in html_text


def test_html_report_handles_legacy_findings_and_coverage(report_factory) -> None:
    report = report_factory(
        findings=[_finding("MXR-LEGACY-001", Severity.BLOCKER).model_copy(update={"count": 3})],
    )

    html_text = render_html(report)

    assert report.coverage is None
    assert "旧报告未记录扫描范围" in html_text
    assert "旧报告仅保留聚合证据" in html_text
    assert "<script" not in html_text
    assert "<link" not in html_text
    assert "<img" not in html_text


def test_html_download_route_serves_printable_attachment(client, report_factory) -> None:
    report = _complete_report(client, report_factory)

    response = client.get(f"/api/scans/{report.scan_id}/report.html")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert response.headers["cache-control"] == "no-store"
    assert (
        f'filename="project-{report.repository.commit[:12]}-mxready.html"'
        in response.headers["content-disposition"]
    )
    assert response.text.lstrip().startswith("<!DOCTYPE html>")
    assert "<script" not in response.text


def test_markdown_contains_all_required_sections_and_grouped_findings(
    report_factory,
) -> None:
    report = report_factory(
        findings=[
            _finding("MXR-BLOCK-001", Severity.BLOCKER),
            _finding("MXR-WARN-001", Severity.WARNING),
            _finding("MXR-INFO-001", Severity.INFO),
        ],
        static_status=StaticStatus.BLOCKED,
    ).model_copy(
        update={
            "migration_checklist": [
                MigrationChecklistItem(
                    rule_id="MXR-BLOCK-001",
                    title="Review blocker",
                    action="Validate the build.",
                    affected_files=["setup.py"],
                )
            ],
            "analysis_warnings": [
                AnalysisWarning(
                    code="FILE_TOO_LARGE",
                    relative_path="large.py",
                    message="Skipped.",
                )
            ],
        }
    )

    markdown = render_markdown(report)

    for heading in [
        "## 扫描元数据",
        "## 结果摘要",
        "## 阻塞项",
        "## 警告",
        "## 提示",
        "## 迁移清单",
        "## 分析警告",
        "## 说明",
    ]:
        assert heading in markdown


@pytest.mark.parametrize(
    ("static_status", "verification_status", "expected_status"),
    [
        (StaticStatus.PASSED, VerificationStatus.NOT_RUN, "static-passed"),
        (StaticStatus.WARNINGS, VerificationStatus.NOT_RUN, "warnings"),
        (StaticStatus.BLOCKED, VerificationStatus.NOT_RUN, "blocked"),
        (StaticStatus.PASSED, VerificationStatus.VERIFIED, "verified"),
        (StaticStatus.PASSED, VerificationStatus.STALE, "verification-stale"),
        (StaticStatus.FAILED, VerificationStatus.NOT_RUN, "scan-failed"),
    ],
)
def test_badge_uses_fixed_status_and_color(
    report_factory,
    static_status: StaticStatus,
    verification_status: VerificationStatus,
    expected_status: str,
) -> None:
    badge = render_badge(
        report_factory(
            static_status=static_status,
            verification_status=verification_status,
        )
    )

    assert expected_status in badge
    assert COLORS[expected_status] in badge
    ElementTree.fromstring(badge)


def test_download_routes_use_safe_names_types_and_cache_headers(
    client,
    report_factory,
) -> None:
    report = _complete_report(client, report_factory)

    markdown = client.get(f"/api/scans/{report.scan_id}/report.md")
    json_response = client.get(f"/api/scans/{report.scan_id}/report.json")
    sarif = client.get(f"/api/scans/{report.scan_id}/report.sarif")
    assert sarif.status_code == 200
    assert sarif.headers["content-type"].startswith("application/sarif+json")
    assert sarif.headers["cache-control"] == "no-store"
    assert sarif.json()["version"] == "2.1.0"
    assert ".sarif" in sarif.headers["content-disposition"]
    badge = client.get(f"/api/scans/{report.scan_id}/badge.svg")

    assert markdown.status_code == 200
    assert markdown.headers["content-type"].startswith("text/markdown")
    assert (
        f'filename="project-{report.repository.commit[:12]}-mxready.md"'
        in markdown.headers["content-disposition"]
    )
    assert json_response.status_code == 200
    assert json_response.json()["repository"]["commit"] == report.repository.commit
    assert json_response.headers["content-type"].startswith("application/json")
    assert badge.status_code == 200
    assert badge.headers["content-type"].startswith("image/svg+xml")
    assert badge.headers["cache-control"] == "no-store"


def test_download_filename_sanitizes_persisted_repository_name(
    client,
    report_factory,
) -> None:
    report = _complete_report(
        client,
        report_factory,
        repository_name="bad project/../name",
    )

    response = client.get(f"/api/scans/{report.scan_id}/report.md")

    disposition = response.headers["content-disposition"]
    assert f'filename="bad-project-name-{report.repository.commit[:12]}-mxready.md"' in disposition
    assert "../" not in disposition


def _finding(rule_id: str, severity: Severity) -> Finding:
    return Finding(
        rule_id=rule_id,
        rule_version=1,
        severity=severity,
        category="test",
        title=f"{severity.value} finding",
        relative_path="setup.py",
        line_start=1,
        line_end=1,
        evidence="example",
        message="Review this.",
        recommendation="Validate this.",
        references=[],
    )


def _complete_report(client, report_factory, **report_options):
    created = client.post(
        "/api/scans",
        json={"repo_url": "https://github.com/example/project", "ref": None},
    ).json()
    scan_id = UUID(created["id"])
    report = report_factory(scan_id=scan_id, **report_options)
    client.app.state.store.save_report(report)
    client.app.state.store.update_job(
        scan_id,
        status=ScanStatus.COMPLETED,
        stage_message="Complete",
        resolved_commit=report.repository.commit,
    )
    return report


def _terminal_finding(
    rule_id: str,
    severity: Severity,
    title: str,
    relative_path: str,
    line: int,
    count: int = 1,
) -> Finding:
    return Finding(
        rule_id=rule_id,
        rule_version=1,
        severity=severity,
        category="test",
        title=title,
        relative_path=relative_path,
        line_start=line,
        line_end=line,
        evidence="evidence",
        message="message",
        recommendation="recommendation",
        references=[],
        count=count,
    )


def test_terminal_summary_lists_status_counts_and_findings(report_factory) -> None:
    report = report_factory(
        repository_name="cuda-extension",
        static_status=StaticStatus.BLOCKED,
        findings=[
            _terminal_finding(
                "MXR-TOOLCHAIN-001", Severity.BLOCKER, "检测直接 nvcc 工具调用", "setup.py", 2
            ),
            _terminal_finding(
                "MXR-PATH-001", Severity.WARNING, "检测硬编码 CUDA 安装路径", "build.sh", 3
            ),
        ],
    )

    text = render_terminal_summary(
        report,
        output_note="cuda-extension-aaaaaaaaaaaa.json / .md / .svg",
    )

    lines = text.splitlines()
    assert lines[0] == "MXReady: blocked | 阻断 1 · 警告 1 · 提示 0"
    assert "阻断 MXR-TOOLCHAIN-001 检测直接 nvcc 工具调用 (setup.py:2)" in lines[1]
    assert "警告 MXR-PATH-001 检测硬编码 CUDA 安装路径 (build.sh:3)" in lines[2]
    assert lines[-1] == "报告: cuda-extension-aaaaaaaaaaaa.json / .md / .svg"


def test_terminal_summary_marks_repeated_hits_and_hides_the_rest(report_factory) -> None:
    report = report_factory(
        static_status=StaticStatus.WARNINGS,
        findings=[
            _terminal_finding(
                f"MXR-TOOL-{index + 1:03d}",
                Severity.WARNING,
                f"规则 {index + 1}",
                f"mod_{index}.py",
                index + 1,
                count=2 if index == 0 else 1,
            )
            for index in range(7)
        ],
    )

    text = render_terminal_summary(report)

    assert "x2" in text.splitlines()[1]
    assert "… 其余 2 项见报告文件" in text


def test_terminal_summary_reports_a_clean_project_in_one_breath(report_factory) -> None:
    report = report_factory(static_status=StaticStatus.PASSED, findings=[])

    text = render_terminal_summary(report)

    assert text.splitlines()[:2] == [
        "MXReady: passed | 阻断 0 · 警告 0 · 提示 0",
        "  未命中任何规则",
    ]


def test_terminal_summary_is_gbk_encodable_for_windows_pipes(report_factory) -> None:
    report = report_factory(
        static_status=StaticStatus.BLOCKED,
        findings=[
            _terminal_finding(
                "MXR-TOOLCHAIN-001", Severity.BLOCKER, "检测直接 nvcc 工具调用", "setup.py", 2
            )
        ],
    )

    text = render_terminal_summary(report, output_note="r.json / .md / .svg")

    text.encode("gbk")


def test_terminal_summary_english_fallback_is_ascii_only(report_factory) -> None:
    report = report_factory(
        static_status=StaticStatus.BLOCKED,
        findings=[
            _terminal_finding(
                "MXR-TOOLCHAIN-001", Severity.BLOCKER, "检测直接 nvcc 工具调用", "setup.py", 2
            )
        ],
    )

    text = render_terminal_summary(report, output_note="r.json / .md / .svg", english=True)

    assert text.isascii()
    assert text.splitlines()[0] == "MXReady: blocked | blockers 1, warnings 0, info 0"
    assert "BLOCKER MXR-TOOLCHAIN-001 (setup.py:2)" in text
    assert text.splitlines()[-1] == "Report: r.json / .md / .svg"


@pytest.mark.parametrize(
    "reference_url",
    ["javascript:alert(1)", "http://example.com/docs", "https://example.com:443/docs"],
)
def test_reports_render_and_escape_compatible_alternatives(report_factory, reference_url) -> None:
    import json

    finding = Finding(
        rule_id="MXR-DEPENDENCY-001",
        rule_version=1,
        severity=Severity.WARNING,
        category="dependency",
        title="检测 flash-attn 依赖",
        relative_path="requirements.txt",
        line_start=1,
        line_end=1,
        evidence="flash-attn>=2.0",
        message="依赖原生扩展。",
        recommendation="复核替代路径。",
        references=[],
        compatible_alternatives=[
            CompatibleAlternative(
                operator="torch.nn.functional.scaled_dot_product_attention",
                summary="PyTorch 原生注意力算子 <script>alert(1)</script> | table",
                applies_when="标准注意力路径",
                caveat="需在目标设备实测数值",
                reference=SourceReference(
                    title="Unsafe Ref",
                    url=reference_url,
                ),
            )
        ],
    )
    report = report_factory(findings=[finding], static_status=StaticStatus.WARNINGS)

    markdown = render_markdown(report)
    html_text = render_html(report)
    sarif_data = json.loads(render_sarif(report))

    assert "推荐通用兼容算子" in markdown
    assert "`torch.nn.functional.scaled_dot_product_attention`" in markdown
    assert "<script>alert(1)</script>" not in markdown
    assert "\\| table" in markdown
    assert "（参考：Unsafe Ref）" in markdown
    assert reference_url not in markdown

    assert "推荐通用兼容算子" in html_text
    assert "<code>torch.nn.functional.scaled_dot_product_attention</code>" in html_text
    assert "<script>alert(1)</script>" not in html_text
    assert "（参考：Unsafe Ref）" in html_text
    assert reference_url not in html_text

    sarif_alts = sarif_data["runs"][0]["tool"]["driver"]["rules"][0]["properties"][
        "compatibleAlternatives"
    ]
    assert len(sarif_alts) == 1
    assert sarif_alts[0]["operator"] == "torch.nn.functional.scaled_dot_product_attention"


def test_report_reference_links_encode_destinations_without_changing_query(report_factory) -> None:
    reference = SourceReference(
        title="Guide [API]",
        url="https://example.com/指南(v2)?keep=%2F&part=3#examples",
    )
    finding = _finding("MXR-TEST-001", Severity.WARNING).model_copy(
        update={
            "references": [reference],
            "compatible_alternatives": [
                CompatibleAlternative(
                    operator="op",
                    summary="Summary",
                    applies_when="Condition",
                    caveat="Caveat",
                    reference=reference,
                )
            ],
        }
    )
    report = report_factory(findings=[finding])
    destination = "https://example.com/%E6%8C%87%E5%8D%97%28v2%29?keep=%2F&amp;part=3#examples"

    assert render_markdown(report).count(f"[Guide \\[API\\]]({destination})") == 2
    assert render_html(report).count(f'<a href="{destination}">Guide [API]</a>') == 2
