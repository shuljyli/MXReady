from __future__ import annotations

import csv
import io
import json
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest

from mxready.cli.scan_batch import (
    BatchEntry,
    format_progress_line,
    load_batch_entries,
    main,
    render_batch_csv,
    render_batch_markdown,
    scan_batch,
)
from mxready.errors import MxReadyError
from mxready.models import (
    Finding,
    RepositorySnapshot,
    ScanReport,
    ScanSummary,
    Severity,
    SourceReference,
    StaticStatus,
    VerificationStatus,
)


def _stub_report(
    repository_name: str = "project",
    commit: str = "a" * 40,
    static_status: StaticStatus = StaticStatus.PASSED,
    rule_ids: list[tuple[str, Severity]] | None = None,
) -> ScanReport:
    findings = [
        Finding(
            rule_id=rule_id,
            rule_version=1,
            severity=severity,
            category="test",
            title=f"规则 {rule_id}",
            relative_path="setup.py",
            line_start=1,
            line_end=1,
            evidence="evidence",
            message="message",
            recommendation="recommendation",
            references=[SourceReference(title="doc", url="https://example.com/doc")],
        )
        for rule_id, severity in (rule_ids or [])
    ]
    blockers = sum(1 for _, severity in (rule_ids or []) if severity is Severity.BLOCKER)
    warnings = sum(1 for _, severity in (rule_ids or []) if severity is Severity.WARNING)
    infos = sum(1 for _, severity in (rule_ids or []) if severity is Severity.INFO)
    return ScanReport(
        scan_id=uuid4(),
        repository=RepositorySnapshot(
            provider="github",
            owner="example",
            name=repository_name,
            url=f"https://github.com/example/{repository_name}",
            commit=commit,
        ),
        tool_version="0.1.0",
        ruleset_version="1",
        ruleset_digest="sha256:" + "0" * 64,
        scanned_at=datetime(2026, 7, 29, tzinfo=UTC),
        summary=ScanSummary(
            total_count=len(findings),
            blocker_count=blockers,
            warning_count=warnings,
            info_count=infos,
        ),
        findings=findings,
        migration_checklist=[],
        analysis_warnings=[],
        static_status=static_status,
        verification_status=VerificationStatus.NOT_RUN,
    )


def _fake_scan_one(
    reports_by_name: dict[str, ScanReport],
    failures: set[str] | None = None,
):
    failures = failures or set()

    def scan_one(
        repository_url: str,
        *,
        label: str,
        output_dir: Path,
        work_dir: Path,
        requested_ref: str | None,
        pin_output_to_commit: bool = False,
        analyzer_factory=None,
        on_export=None,
    ):
        name = repository_url.rsplit("/", 1)[-1]
        if name in failures:
            raise MxReadyError(
                "REPOSITORY_NOT_FOUND", "未找到仓库或指定分支、标签、提交，请检查输入。"
            )
        report = reports_by_name.get(name) or _stub_report(repository_name=name)
        if on_export is not None:
            on_export(f"{label}-{report.repository.commit[:12]}")
        return report

    return scan_one


def test_load_batch_entries_parses_files_with_refs_and_comments(tmp_path: Path) -> None:
    listing = tmp_path / "repos.txt"
    listing.write_text(
        "\n".join(
            [
                "# 优先迁移的核心仓库",
                "https://github.com/example/alpha main",
                "",
                "https://github.com/example/beta"
                "  1c325b202ae5e11de3cefb9a65be28f47949edd4  # 固定提交",
                "https://github.com/example/alpha main",
                "https://gitee.com/example/gamma",
            ]
        ),
        encoding="utf-8",
    )

    entries = load_batch_entries(str(listing))

    assert [(entry.repository_url, entry.requested_ref) for entry in entries] == [
        ("https://github.com/example/alpha", "main"),
        ("https://github.com/example/beta", "1c325b202ae5e11de3cefb9a65be28f47949edd4"),
        ("https://gitee.com/example/gamma", None),
    ]


def test_load_batch_entries_accepts_a_single_url() -> None:
    entries = load_batch_entries("https://github.com/example/alpha")

    assert len(entries) == 1
    assert entries[0].requested_ref is None


def test_load_batch_entries_rejects_bad_lines(tmp_path: Path) -> None:
    listing = tmp_path / "repos.txt"
    listing.write_text("https://ftp.example.com/repo\n", encoding="utf-8")

    with pytest.raises(ValueError) as error:
        load_batch_entries(str(listing))
    assert "第 1 行" in str(error.value)

    with pytest.raises(ValueError):
        load_batch_entries(str(tmp_path / "missing.txt"))


