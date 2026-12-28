"""Shared identity checks for trusted local checkouts. Never fetch or run project code."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path, PurePosixPath

from mxready.errors import MxReadyError
from mxready.models import ScanReport, ScanSource
from mxready.repository.identity import parse_repository_url
from mxready.scanning.indexer import FileIndex, build_file_index, is_candidate_path

_SCP_LIKE_REMOTE = re.compile(
    r"^(?:[^@/:]+@)?(?P<host>[A-Za-z0-9._-]*\.[A-Za-z0-9-]+):(?P<path>[A-Za-z0-9._~/-]+)$"
)
_SSH_URL_REMOTE = re.compile(
    r"^ssh://(?:[^@/]+@)?(?P<host>[A-Za-z0-9._-]+)/(?P<path>[A-Za-z0-9._~/-]+)$"
)


def _run_git(repository_root: Path, *arguments: str, required: bool = False) -> str:
    """在只读模式下询问本地仓库；git 不可用或命令失败时返回空字符串。"""
    try:
        completed = subprocess.run(
            ("git", "-C", str(repository_root), *arguments),
            # Never let Git inherit the host's stdio protocol stream.
            stdin=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            capture_output=True,
            check=False,
            encoding="utf-8",
            errors="replace",
            shell=False,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        if required:
            raise ValueError("Cannot verify the local Git worktree state") from None
        return ""
    if required and completed.returncode != 0:
        raise ValueError("Cannot verify the local Git worktree state")
    if completed.returncode != 0:
        return ""
    return completed.stdout if "-z" in arguments else completed.stdout.strip()


def source_state(repository_root: Path, commit: str) -> ScanSource:
    git_root = _run_git(repository_root, "rev-parse", "--show-toplevel")
    if not git_root or Path(git_root).resolve() != repository_root:
        # Fixture/subdirectory scans must not inherit an enclosing checkout's identity.
        return ScanSource(kind="declared-directory")
    head = _run_git(repository_root, "rev-parse", "HEAD")
    if not head:
        return ScanSource(kind="declared-directory")
    if head != commit:
        raise ValueError("Declared --commit does not match the local HEAD")
    status = _run_git(
        repository_root,
        "status",
        "--porcelain",
        "--untracked-files=all",
        "--ignore-submodules=none",
        required=True,
    )
    return ScanSource(
        kind="working-tree" if status else "git-commit", actual_commit=head, dirty=bool(status)
    )


def tracked_index_entries(repository_root: Path) -> str:
    return _run_git(
        repository_root,
        "ls-files",
        "--cached",
        "--stage",
        "-v",
        "-z",
        required=True,
    )


def indexed_source(
    repository_root: Path,
    source: ScanSource,
    index: FileIndex,
    tracked_entries: str | None,
    *,
    require_clean: bool = False,
) -> tuple[ScanSource, int]:
    if tracked_entries is None:
        return source, 0

    # Clean status covers ordinary tracked edits. Use the index entries and
    # their per-file flags to check which analyzed paths it actually covers.
    indexed_paths = {file.relative_path for file in index.files}
    tracked_paths = set()
    verified_paths = set()
    missing_paths = []
    for entry in tracked_entries.split("\0"):
        metadata, _, path = entry.partition("\t")
        tracked_paths.add(path)
        if metadata.startswith("H 100"):
            verified_paths.add(path)
        elif (
            metadata.startswith(("S 100", "s 100", "h 100"))
            and path not in indexed_paths
            and is_candidate_path(PurePosixPath(path))
        ):
            worktree_path = repository_root / path
            if worktree_path.is_symlink() or not worktree_path.is_file():
                missing_paths.append(path)

    if require_clean and missing_paths:
        listed = ", ".join(repr(path) for path in missing_paths[:5])
        raise ValueError(
            f"Current scan is missing {len(missing_paths)} tracked source file(s): "
            f"{listed}. Restore those files for --require-clean-source."
        )
    if indexed_paths - verified_paths or missing_paths:
        source = source.model_copy(update={"kind": "working-tree"})
    return source, len(indexed_paths - tracked_paths)


def detect_commit(repository_root: Path) -> str:
    commit = _run_git(repository_root, "rev-parse", "HEAD")
    if not commit:
        raise ValueError(
            "Cannot resolve the local HEAD (git rev-parse HEAD failed); "
            "pass --commit with a 40-character commit SHA."
        )
    return commit


def detect_repository_url(repository_root: Path) -> str:
    remote = _run_git(repository_root, "remote", "get-url", "origin")
    normalized = normalize_remote_url(remote)
    if not normalized.startswith("https://"):
        raise ValueError(
            "Cannot resolve a public origin remote (git remote get-url origin failed); "
            "pass --repo-url with a GitHub/Gitee HTTPS URL."
        )
    return normalized


def normalize_remote_url(value: str) -> str:
    """把 SSH 形式的 origin 地址转成 parse_repository_url 接受的 HTTPS 形式。"""
    candidate = value.strip()
    if "://" in candidate:
        match = _SSH_URL_REMOTE.fullmatch(candidate) if candidate.startswith("ssh://") else None
    else:
        match = _SCP_LIKE_REMOTE.fullmatch(candidate)
    if match is None:
        return candidate
    return f"https://{match.group('host')}/{match.group('path')}"


def matches_workspace(root: Path, report: ScanReport) -> bool:
    """Require a local Git snapshot and the same indexed input, including uncommitted edits."""
    source = report.source
    repo = report.repository
    if (
        not source
        or not source.input_digest
        or source.kind == "declared-directory"
        or source.actual_commit != repo.commit
        or source.dirty is None
    ):
        return False
    try:
        root = root.resolve(strict=True)
        origin = parse_repository_url(detect_repository_url(root))
        if origin != parse_repository_url(repo.url) or (
            origin.provider,
            origin.owner,
            origin.name,
        ) != (repo.provider, repo.owner, repo.name):
            return False
        expected = source.model_copy(update={"input_digest": None})
        before = source_state(root, repo.commit)
        if before.actual_commit != expected.actual_commit or before.dirty != expected.dirty:
            return False
        index = build_file_index(root)
        actual, _ = indexed_source(root, before, index, tracked_index_entries(root))
        return (
            actual == expected
            and index.input_digest == source.input_digest
            and source_state(root, repo.commit) == before
        )
    except (MxReadyError, OSError, ValueError, RuntimeError):
        return False
