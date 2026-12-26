from __future__ import annotations

import argparse
import re
import sys
import tempfile
from collections.abc import Callable, Sequence
from pathlib import Path
from uuid import uuid4

from mxready import __version__
from mxready.cli.outputs import write_output_group
from mxready.config import Settings
from mxready.errors import MxReadyError
from mxready.models import ScanReport, StaticStatus
from mxready.reporting.markdown import render_markdown
from mxready.reporting.sarif import render_sarif
from mxready.reporting.terminal import print_terminal, terminal_summary
from mxready.repository.git_client import GitClient
from mxready.repository.github_archive import GitHubArchiveClient
from mxready.repository.identity import parse_repository_url
from mxready.scanning.analyzer import ScanAnalyzer
from mxready.scanning.rule_loader import load_rule_catalog

_LABEL_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def public_scan_analyzer(*, reuse_regex_worker: bool = False) -> ScanAnalyzer:
    settings = Settings.from_env()
    return ScanAnalyzer(
        load_rule_catalog(settings.rules_dir, extra_directory=settings.extra_rules_dir),
        enable_prefilter=settings.prefilter_enabled,
        reuse_regex_worker=reuse_regex_worker,
    )


def generate_public_report(
    repository_url: str,
    *,
    label: str,
    output_dir: Path,
    work_dir: Path,
    requested_ref: str | None = None,
    pin_output_to_commit: bool = False,
    on_export: Callable[[str], None] | None = None,
    git_client: GitClient | None = None,
    archive_client: GitHubArchiveClient | None = None,
    analyzer_factory: Callable[[], ScanAnalyzer] = public_scan_analyzer,
) -> ScanReport:
    """Safely clone a public repository and write commit-pinned evidence."""
    if _LABEL_PATTERN.fullmatch(label) is None:
        raise ValueError("Label must contain lowercase letters, numbers, and hyphens only.")

    identity = parse_repository_url(repository_url)
    output_dir = Path(output_dir)
    work_dir = Path(work_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)

    client = git_client or GitClient()
    with tempfile.TemporaryDirectory(prefix="mxready-evidence-", dir=work_dir) as temporary:
        repository_root = Path(temporary) / "git-repository"
        try:
            commit = client.clone(identity, requested_ref, repository_root)
        except MxReadyError as error:
            if identity.provider != "github" or error.code not in {
                "CLONE_TIMEOUT",
                "SCAN_INTERNAL_ERROR",
            }:
                raise
            repository_root = Path(temporary) / "archive-repository"
            commit = (archive_client or GitHubArchiveClient()).clone(
                identity,
                requested_ref,
                repository_root,
            )
        report = analyzer_factory().analyze(
            repository_root,
            repository_url=identity.clone_url,
            commit=commit,
            scan_id=uuid4(),
            stage_callback=lambda status: None,
        )

    stem = f"{label}-{commit[:12]}" if pin_output_to_commit else label
    written = write_output_group(
        output_dir,
        stem,
        report.scan_id,
        {
            "json": report.model_dump_json(indent=2) + "\n",
            "md": render_markdown(report),
            "sarif": render_sarif(report),
        },
    )
    if on_export is not None:
        on_export(written)
    return report


def main(argv: Sequence[str] | None = None) -> int:
    arguments = _build_parser().parse_args(argv)
    try:
        stems: list[str] = []
        report = generate_public_report(
            arguments.repository_url,
            label=arguments.label,
            on_export=stems.append,
            output_dir=Path(arguments.output),
            work_dir=Path(arguments.work_dir),
            requested_ref=arguments.ref,
        )
    except (MxReadyError, OSError, ValueError) as error:
        print_terminal(f"MXReady public scan error: {error}", file=sys.stderr)
        return 1

    print(
        terminal_summary(
            report,
            output_note=f"{stems[0]}.json / {stems[0]}.md / {stems[0]}.sarif",
        )
    )
    if report.static_status is StaticStatus.FAILED:
        return 1
    return 2 if report.static_status is StaticStatus.BLOCKED else 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mxready-scan-public",
        description=(
            "Safely clone a public GitHub/Gitee repository and generate "
            "commit-pinned MXReady evidence."
        ),
    )
    parser.add_argument("--version", action="version", version=f"MXReady {__version__}")
    parser.add_argument("repository_url", help="Public GitHub/Gitee HTTPS URL")
    parser.add_argument(
        "--label",
        required=True,
        help="Lowercase output label containing only letters, numbers, and hyphens",
    )
    parser.add_argument("--ref", help="Optional branch, tag, or 40-character commit")
    parser.add_argument("--output", required=True, help="Directory for JSON, Markdown and SARIF")
    parser.add_argument(
        "--work-dir",
        default="data/public-scan-work",
        help="Temporary clone parent (clones are removed after each scan)",
    )
    return parser


if __name__ == "__main__":
    raise SystemExit(main())
