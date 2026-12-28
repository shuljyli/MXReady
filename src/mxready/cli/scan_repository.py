from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Sequence
from pathlib import Path

from mxready import __version__
from mxready.cli.outputs import write_output_group
from mxready.config import Settings
from mxready.errors import MxReadyError
from mxready.models import ScanReport, StaticStatus
from mxready.reporting.badge import render_badge
from mxready.reporting.comparison import new_blockers
from mxready.reporting.markdown import render_markdown
from mxready.reporting.sarif import render_sarif
from mxready.reporting.terminal import print_terminal
from mxready.reporting.terminal import terminal_summary as _terminal_summary
from mxready.repository.identity import parse_repository_url
from mxready.repository.local import detect_commit, detect_repository_url
from mxready.scanning.analyzer import ScanAnalyzer
from mxready.scanning.local import analyze_local
from mxready.scanning.rule_loader import load_rule_catalog

_COMMIT_PATTERN = re.compile(r"^[0-9a-f]{40}$")


def main(argv: Sequence[str] | None = None) -> int:
    arguments = _build_parser().parse_args(argv)
    try:
        baseline = _load_baseline(arguments.baseline, fail_on=arguments.fail_on)
        if arguments.require_clean_source and baseline is not None:
            _require_clean_source(baseline, "Baseline")
        repository_root = _local_repository(arguments.local_path)
        commit = _commit_sha(arguments.commit or detect_commit(repository_root))
        identity = parse_repository_url(
            arguments.repo_url or detect_repository_url(repository_root)
        )
        settings = Settings.from_env()
        analyzer = ScanAnalyzer(
            load_rule_catalog(
                settings.rules_dir,
                extra_directory=settings.extra_rules_dir,
            ),
            enable_prefilter=settings.prefilter_enabled,
        )
        report = analyze_local(
            repository_root,
            analyzer=analyzer,
            repository_url=identity.clone_url,
            commit=commit,
            require_clean=arguments.require_clean_source,
        )
        if arguments.require_clean_source:
            _require_clean_source(report, "Current scan")
        blockers = [f for f in report.findings if f.severity.value == "blocker"]
        if baseline is not None:
            blockers = new_blockers(baseline, report)

        output_dir = Path(arguments.output)
        output_dir.mkdir(parents=True, exist_ok=True)
        stem = _write_outputs(output_dir, f"{identity.name}-{commit[:12]}", report)
        if baseline is not None and report.static_status != StaticStatus.FAILED:
            print(f"New or increased blocker groups: {len(blockers)}")
    except (MxReadyError, OSError, ValueError) as error:
        print_terminal(f"MXReady scan error: {error}", file=sys.stderr)
        return 1

    print(
        _terminal_summary(
            report, output_note=f"{stem}.json / {stem}.md / {stem}.svg / {stem}.sarif"
        )
    )
    if report.static_status == StaticStatus.FAILED:
        return 1
    return 2 if blockers else 0


def _load_baseline(value: str | None, *, fail_on: str) -> ScanReport | None:
    if fail_on != "new-blockers":
        if value is not None:
            raise ValueError("--baseline requires --fail-on new-blockers")
        return None
    if value is None:
        raise ValueError("--baseline is required with --fail-on new-blockers")
    maximum = 20 * 1024 * 1024
    with Path(value).open("rb") as stream:
        content = stream.read(maximum + 1)
    if len(content) > maximum:
        raise ValueError("Baseline exceeds 20 MiB")
    baseline = ScanReport.model_validate_json(content)
    if baseline.static_status == StaticStatus.FAILED or baseline.has_no_input:
        raise ValueError("Baseline has no usable analysis; regenerate it")
    return baseline


def _require_clean_source(report: ScanReport, label: str) -> None:
    source = report.source
    if (
        source is None
        or source.kind != "git-commit"
        or source.dirty is not False
        or source.actual_commit != report.repository.commit
        or source.input_digest is None
    ):
        raise ValueError(
            f"{label} must describe a checked clean Git commit (--require-clean-source)"
        )


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mxready-scan",
        description="Generate MXReady reports from a trusted local source directory.",
    )
    parser.add_argument("--version", action="version", version=f"MXReady {__version__}")
    parser.add_argument("local_path", help="Local repository directory to inspect")
    parser.add_argument(
        "--repo-url",
        help="Canonical public GitHub/Gitee URL; defaults to the local origin remote",
    )
    parser.add_argument(
        "--commit",
        help="Resolved 40-character Git commit SHA; defaults to the local HEAD",
    )
    parser.add_argument(
        "--output", required=True, help="Directory for JSON, Markdown, SVG, and SARIF"
    )
    parser.add_argument("--baseline", type=Path, help="Trusted baseline report JSON")
    parser.add_argument(
        "--require-clean-source",
        action="store_true",
        help="Require a checked clean Git commit for the current scan and any baseline",
    )
    parser.add_argument(
        "--fail-on", choices=("all-blockers", "new-blockers"), default="all-blockers"
    )
    return parser


def _local_repository(value: str) -> Path:
    path = Path(value)
    if not path.exists():
        raise ValueError(f"Local repository directory does not exist: {path}")
    if not path.is_dir():
        raise ValueError(f"Local repository path is not a directory: {path}")
    return path.resolve()


def _commit_sha(value: str) -> str:
    if not _COMMIT_PATTERN.fullmatch(value):
        raise ValueError("Commit must be a 40-character lowercase hexadecimal SHA.")
    return value


def _write_outputs(output_dir: Path, stem: str, report: ScanReport) -> str:
    """Reserve all four files without replacing evidence or following existing symlinks."""
    outputs = {
        "json": report.model_dump_json(indent=2) + "\n",
        "md": render_markdown(report),
        "svg": render_badge(report),
        "sarif": render_sarif(report),
    }
    return write_output_group(output_dir, stem, report.scan_id, outputs)


if __name__ == "__main__":
    raise SystemExit(main())