def test_scan_batch_collects_reports_and_failures(tmp_path: Path) -> None:
    blocked = _stub_report(
        repository_name="blocked-repo",
        static_status=StaticStatus.BLOCKED,
        rule_ids=[
            ("MXR-TOOLCHAIN-001", Severity.BLOCKER),
            ("MXR-PATH-001", Severity.WARNING),
            ("MXR-DEPENDENCY-001", Severity.WARNING),
            ("MXR-TOOL-001", Severity.WARNING),
        ],
    )
    entries = [
        BatchEntry("https://github.com/example/clean-repo", None, 1),
        BatchEntry("https://github.com/example/blocked-repo", "main", 2),
        BatchEntry("https://github.com/example/missing-repo", None, 3),
    ]
    scan_one = _fake_scan_one({"blocked-repo": blocked}, failures={"missing-repo"})
    seen: list[str] = []

    outcomes = scan_batch(
        entries,
        output_dir=tmp_path / "out",
        work_dir=tmp_path / "work",
        scan_one=scan_one,
        progress=lambda outcome: seen.append(outcome.display),
    )

    assert [outcome.report is not None for outcome in outcomes] == [True, True, False]
    assert outcomes[0].label == "example-clean-repo-aaaaaaaaaaaa"
    assert outcomes[2].error is not None and "REPOSITORY_NOT_FOUND" in outcomes[2].error
    assert seen == ["example/clean-repo", "example/blocked-repo", "example/missing-repo"]


def test_batch_csv_and_markdown_summarize_status_and_top_rules(tmp_path: Path) -> None:
    blocked = _stub_report(
        repository_name="blocked-repo",
        static_status=StaticStatus.BLOCKED,
        rule_ids=[
            ("MXR-TOOLCHAIN-001", Severity.BLOCKER),
            ("MXR-PATH-001", Severity.WARNING),
        ],
    )
    entries = [
        BatchEntry("https://github.com/example/clean-repo", None, 1),
        BatchEntry("https://github.com/example/blocked-repo", "main", 2),
        BatchEntry("https://github.com/example/missing-repo", None, 3),
    ]
    outcomes = scan_batch(
        entries,
        output_dir=tmp_path,
        work_dir=tmp_path,
        scan_one=_fake_scan_one({"blocked-repo": blocked}, failures={"missing-repo"}),
    )

    rows = list(csv.DictReader(io.StringIO(render_batch_csv(outcomes))))
    assert rows[0]["status"] == "passed" and rows[0]["total"] == "0"
    assert rows[1]["status"] == "blocked" and rows[1]["top_rules"].startswith("MXR-TOOLCHAIN-001; ")
    assert rows[2]["status"] == "failed" and "REPOSITORY_NOT_FOUND" in rows[2]["error"]

    markdown = render_batch_markdown(
        outcomes,
        ruleset_version="1",
        ruleset_digest="sha256:" + "0" * 64,
    )
    assert "# MXReady 批量迁移体检汇总" in markdown
    assert "成功 2 · 失败 1 · 其中阻塞 1" in markdown
    assert "[example/blocked-repo](https://github.com/example/blocked-repo)" in markdown
    assert "失败（REPOSITORY_NOT_FOUND" in markdown


def test_progress_line_is_compact_and_gbk_encodable(tmp_path: Path) -> None:
    report = _stub_report(repository_name="alpha", static_status=StaticStatus.WARNINGS)
    outcome = next(
        iter(
            scan_batch(
                [BatchEntry("https://github.com/example/alpha", None, 1)],
                output_dir=tmp_path,
                work_dir=tmp_path,
                scan_one=_fake_scan_one({"alpha": report}),
            )
        )
    )

    line = format_progress_line(1, 1, outcome)

    assert line.startswith("[1/1] example/alpha → warnings")
    line.encode("gbk")


def test_cli_exit_codes_and_summary_files(tmp_path: Path, monkeypatch, capsys) -> None:
    blocked = _stub_report(
        repository_name="blocked-repo",
        static_status=StaticStatus.BLOCKED,
        rule_ids=[("MXR-TOOLCHAIN-001", Severity.BLOCKER)],
    )
    listing = tmp_path / "repos.txt"
    listing.write_text(
        "https://github.com/example/clean-repo\nhttps://github.com/example/blocked-repo\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "mxready.cli.scan_batch.generate_public_report",
        _fake_scan_one({"blocked-repo": blocked}),
    )

    exit_code = main(
        [str(listing), "--output", str(tmp_path / "out"), "--work-dir", str(tmp_path / "work")]
    )

    assert exit_code == 2
    stdout = capsys.readouterr().out
    assert "汇总: 成功 2 · 失败 0（其中阻塞 1）" in stdout
    assert (tmp_path / "out" / "batch-summary.csv").is_file()
    assert (tmp_path / "out" / "batch-summary.md").is_file()


def test_cli_reports_empty_or_invalid_sources_without_traceback(tmp_path: Path, capsys) -> None:
    empty = tmp_path / "empty.txt"
    empty.write_text("# 只有注释\n", encoding="utf-8")

    assert main([str(empty)]) == 1
    assert main([str(tmp_path / "missing.txt")]) == 1

    captured = capsys.readouterr()
    assert "MXReady batch error" in captured.err
    assert "Traceback" not in captured.err


