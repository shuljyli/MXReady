"""Optional wheel evidence for a reviewed project command (standard library only)."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import zlib
from importlib.metadata import distributions
from pathlib import Path
from typing import IO, Any, Literal, TypedDict, cast
from zipfile import ZIP_DEFLATED, ZIP_STORED, BadZipFile, ZipFile

PROBE_PREFIX = "MXREADY_WHEEL_ORIGIN_V1 "
SHA256_PATTERN = r"^[0-9a-f]{64}$"
MODULE_PATTERN = r"^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)*$"
DISTRIBUTION_PATTERN = r"^[a-z0-9]+(-[a-z0-9]+)*$"
MEMBER_PATTERN = r"^[A-Za-z0-9_][A-Za-z0-9_.-]*(/[A-Za-z0-9_][A-Za-z0-9_.-]*)*$"
MAX_LABEL_LENGTH = 256
_MAX_JSON_BYTES = 16_384
_MAX_WHEEL_BYTES = 512 * 1024**2
_MAX_MEMBER_BYTES = 256 * 1024**2
_MAX_PATCH_BYTES = 16 * 1024**2
_TARGET_PATTERNS = {
    "module": MODULE_PATTERN,
    "distribution": DISTRIBUTION_PATTERN,
    "wheel_member": MEMBER_PATTERN,
}


class BuildManifest(TypedDict):
    schema_version: Literal["1.0"]
    upstream_commit: str
    command_id: str
    module: str
    distribution: str
    wheel_member: str
    patch_sha256: str
    wheel_sha256: str


class WheelProbe(TypedDict):
    origin: Literal["distribution-file", "different-file", "unavailable"]
    module_file_sha256: str | None
    installed_wheel_sha256: str | None


class BuildEvidence(BuildManifest):
    observed_patch_sha256: str | None
    observed_wheel_sha256: str | None
    wheel_member_sha256: str | None
    probe: WheelProbe | None


def _matches(value: Any, pattern: str) -> bool:
    return (
        isinstance(value, str)
        and len(value) <= MAX_LABEL_LENGTH
        and re.fullmatch(pattern, value) is not None
    )


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate evidence field")
        result[key] = value
    return result


def collect_build_evidence(path: Path, patch: Path | None, wheel: Path | None) -> BuildEvidence:
    try:
        if not path.is_file():
            raise ValueError("build evidence input must be a regular file")
        with path.open("rb") as stream:
            payload = stream.read(_MAX_JSON_BYTES + 1)
        if len(payload) > _MAX_JSON_BYTES:
            raise ValueError("build evidence input is too large")
        document = json.loads(payload, object_pairs_hook=_unique_object)
    except (OSError, ValueError, RecursionError) as error:
        raise ValueError("Build evidence input must be bounded JSON") from error

    patterns = {
        **_TARGET_PATTERNS,
        "schema_version": r"1\.0",
        "upstream_commit": r"[0-9a-f]{40}",
        "command_id": r"[a-z0-9][a-z0-9-]{0,63}",
        "patch_sha256": SHA256_PATTERN,
        "wheel_sha256": SHA256_PATTERN,
    }
    if (
        not isinstance(document, dict)
        or set(document) != set(patterns)
        or any(not _matches(document[key], pattern) for key, pattern in patterns.items())
    ):
        raise ValueError("Build evidence input does not match version 1.0")
    declaration = cast(BuildManifest, document)
    wheel_hash, member_hash = _wheel_digests(wheel, declaration["wheel_member"])
    return {
        **declaration,
        "observed_patch_sha256": _file_digest(patch, _MAX_PATCH_BYTES),
        "observed_wheel_sha256": wheel_hash,
        "wheel_member_sha256": member_hash,
        "probe": None,
    }


def _digest(stream: IO[bytes], limit: int) -> str | None:
    digest = hashlib.sha256()
    size = 0
    while chunk := stream.read(1024**2):
        size += len(chunk)
        if size > limit:
            return None
        digest.update(chunk)
    return digest.hexdigest()


def _file_digest(path: Path | None, limit: int) -> str | None:
    try:
        if path is not None and path.is_file() and path.stat().st_size <= limit:
            with path.open("rb") as stream:
                return _digest(stream, limit)
    except (OSError, ValueError, RuntimeError):
        pass
    return None


def _wheel_digests(path: Path | None, member_name: str) -> tuple[str | None, str | None]:
    wheel_hash = None
    member_hash = None
    try:
        if (
            path
            and path.suffix == ".whl"
            and path.is_file()
            and path.stat().st_size <= _MAX_WHEEL_BYTES
        ):
            with path.open("rb") as stream:
                initial = os.fstat(stream.fileno())
                wheel_hash = _digest(stream, _MAX_WHEEL_BYTES)
                if wheel_hash is not None:
                    with ZipFile(stream) as archive:
                        entries = [
                            entry for entry in archive.infolist() if entry.filename == member_name
                        ]
                        if (
                            len(entries) == 1
                            and entries[0].file_size <= _MAX_MEMBER_BYTES
                            and entries[0].compress_type in (ZIP_STORED, ZIP_DEFLATED)
                        ):
                            with archive.open(entries[0]) as member:
                                member_hash = _digest(member, _MAX_MEMBER_BYTES)
                current = os.fstat(stream.fileno())
                if (initial.st_size, initial.st_mtime_ns, initial.st_ctime_ns) != (
                    current.st_size,
                    current.st_mtime_ns,
                    current.st_ctime_ns,
                ):
                    return None, None
    except (OSError, ValueError, RuntimeError, BadZipFile, zlib.error):
        pass
    return wheel_hash, member_hash


def emit_wheel_origin(module: str, distribution: str, wheel_member: str) -> None:
    """Emit a bounded observation from the process that already imported the tested module."""
    target = {"module": module, "distribution": distribution, "wheel_member": wheel_member}
    if any(not _matches(target[key], pattern) for key, pattern in _TARGET_PATTERNS.items()):
        raise ValueError("Invalid wheel probe target")
    probe = _observe_import(module, distribution, wheel_member)
    print(PROBE_PREFIX + json.dumps({**target, **probe}), flush=True)


def _observe_import(module: str, distribution: str, wheel_member: str) -> WheelProbe:
    probe: WheelProbe = {
        "origin": "unavailable",
        "module_file_sha256": None,
        "installed_wheel_sha256": None,
    }
    imported = sys.modules.get(module)
    origin = getattr(getattr(imported, "__spec__", None), "origin", None)
    if not isinstance(origin, str) or not Path(origin).is_absolute():
        return probe
    path = Path(origin)
    try:
        installed = list(distributions(name=distribution))
        if len(installed) != 1:
            return probe
        package = installed[0]
        files = package.files
        if not files or sum(item.as_posix() == wheel_member for item in files) != 1:
            return probe
        location = package.locate_file("")
        if not isinstance(location, Path):
            return probe
        root = location.resolve()
        expected = root / wheel_member
        if path.absolute() != expected or path.resolve() != expected:
            probe["origin"] = "different-file"
        else:
            probe["module_file_sha256"] = _file_digest(expected, _MAX_MEMBER_BYTES)
            if probe["module_file_sha256"] is not None:
                probe["origin"] = "distribution-file"
        probe["installed_wheel_sha256"] = _installed_archive_digest(
            package.read_text("direct_url.json")
        )
    except (OSError, ValueError, RuntimeError):
        pass
    return probe


def _installed_archive_digest(text: str | None) -> str | None:
    if not text or len(text) > _MAX_JSON_BYTES:
        return None
    try:
        data = json.loads(text, object_pairs_hook=_unique_object)
        if "dir_info" in data or "vcs_info" in data:
            return None
        archive = data["archive_info"]
        digest = archive.get("hashes", {}).get("sha256")
        if "hash" in archive:
            algorithm, _, legacy_digest = archive["hash"].partition("=")
            if algorithm == "sha256":
                if digest is not None and digest != legacy_digest:
                    return None
                digest = legacy_digest
        if _matches(digest, SHA256_PATTERN):
            return cast(str, digest)
    except (AttributeError, KeyError, TypeError, ValueError, RecursionError):
        pass
    return None


def extract_wheel_probe(
    stdout: str, evidence: BuildEvidence, *, passed: bool
) -> tuple[str, WheelProbe | None]:
    lines = stdout.splitlines(keepends=True)
    markers = [line.removeprefix(PROBE_PREFIX) for line in lines if line.startswith(PROBE_PREFIX)]
    public_stdout = "".join(line for line in lines if not line.startswith(PROBE_PREFIX))
    if not passed or len(markers) != 1 or stdout.endswith("[TRUNCATED]"):
        return public_stdout, None
    try:
        data = json.loads(markers[0], object_pairs_hook=_unique_object)
        if not isinstance(data, dict) or set(data) != {
            *_TARGET_PATTERNS,
            "origin",
            "module_file_sha256",
            "installed_wheel_sha256",
        }:
            return public_stdout, None
        if (
            data.pop("module") != evidence["module"]
            or data.pop("distribution") != evidence["distribution"]
            or data.pop("wheel_member") != evidence["wheel_member"]
        ):
            return public_stdout, None
        if data["origin"] not in ("distribution-file", "different-file", "unavailable"):
            return public_stdout, None
        for key in ("module_file_sha256", "installed_wheel_sha256"):
            if data[key] is not None and not _matches(data[key], SHA256_PATTERN):
                return public_stdout, None
        return public_stdout, cast(WheelProbe, data)
    except (ValueError, RecursionError):
        return public_stdout, None
