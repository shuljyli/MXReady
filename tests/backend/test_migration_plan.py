"""A migration plan and a rescan are views. Neither may change the underlying reports."""

from pathlib import Path

import pytest
from test_tui_report_browser import finding

from mxready.models import ScanCoverage
from mxready.tui.report_catalog import load_report

REPORTS = Path("examples/reports")
DIGEST = "sha256:" + "a" * 64


def _scanned(report, digest=DIGEST):
    return report.model_copy(update={"ruleset_digest": digest})


def test_plan_prioritizes_blockers_and_groups_only_same_severity_and_rule(report_factory):
    from mxready.reporting.migration import migration_plan

    report = report_factory(
        findings=[
            finding(rule_id="MXR-TEST-001", category="test", severity="warning"),
            finding(relative_path="a.cu", count=3),
            finding(relative_path="b.cu", count=2),
            finding(rule_id="MXR-TOOLCHAIN-001", category="toolchain", relative_path="setup.py"),
            finding(relative_path="a.cu", severity="info", count=20),
            finding(relative_path="c.cu", severity="warning"),
        ]
    )
    original = report.model_dump_json()
    output = migration_plan(report, language="en")
    assert output.index("MXR-TOOLCHAIN-001") < output.index("MXR-WARP-001")
    assert output.count("MXR-WARP-001") == 2
    assert "2 files" in output and "5 hits" in output
    assert "#2 a.cu:1" in output and "#3 b.cu:1" in output and "#5 " not in output
    assert "MXR-TEST-001" in output and "numerical" in output.lower()
    assert "export snapshot" in output and "verification" in output.lower()
    assert migration_plan(report, language="en") == output
    assert report.model_dump_json() == original


def test_plan_pages_unknown_categories_and_bounds_untrusted_fields(report_factory):
    from mxready.reporting.migration import migration_plan

    report = report_factory(
        findings=[
            finding(
                rule_id=f"EXTRA-{i:03d}",
                category="new",
                relative_path=f"file{i}.cu",
                title="\x1b[2J" + "x" * 10000,
                recommendation="\u202e" + "z" * 20000,
            )
            for i in range(8)
        ]
    )
    page = migration_plan(report)
    assert "1/2" in page and "EXTRA-007" not in page
    assert "\x1b" not in page and "\u202e" not in page and len(page) < 16384
    assert "EXTRA-007" in migration_plan(report, page=2)
    with pytest.raises(ValueError):
        migration_plan(report, page=3)


def test_empty_or_legacy_scope_never_claims_hardware_success(report_factory):
    from mxready.reporting.migration import migration_plan

    empty = report_factory(verification_status="verified", findings=[finding(severity="info")])
    text = migration_plan(empty, language="en")
    assert "No blocker or warning" in text and "coverage unknown" in text
    assert "export snapshot" in text and "verified" in text
    coverage = ScanCoverage(
        excluded_directories=0,
        analyzed_files=0,
        analyzed_bytes=0,
        files_by_type={},
        skipped_by_reason={},
    )
    text = migration_plan(empty.model_copy(update={"coverage": coverage}), language="en")
    assert "No analyzable" in text and "rescan" in text


def test_rescan_deltas_include_promotions_and_increased_blockers(report_factory):
    from mxready.reporting.rescan import Rescan

    before = _scanned(
        report_factory(
            findings=[
                finding(relative_path="a.cu", severity="warning"),
                finding(relative_path="b.cu", count=2),
                finding(relative_path="c.cu", severity="info"),
                finding(relative_path="b.cu", severity="info"),
            ]
        )
    )
    after = _scanned(
        report_factory(
            findings=[
                finding(relative_path="a.cu", count=2),
                finding(relative_path="b.cu", count=3),
                finding(relative_path="b.cu", severity="info"),
                finding(relative_path="d.cu", count=2),
            ]
        )
    )
    result = Rescan(before, after)
    text = result.render(language="en")
    assert "added 1" in text and "removed 1" in text and "retained 3" in text
    assert "severity 1" in text and "count 2" in text
    assert "New or increased blocker groups: 3" in text
    assert "warning ×1 → blocker ×2" in text and "blocker ×2 → blocker ×3" in text
    assert "#4" in text and "d.cu" in text and "c.cu" in text
    assert "b.cu" in result.render(group="retained", language="en")
    assert "static" in text.lower()
    with pytest.raises(ValueError):
        Rescan(before, report_factory(repository_name="other"))
    with pytest.raises(ValueError):
        Rescan(before, after.model_copy(update={"scan_id": before.scan_id}))


