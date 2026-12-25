"""Run a local static assessment without starting services or writing reports."""

from pathlib import Path
from uuid import uuid4

from mxready.models import AnalysisWarning, ScanReport
from mxready.repository.local import source_state
from mxready.scanning.analyzer import ScanAnalyzer


def analyze_local(
    repository_root: Path,
    *,
    analyzer: ScanAnalyzer,
    repository_url: str,
    commit: str,
    require_checkout: bool = False,
) -> ScanReport:
    source = source_state(repository_root, commit)
    if require_checkout and source.kind == "declared-directory":
        raise ValueError("The workspace must be a Git repository root with a commit.")
    report = analyzer.analyze(
        repository_root,
        repository_url=repository_url,
        commit=commit,
        scan_id=uuid4(),
        stage_callback=lambda status: None,
        source=source,
    )
    if source_state(repository_root, commit) != source:
        raise ValueError("Local HEAD or worktree state changed during the scan; retry it")
    if source.kind != "git-commit":
        report = report.model_copy(
            update={
                "analysis_warnings": [
                    *report.analysis_warnings,
                    AnalysisWarning(
                        code=(
                            "LOCAL_WORKTREE_SNAPSHOT" if source.dirty else "LOCAL_SOURCE_DECLARED"
                        ),
                        message=(
                            "本报告分析当前工作区，包含未提交内容；提交号不代表这些改动。"
                            if source.dirty
                            else "本地目录未核对 Git 来源；仓库地址和提交号仅作来源声明。"
                        ),
                    ),
                ]
            }
        )
    return report
