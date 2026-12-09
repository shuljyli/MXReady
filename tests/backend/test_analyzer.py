from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import pytest

from mxready.models import (
    Finding,
    ScanReport,
    ScanStatus,
    Severity,
    SourceReference,
    StaticStatus,
    VerificationStatus,
)
from mxready.reporting.comparison import compare_reports, new_blockers
from mxready.scanning.analyzer import ScanAnalyzer, _aggregate_findings
from mxready.scanning.rule_loader import load_rule_catalog


def test_documentation_does_not_inflate_nvcc_blockers_or_break_comparison(tmp_path):
    analyzer = ScanAnalyzer(load_rule_catalog(Path("src/mxready/resources/rules/v1")))

    def scan(text):
        (tmp_path / "build.py").write_text(text, encoding="utf-8")
        return analyzer.analyze(
            tmp_path,
            repository_url="https://github.com/example/project",
            commit="e" * 40,
            scan_id=uuid4(),
            stage_callback=lambda _: None,
        )

    command = 'subprocess.run(["nvcc", "-V"])\n'
    baseline = scan(command)
    current = scan('"""Example\n' + command + '"""\n# ' + command + command)
    blocker, info = [f for f in current.findings if f.rule_id == "MXR-TOOLCHAIN-001"]
    assert (blocker.severity, blocker.count, blocker.line_start, blocker.line_end) == (
        Severity.BLOCKER,
        1,
        5,
        5,
    )
    assert (info.severity, info.count, info.line_start, info.line_end) == (Severity.INFO, 2, 2, 4)
    assert "文档字符串" in info.message and "注释" in info.message
    assert any(w.code == "COMMENT_DEMOTION" for w in current.analysis_warnings)
    assert new_blockers(baseline, current) == new_blockers(current, baseline) == []
    assert compare_reports(baseline, current).added == (info,)


@pytest.mark.parametrize(
    ("source", "usage"),
    [
        ("", []),
        ("from flash_attn import flash_attn_func\n", []),
        ('from flash_attn import flash_attn_func\nexample = "flash_attn_func(q, k, v)"\n', []),
        (
            "from flash_attn import flash_attn_func as attention\n"
            "out = attention(q, k, v, causal=True)\n",
            [("MXR-ATTENTION-001", 2, True)],
        ),
        (
            "import flash_attn as fa\n"
            "out = fa.flash_attn_varlen_func(q, k, v, cu_q, cu_k, max_q, max_k)\n",
            [("MXR-ATTENTION-002", 2, False)],
        ),
        (
            "from flash_attn.flash_attn_interface import flash_attn_func\n"
            "first = flash_attn_func(q, k, v)\n"
            "local = flash_attn_func(q, k, v, window_size=(8, 0))\n"
            "dynamic = flash_attn_func(q, k, v, **options)\n",
            [
                ("MXR-ATTENTION-001", 2, True),
                ("MXR-ATTENTION-002", 3, False),
                ("MXR-ATTENTION-002", 4, False),
            ],
        ),
        (
            "from .flash_attn import flash_attn_func\nout = flash_attn_func(q, k, v)\n",
            [],
        ),
        (
            "from flash_attn import flash_attn_func as attention\n"
            "def scan(attention):\n"
            "    return attention(q, k, v)\n",
            [],
        ),
        (
            "import flash_attn\n"
            "flash_attn = mock_backend\n"
            "out = flash_attn.flash_attn_func(q, k, v)\n",
            [],
        ),
        (
            "import flash_attn\n"
            "flash_attn.flash_attn_func = mock_operator\n"
            "out = flash_attn.flash_attn_func(q, k, v)\n",
            [],
        ),
    ],
)
def test_flash_attention_guidance_uses_call_sites(
    tmp_path: Path, source: str, usage: list[tuple[str, int, bool]]
) -> None:
    (tmp_path / "requirements.txt").write_text("flash-attn>=2.5\n", encoding="utf-8")
    if source:
        (tmp_path / "model.py").write_text(source, encoding="utf-8")
    report = ScanAnalyzer(load_rule_catalog(Path("src/mxready/resources/rules/v1"))).analyze(
        tmp_path,
        repository_url="https://github.com/example/model",
        commit="b" * 40,
        scan_id=uuid4(),
        stage_callback=lambda _: None,
    )

    dependency = next(f for f in report.findings if f.rule_id == "MXR-DEPENDENCY-001")
    assert dependency.relative_path == "requirements.txt"
    assert not dependency.compatible_alternatives
    assert report.summary.warning_count == 1
    assert report.verification_status is VerificationStatus.NOT_RUN
    findings = [f for f in report.findings if f.rule_id.startswith("MXR-ATTENTION-")]
    assert all(f.relative_path == "model.py" and f.severity is Severity.INFO for f in findings)
    assert [
        (f.rule_id, occurrence.line_start, bool(f.compatible_alternatives))
        for f in findings
        for occurrence in f.occurrences
    ] == usage
    for finding in findings:
        if finding.compatible_alternatives:
            assert finding.compatible_alternatives[0].operator.endswith(
                ".scaled_dot_product_attention"
            )