def test_cli_reports_unreadable_manifest_without_traceback(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    listing = tmp_path / "repos.txt"
    listing.touch()

    def unreadable(*args, **kwargs):
        raise PermissionError("manifest is unreadable")

    monkeypatch.setattr(Path, "read_text", unreadable)

    assert main([str(listing)]) == 1
    assert "MXReady batch error: manifest is unreadable" in capsys.readouterr().err


def test_batch_writes_each_commit_and_csv_points_to_real_reports(
    tmp_path: Path, monkeypatch
) -> None:
    class FixtureGitClient:
        def clone(self, identity, requested_ref, destination):
            destination.mkdir(parents=True)
            (destination / "module.py").write_text("print(1)\n", encoding="utf-8")
            return ("a" if requested_ref == "main" else "b") * 40

    monkeypatch.setattr("mxready.cli.generate_public_report.GitClient", FixtureGitClient)
    output = tmp_path / "reports"
    entries = [
        BatchEntry("https://github.com/example/project", ref, i)
        for i, ref in enumerate(("main", "dev"), 1)
    ]

    outcomes = scan_batch(entries, output_dir=output, work_dir=tmp_path / "work")

    rows = list(csv.DictReader(io.StringIO(render_batch_csv(outcomes))))
    for row in rows:
        markdown = output / row["report"]
        assert markdown.is_file()
        payload = json.loads(markdown.with_suffix(".json").read_text(encoding="utf-8"))
        assert payload["repository"]["commit"] == row["commit"]
    assert len(list(output.glob("*.json"))) == 2


@pytest.mark.parametrize(
    "repositories",
    [
        (
            "https://github.com/example-team/project",
            "https://github.com/example/team-project-2",
            "https://github.com/example/team-project",
            "https://gitee.com/example-team/project",
        ),
        (f"https://github.com/example/{'a' * 39}-project",),
    ],
    ids=["colliding-labels-at-same-commit", "truncated-label"],
)
def test_batch_csv_links_each_repository_to_its_own_exports(tmp_path, monkeypatch, repositories):
    class FixtureGitClient:
        def clone(self, identity, requested_ref, destination):
            destination.mkdir(parents=True)
            (destination / "module.py").write_text("print(1)\n", encoding="utf-8")
            return "a" * 40

    monkeypatch.setattr("mxready.cli.generate_public_report.GitClient", FixtureGitClient)
    output = tmp_path / "reports"

    assert main([*repositories, "--output", str(output), "--work-dir", str(tmp_path)]) == 0

    with (output / "batch-summary.csv").open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len({row["report"] for row in rows}) == len(repositories)
    for row, url in zip(rows, repositories, strict=True):
        markdown = output / row["report"]
        assert markdown.is_file()
        assert markdown.with_suffix(".sarif").is_file()
        report = ScanReport.model_validate_json(markdown.with_suffix(".json").read_bytes())
        assert report.repository.url == row["repository"] == url
        assert report.repository.commit == row["commit"]


def test_batch_cli_handles_legacy_output_encoding(tmp_path, monkeypatch):
    monkeypatch.setattr("mxready.cli.scan_batch.generate_public_report", _fake_scan_one({}))
    buffer = io.BytesIO()
    stream = io.TextIOWrapper(buffer, encoding="cp1252")
    monkeypatch.setattr("sys.stdout", stream)
    output = tmp_path / "reports"
    assert main(["https://github.com/example/project", "--output", str(output)]) == 0
    stream.flush()
    assert b"[1/1]" in buffer.getvalue()
    assert (output / "batch-summary.csv").is_file()
    assert (output / "batch-summary.md").is_file()


def test_batch_same_commit_refs_and_repeated_runs_preserve_csv_links(tmp_path, monkeypatch):
    class Git:
        def clone(self, identity, requested_ref, destination):
            destination.mkdir()
            (destination / "a.py").write_text("x = 1\n")
            return "a" * 40

    monkeypatch.setattr("mxready.cli.generate_public_report.GitClient", Git)
    url = "https://github.com/example/project"
    output = tmp_path / "reports"
    listing = tmp_path / "repos.txt"
    listing.write_text(f"{url} main\n{url} stable\n")
    args = [str(listing), "--output", str(output), "--work-dir", str(tmp_path)]
    assert main(args) == 0
    saved = {f: f.read_bytes() for f in output.iterdir()}
    assert main(args) == 0
    assert all(f.read_bytes() == content for f, content in saved.items())
    links = []
    for summary in output.glob("*.csv"):
        with summary.open(encoding="utf-8-sig", newline="") as stream:
            links.extend(output / row["report"] for row in csv.DictReader(stream))
    assert len(set(links)) == len(links) == 4
    assert all(f.is_file() and f.with_suffix(".json").is_file() for f in links)
