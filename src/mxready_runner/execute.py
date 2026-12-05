from __future__ import annotations

import hashlib
import json
import os
import shlex
import time
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from subprocess import TimeoutExpired
from typing import Literal

from mxready_runner import __version__
from mxready_runner.evidence import collect_build_evidence, extract_wheel_probe
from mxready_runner.inspect import (
    CommandRunner,
    collect_environment,
    environment_checks_passed,
    run_command,
)
from mxready_runner.redact import sanitize_output
from mxready_runner.schema import CommandResult, ManifestError, RunResult, load_manifest


def run_manifest(
    manifest_path: Path,
    *,
    approve: Callable[[list[str]], bool],
    repository_dir: Path | None = None,
    command_runner: CommandRunner = run_command,
    build_evidence_path: Path | None = None,
    patch_path: Path | None = None,
    wheel_path: Path | None = None,
) -> RunResult:
    manifest = load_manifest(manifest_path)
    if build_evidence_path is None and (patch_path is not None or wheel_path is not None):
        raise ManifestError("--patch and --wheel require --build-evidence")
    if build_evidence_path is not None and not manifest.project_commands:
        raise ManifestError("Build evidence requires a reviewed project command")
    started_at = _utc_now()
    checks = collect_environment(command_runner, manifest.checks)
    fingerprint = environment_fingerprint(checks)
    reviewed_commands = [shlex.join(item.command) for item in manifest.project_commands]

    if reviewed_commands and not approve(reviewed_commands):
        return RunResult(
            schema_version="1.0",
            scan_id=manifest.scan_id,
            repository_commit=manifest.repository_commit,
            runner_version=__version__,
            environment_fingerprint=fingerprint,
            checks=checks,
            commands=[],
            started_at=started_at,
            finished_at=_utc_now(),
            overall_status="cancelled",
        )

    root = (repository_dir or Path.cwd()).resolve()
    repository_state = (
        verify_repository(root, manifest.repository_commit) if manifest.project_commands else None
    )
    evidence = None
    if build_evidence_path is not None:
        try:
            evidence = collect_build_evidence(build_evidence_path, patch_path, wheel_path)
        except ValueError as error:
            raise ManifestError(str(error)) from error
        if evidence["upstream_commit"] != manifest.repository_commit:
            raise ManifestError("Build evidence upstream commit must match the verified checkout")
        if evidence["command_id"] not in {command.id for command in manifest.project_commands}:
            raise ManifestError("Build evidence must name a manifest project command")

    results: list[CommandResult] = []
    for command in manifest.project_commands:
        command_started = time.monotonic()
        try:
            process = command_runner(
                command.command,
                timeout=command.timeout_seconds,
                cwd=root,
            )
            command_status: Literal["passed", "failed"] = (
                "passed" if process.returncode == 0 else "failed"
            )
            stdout = process.stdout
            if evidence is not None and command.id == evidence["command_id"]:
                stdout, evidence["probe"] = extract_wheel_probe(
                    stdout, evidence, passed=command_status == "passed"
                )
            result = CommandResult(
                id=command.id,
                command=_sanitize_command(command.command),
                timeout_seconds=command.timeout_seconds,
                status=command_status,
                return_code=process.returncode,
                stdout=sanitize_output(stdout),
                stderr=sanitize_output(process.stderr),
                duration_ms=_duration_ms(command_started),
            )
        except TimeoutExpired as error:
            stdout = _timeout_stream(error.stdout)
            if evidence is not None and command.id == evidence["command_id"]:
                stdout, _ = extract_wheel_probe(stdout, evidence, passed=False)
            result = CommandResult(
                id=command.id,
                command=_sanitize_command(command.command),
                timeout_seconds=command.timeout_seconds,
                status="timeout",
                return_code=None,
                stdout=sanitize_output(stdout),
                stderr=sanitize_output(_timeout_stream(error.stderr)),
                duration_ms=_duration_ms(command_started),
            )
        except OSError as error:
            result = CommandResult(
                id=command.id,
                command=_sanitize_command(command.command),
                timeout_seconds=command.timeout_seconds,
                status="failed",
                return_code=None,
                stdout="",
                stderr=sanitize_output(str(error)),
                duration_ms=_duration_ms(command_started),
            )
        results.append(result)

    if manifest.project_commands:
        verify_repository(root, manifest.repository_commit)
    overall_status: Literal["passed", "failed"] = (
        "passed"
        if environment_checks_passed(checks) and all(item.status == "passed" for item in results)
        else "failed"
    )
    return RunResult(
        schema_version="1.0",
        scan_id=manifest.scan_id,
        repository_commit=manifest.repository_commit,
        runner_version=__version__,
        environment_fingerprint=fingerprint,
        checks=checks,
        commands=results,
        started_at=started_at,
        finished_at=_utc_now(),
        overall_status=overall_status,
        repository_state=repository_state,
        build_evidence=evidence,
    )


def verify_repository(root: Path, expected_commit: str) -> dict[str, str | bool]:
    """Fail closed before/after project commands; never infer HEAD from the manifest."""
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}

    def git(*args: str) -> str:
        try:
            result = run_command(["git", *args], cwd=root, env=env, timeout=15)
        except (OSError, TimeoutExpired) as error:
            raise ManifestError("Cannot inspect repository with Git") from error
        if result.returncode:
            raise ManifestError("Cannot inspect repository with Git")
        return result.stdout.strip()

    actual_root = Path(git("rev-parse", "--show-toplevel")).resolve()
    if actual_root != root:
        raise ManifestError("--repo-dir must be the repository root")
    commit = git("rev-parse", "HEAD")
    if commit != expected_commit:
        raise ManifestError("Repository commit does not match the manifest")
    if git("status", "--porcelain", "--untracked-files=all", "--ignore-submodules=none"):
        raise ManifestError(
            "Repository is dirty; use a clean checkout and keep runner outputs outside it"
        )
    return {"working_directory": str(root), "commit": commit, "dirty": False}


def environment_fingerprint(checks) -> str:
    public_summary = [
        {
            "id": item.id,
            "status": item.status,
            "return_code": item.return_code,
            "stdout": item.stdout,
            "stderr": item.stderr,
        }
        for item in checks
    ]
    payload = json.dumps(
        public_summary,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return f"sha256:{hashlib.sha256(payload).hexdigest()}"


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _duration_ms(started: float) -> int:
    return max(0, round((time.monotonic() - started) * 1_000))


def _timeout_stream(value: bytes | str | None) -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return value or ""


def _sanitize_command(command: list[str]) -> list[str]:
    return [sanitize_output(argument) for argument in command]