def test_analyzer_builds_report_and_migration_checklist() -> None:
    stages: list[ScanStatus] = []
    report = ScanAnalyzer(load_rule_catalog(Path("src/mxready/resources/rules/v1"))).analyze(
        Path("tests/fixtures/repositories/cuda_extension"),
        repository_url="https://github.com/example/cuda-extension",
        commit="b" * 40,
        scan_id=uuid4(),
        stage_callback=stages.append,
    )

    assert stages == [ScanStatus.INDEXING, ScanStatus.ANALYZING]
    assert report.static_status in {StaticStatus.BLOCKED, StaticStatus.WARNINGS}
    assert report.verification_status is VerificationStatus.NOT_RUN
    assert report.summary.total_count == len(report.findings)
    assert report.migration_checklist
    assert all(
        item.rule_id
        in {
            finding.rule_id
            for finding in report.findings
            if finding.severity.value in {"blocker", "warning"}
        }
        for item in report.migration_checklist
    )


def test_analyzer_keeps_index_warnings_separate_from_findings(tmp_path: Path) -> None:
    (tmp_path / "large.py").write_text(
        "x" * 1_048_577,
        encoding="utf-8",
    )

    report = ScanAnalyzer(load_rule_catalog(Path("src/mxready/resources/rules/v1"))).analyze(
        tmp_path,
        repository_url="https://gitee.com/example/large-project.git",
        commit="c" * 40,
        scan_id=uuid4(),
        stage_callback=lambda _: None,
    )

    assert report.findings == []
    assert report.analysis_warnings[0].code == "FILE_TOO_LARGE"
    assert report.analysis_warnings[0].relative_path == "large.py"


def test_checklist_groups_affected_files_by_unique_rule() -> None:
    report = ScanAnalyzer(load_rule_catalog(Path("src/mxready/resources/rules/v1"))).analyze(
        Path("tests/fixtures/repositories/cuda_extension"),
        repository_url="https://github.com/example/cuda-extension",
        commit="d" * 40,
        scan_id=uuid4(),
        stage_callback=lambda _: None,
    )

    assert len({item.rule_id for item in report.migration_checklist}) == len(
        report.migration_checklist
    )
    assert all(
        item.affected_files == sorted(set(item.affected_files))
        for item in report.migration_checklist
    )
    assert all(item.completed is False for item in report.migration_checklist)


def test_aggregate_findings_merges_duplicate_rule_file_hits() -> None:
    first = _finding(rule_id="MXR-TEST-001", path="a.py", line_start=1, line_end=2)
    second = _finding(rule_id="MXR-TEST-001", path="a.py", line_start=5, line_end=6)

    merged = _aggregate_findings([first, second])

    assert len(merged) == 1
    assert merged[0].count == 2
    assert merged[0].line_start == 1
    assert merged[0].line_end == 6
    assert merged[0].severity is Severity.WARNING


def test_aggregate_findings_keeps_distinct_rules_and_files_apart() -> None:
    findings = [
        _finding(rule_id="MXR-TEST-001", path="a.py"),
        _finding(rule_id="MXR-TEST-001", path="b.py"),
        _finding(rule_id="MXR-TEST-002", path="a.py"),
    ]

    merged = _aggregate_findings(findings)

    assert len(merged) == 3
    assert all(item.count == 1 for item in merged)


def test_analyzer_aggregates_repeated_hits_in_one_file(tmp_path: Path) -> None:
    (tmp_path / "setup.py").write_text(
        "import subprocess\n"
        'subprocess.run(["nvcc", "a.cu"], check=True)\n'
        'subprocess.run(["nvcc", "b.cu"], check=True)\n',
        encoding="utf-8",
    )

    report = ScanAnalyzer(load_rule_catalog(Path("src/mxready/resources/rules/v1"))).analyze(
        tmp_path,
        repository_url="https://github.com/example/project",
        commit="e" * 40,
        scan_id=uuid4(),
        stage_callback=lambda _: None,
    )

    nvcc = [item for item in report.findings if item.rule_id == "MXR-TOOLCHAIN-001"]
    assert len(nvcc) == 1
    assert nvcc[0].count == 2
    assert report.summary.total_count == len(report.findings)


def test_report_records_effective_prefilter_state() -> None:
    """报告记录预过滤的实际生效状态，且不影响既有字段。"""
    catalog = load_rule_catalog(Path("src/mxready/resources/rules/v1"))
    root = Path("tests/fixtures/repositories/cuda_extension")

    def run(**kwargs: bool) -> ScanReport:
        return ScanAnalyzer(catalog, **kwargs).analyze(
            root,
            repository_url="https://github.com/example/cuda-extension",
            commit="b" * 40,
            scan_id=uuid4(),
            stage_callback=lambda status: None,
        )

    with_prefilter = run()
    without_prefilter = run(enable_prefilter=False)

    assert with_prefilter.analysis_config["prefilter"] == "on"
    assert without_prefilter.analysis_config["prefilter"] == "off"
    # 关闭预过滤只影响耗时，不影响结论。
    assert [f.model_dump() for f in with_prefilter.findings] == [
        f.model_dump() for f in without_prefilter.findings
    ]
    assert with_prefilter.summary == without_prefilter.summary


def _finding(*, rule_id: str, path: str, line_start: int = 1, line_end: int = 1) -> Finding:
    return Finding(
        rule_id=rule_id,
        rule_version=1,
        severity=Severity.WARNING,
        category="test",
        title="Test finding",
        relative_path=path,
        line_start=line_start,
        line_end=line_end,
        evidence="evidence",
        message="Test message",
        recommendation="Review it.",
        references=[SourceReference(title="Primary", url="https://example.com/docs")],
    )
