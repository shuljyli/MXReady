from __future__ import annotations

import hashlib
import json
import os
import re
from array import array
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path, PurePath

from mxready.errors import MxReadyError
from mxready.models import ScanCoverage
from mxready.scanning.comment_spans import CPP_SUFFIXES

_ALLOWED_EXTENSIONS = CPP_SUFFIXES | {
    ".cfg",
    ".cmake",
    ".dockerfile",
    ".md",
    ".mk",
    ".py",
    ".sh",
    ".toml",
    ".txt",
    ".yaml",
    ".yml",
}
# Makefile 三种常见拼写都要收：CUDA 侧大量项目（含 cuda-samples）用 Make 构建，
# cu-bridge 的官方入口 make_maca 本身就是 make 包装器，漏掉它等于漏掉整条构建链。
_ALLOWED_FILENAMES = {
    "BUILD",
    "BUILD.bazel",
    "CMakeLists.txt",
    "Dockerfile",
    "GNUmakefile",
    "Makefile",
    "makefile",
    "meson.build",
}
_EXCLUDED_DIRECTORIES = {
    ".git",
    ".venv",
    "__pycache__",
    "build",
    "dist",
    "node_modules",
    "target",
    "vendor",
    "venv",
}
_HIDDEN_CACHE_DIRECTORIES = {
    ".cache",
    ".hypothesis",
    ".mypy_cache",
    ".nox",
    ".pytest_cache",
    ".ruff_cache",
    ".tox",
}
# 测试运行器与基准框架的临时目录：内容是夹具的运行时副本，不属于仓库内容，
# 每次运行还会漂移（pytest 的 `--basetemp=.pytest-temp` 即属此类）。
# 扫描它们只会产生随时间变化、无法复核的噪音命中，因此整目录排除。
_SCRATCH_DIRECTORY_PREFIXES = (".benchmarks", ".pytest")


@dataclass(frozen=True, slots=True)
class IndexedFile:
    relative_path: str
    size: int
    sha256: str
    text: str
    line_offsets: array[int] = field(init=False, repr=False)

    def __post_init__(self) -> None:
        offsets = array("I", [0])
        offsets.extend(match.end() for match in re.finditer("\n", self.text))
        object.__setattr__(self, "line_offsets", offsets)


@dataclass(frozen=True, slots=True)
class IndexWarning:
    code: str
    relative_path: str
    message: str


@dataclass(frozen=True, slots=True)
class FileIndex:
    files: tuple[IndexedFile, ...]
    warnings: tuple[IndexWarning, ...]
    coverage: ScanCoverage | None = None

    @property
    def input_digest(self) -> str:
        """Digest the ordered set of indexed path/content pairs, not the whole tree."""
        payload = json.dumps(
            [(f.relative_path, f.sha256) for f in self.files],
            ensure_ascii=False,
            separators=(",", ":"),
        )
        return "sha256:" + hashlib.sha256(payload.encode("utf-8")).hexdigest()


