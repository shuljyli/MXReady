"""Run a local static assessment without starting services or writing reports."""

from pathlib import Path
from uuid import uuid4

from mxready.models import AnalysisWarning, ScanReport
from mxready.repository.local import indexed_source, source_state, tracked_index_entries
from mxready.scanning.analyzer import ScanAnalyzer
from mxready.scanning.indexer import build_file_index


def analyze_local(
    repository_root: Path,
    *,
    analyzer: ScanAnalyzer,
    repository_url: str,
    commit: str,
    require_clean: bool = False,
    require_checkout: bool = False,
) -> ScanReport:
    before = source_state(repository_root, commit)
    if require_checkout and before.kind == "declared-directory":
        raise ValueError("The workspace must be a Git repository root with a commit.")
    entries = (
        tracked_index_entries(repository_root) if before.kind != "declared-directory" else None
    )
    index = build_file_index(repository_root)
    source, untracked = indexed_source(
        repository_root, before, index, entries, require_clean=require_clean
    )
    report = analyzer.analyze(
        repository_root,
        repository_url=repository_url,
        commit=commit,
        scan_id=uuid4(),
        stage_callback=lambda status: None,
        source=source,
        index=index,
    )
    if source_state(repository_root, commit) != before:
        raise ValueError("Local HEAD or worktree state changed during the scan; retry it")
    if entries is not None and tracked_index_entries(repository_root) != entries:
        raise ValueError("Local Git index changed during the scan; retry it")
    if untracked:
        report.analysis_warnings.append(
            AnalysisWarning(
                code="LOCAL_UNTRACKED_INPUT",
                message=f"分析包含 {untracked} 个未跟踪文件，可能包含 Git 忽略的文件。",
            )
        )
    if source.kind != "git-commit":
        report = report.model_copy(
            update={
                "analysis_warnings": [
                    *report.analysis_warnings,
                    AnalysisWarning(
                        code=(
                            "LOCAL_WORKTREE_SNAPSHOT"
                            if source.kind == "working-tree"
                            else "LOCAL_SOURCE_DECLARED"
                        ),
                        message=(
                            "本报告分析当前工作区，内容或范围可能与关联提交不同。"
                            if source.kind == "working-tree"
                            else "本地目录未核对 Git 来源；仓库地址和提交号仅作来源声明。"
                        ),
                    ),
                ]
            }
        )
    return report
