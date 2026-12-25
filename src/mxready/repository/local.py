"""Shared identity checks for trusted local checkouts. Never fetch or run project code."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from mxready.errors import MxReadyError
from mxready.models import ScanReport, ScanSource
from mxready.repository.identity import parse_repository_url
from mxready.scanning.indexer import FileIndex, build_file_index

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


def indexed_source(root: Path, state: ScanSource, index: FileIndex) -> tuple[ScanSource, int]:
    """Git status omits ignored files. Only consider paths actually indexed by MXReady."""
    if state.kind == "declared-directory":
        return state, 0
    tracked = set(_run_git(root, "ls-files", "--cached", "-z", required=True).split("\0"))
    count = sum(item.relative_path not in tracked for item in index.files)
    if count:
        return state.model_copy(update={"kind": "working-tree"}), count
    return state, 0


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
        actual, _ = indexed_source(root, before, index)
        return (
            actual == expected
            and index.input_digest == source.input_digest
            and source_state(root, repo.commit) == before
        )
    except (MxReadyError, OSError, ValueError, RuntimeError):
        return False