@pytest.mark.parametrize("digest,status", [(None, "unknown"), ("sha256:" + "f" * 64, "different")])
def test_unconfirmed_conditions_do_not_claim_progress(report_factory, digest, status):
    from mxready.reporting.rescan import Rescan

    before = _scanned(report_factory(findings=[finding()]))
    after = _scanned(report_factory(), digest)
    text = Rescan(before, after).render(language="en")
    assert status in text and "rescan" in text and "removed 1" in text
    assert "New or increased blocker groups:" not in text
    assert "ruleset_digest" in text or "digest missing" in text
    assert "not proof" in text


def test_rescan_sample_and_historical_collision():
    from mxready.reporting.rescan import Rescan

    def read(suffix):
        return load_report(REPORTS / "rescan" / f"causal-conv1d-{suffix}.json").report

    before, after = read("before"), read("after")
    diff = Rescan(before, after)
    assert before.scan_id != after.scan_id and diff.difference.conditions_status == "same"
    assert before.repository.commit == after.repository.commit
    assert before.source.input_digest != after.source.input_digest
    assert "MXR-ARCH-002" in diff.render()
    overview = diff.summary()
    assert "MXR-ARCH-002" in overview and "setup.py" in overview and "×18" in overview
    assert "#1" in overview and "MXR-PATH-001" in overview
    assert after.verification_status.value == "not-run"
    with pytest.raises(ValueError, match="冲突"):
        Rescan(
            load_report(REPORTS / "causal-conv1d.json").report,
            load_report(REPORTS / "causal-conv1d-patched.json").report,
        )


def test_offline_commands_keep_stable_pages_and_reject_invalid_input():
    from mxready.tui.commands import format_command, parse_code_command, parse_command

    for parse in (parse_command, parse_code_command):
        assert parse("/plan").target is None
        assert parse("/plan 2").target == "2"
        for raw in ("/plan 0", "/plan -1", "/plan X", "/plan 1 2", "/plan " + "1" * 5000):
            with pytest.raises(ValueError):
                parse(raw)
    for raw in ("/plan 1", "/compare --reset"):
        cmd = parse_command(raw)
        assert parse_command(format_command(cmd)) == cmd
    with pytest.raises(ValueError):
        parse_command("/compare x.json --reset")


def test_tools_are_read_only_paged_and_cannot_select_another_path(report_factory):
    from mxready.agent.permissions import PermissionManager
    from mxready.agent.tools import build_tools
    from mxready.agent.tools.base import ToolError, WorkspaceGuard
    from mxready.reporting.rescan import Rescan

    before = report_factory()
    current = report_factory(findings=[finding(relative_path=f"file{i}.cu") for i in range(30)])
    review = Rescan(before, current)
    tools = {
        tool.name: tool
        for tool in build_tools(
            WorkspaceGuard(Path.cwd()),
            lambda: current,
            "en",
            PermissionManager(),
            report_only=True,
            comparison=review,
        )
    }
    assert "read_file" not in tools and "write_file" not in tools
    assert "file0.cu" in tools["migration_plan"].run({})
    compare = tools["compare_reports"]
    assert "file0.cu" in compare.run({}) and "file0.cu" not in compare.run({"page": 2})
    for args in ({"page": False}, {"page": 999}, {"group": "other"}, {"path": "other.json"}):
        with pytest.raises(ToolError):
            compare.run(args)
    with pytest.raises(ToolError):
        tools["migration_plan"].run({"page": -1})


def test_comparison_flags_scope_loss_and_does_not_expose_baseline_evidence(report_factory):
    from mxready.reporting.rescan import Rescan

    coverage = ScanCoverage(
        analyzed_files=5,
        analyzed_bytes=60,
        files_by_type={},
        skipped_by_reason={},
        excluded_directories=0,
    )
    old = finding(relative_path="a\n\x1b[2J.cu", evidence="old payload", count=4)
    before = _scanned(report_factory(findings=[old])).model_copy(update={"coverage": coverage})
    smaller = coverage.model_copy(update={"analyzed_files": 1, "excluded_directories": 2})
    after = _scanned(report_factory()).model_copy(update={"coverage": smaller})
    report = Rescan(before, after)
    for text in (report.summary("en"), report.render(language="en")):
        assert "5 → 1" in text and "0 → 2" in text
        assert "old payload" not in text and "\x1b" not in text
        assert "not proof" in text
    assert "same scan" in Rescan(before, before).summary("en")
    assert "New or increased blocker groups" not in Rescan(before, before).summary("en")