def build_file_index(
    root: Path,
    *,
    max_files: int = 10_000,
    max_file_bytes: int = 1_048_576,
) -> FileIndex:
    """Build a deterministic text-only index without following symlinks."""
    if max_files <= 0 or max_file_bytes <= 0:
        raise ValueError("file index limits must be positive")

    root = Path(root)
    if not root.is_dir():
        raise MxReadyError(
            "SCAN_INTERNAL_ERROR",
            "待扫描的仓库目录不存在或不可读取。",
        )

    indexed_files: list[IndexedFile] = []
    warnings: list[IndexWarning] = []
    candidate_count = 0
    skipped: Counter[str] = Counter()

    for path, relative_path in _walk_candidate_files(root, warnings, skipped):
        candidate_count += 1
        if candidate_count > max_files:
            raise MxReadyError(
                "TOO_MANY_FILES",
                f"可分析源码文件超过 {max_files} 个限制。",
            )

        try:
            size = path.stat(follow_symlinks=False).st_size
        except OSError:
            warnings.append(
                IndexWarning(
                    code="FILE_READ_ERROR",
                    relative_path=relative_path,
                    message="无法读取该文件的元数据，已跳过。",
                )
            )
            continue

        if size > max_file_bytes:
            warnings.append(
                IndexWarning(
                    code="FILE_TOO_LARGE",
                    relative_path=relative_path,
                    message=f"文件超过 {max_file_bytes} 字节限制，已跳过。",
                )
            )
            continue

        try:
            content = path.read_bytes()
        except OSError:
            warnings.append(
                IndexWarning(
                    code="FILE_READ_ERROR",
                    relative_path=relative_path,
                    message="无法安全读取该文件，已跳过。",
                )
            )
            continue

        if len(content) > max_file_bytes:
            warnings.append(
                IndexWarning(
                    code="FILE_TOO_LARGE",
                    relative_path=relative_path,
                    message=f"文件超过 {max_file_bytes} 字节限制，已跳过。",
                )
            )
            continue
        if _looks_binary(content):
            warnings.append(
                IndexWarning(
                    code="BINARY_FILE_SKIPPED",
                    relative_path=relative_path,
                    message="文件包含二进制内容，已跳过。",
                )
            )
            continue

        text = _decode_text(content)
        if text is None:
            warnings.append(
                IndexWarning(
                    code="UNSUPPORTED_TEXT_ENCODING",
                    relative_path=relative_path,
                    message="文件不是 UTF-8 或 GB18030 文本，已跳过。",
                )
            )
            continue

        indexed_files.append(
            IndexedFile(
                relative_path=relative_path,
                size=len(content),
                sha256=hashlib.sha256(content).hexdigest(),
                text=text,
            )
        )

    skipped.update(w.code for w in warnings if w.code != "DIRECTORY_READ_ERROR")
    return FileIndex(
        coverage=ScanCoverage(
            analyzed_files=len(indexed_files),
            analyzed_bytes=sum(f.size for f in indexed_files),
            files_by_type=dict(
                sorted(
                    Counter(
                        Path(f.relative_path).suffix.lower() or Path(f.relative_path).name
                        for f in indexed_files
                    ).items()
                )
            ),
            excluded_directories=skipped.pop("EXCLUDED_DIRECTORY", 0),
            skipped_by_reason=dict(sorted(skipped.items())),
        ),
        files=tuple(sorted(indexed_files, key=lambda item: item.relative_path)),
        warnings=tuple(sorted(warnings, key=lambda item: (item.relative_path, item.code))),
    )


def _walk_candidate_files(
    root: Path,
    warnings: list[IndexWarning],
    skipped: Counter[str],
):
    pending = [root]
    while pending:
        directory = pending.pop()
        try:
            with os.scandir(directory) as entries:
                ordered_entries = sorted(entries, key=lambda item: item.name)
        except OSError:
            relative_path = _relative_path(directory, root)
            warnings.append(
                IndexWarning(
                    code="DIRECTORY_READ_ERROR",
                    relative_path=relative_path,
                    message="无法读取该目录，已跳过。",
                )
            )
            continue

        child_directories: list[Path] = []
        for entry in ordered_entries:
            try:
                if entry.is_symlink():
                    skipped["SYMLINK"] += 1
                    continue
                if entry.is_dir(follow_symlinks=False):
                    if not _is_excluded_directory(entry.name):
                        child_directories.append(Path(entry.path))
                    else:
                        skipped["EXCLUDED_DIRECTORY"] += 1
                    continue
                if not entry.is_file(follow_symlinks=False):
                    continue
            except OSError:
                skipped["ENTRY_READ_ERROR"] += 1
                continue

            path = Path(entry.path)
            if _is_allowed_file(path):
                yield path, _relative_path(path, root)
            else:
                skipped["UNSUPPORTED_FILE_TYPE"] += 1

        pending.extend(reversed(child_directories))


def _is_excluded_directory(name: str) -> bool:
    return (
        name in _EXCLUDED_DIRECTORIES
        or name in _HIDDEN_CACHE_DIRECTORIES
        or name.startswith(_SCRATCH_DIRECTORY_PREFIXES)
        or name.startswith(".")
        and "cache" in name.casefold()
    )


def is_candidate_path(path: PurePath) -> bool:
    """Check whether a relative path is in scope before opening the file."""
    return _is_allowed_file(path) and not any(
        _is_excluded_directory(part) for part in path.parts[:-1]
    )


def _is_allowed_file(path: PurePath) -> bool:
    return path.name in _ALLOWED_FILENAMES or path.suffix.casefold() in _ALLOWED_EXTENSIONS


def _relative_path(path: Path, root: Path) -> str:
    relative = path.relative_to(root).as_posix()
    return relative or "."


def _looks_binary(content: bytes) -> bool:
    return b"\x00" in content


def _decode_text(content: bytes) -> str | None:
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    return None
