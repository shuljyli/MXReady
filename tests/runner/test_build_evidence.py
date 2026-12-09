from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from subprocess import CompletedProcess
from zipfile import ZipFile

import pytest

from mxready_runner import evidence
from mxready_runner.execute import run_manifest
from mxready_runner.schema import ManifestError

MODULE = "mxready_evidence_fixture"
MEMBER = f"{MODULE}.py"
CONTENT = b"VALUE = 42\n"


def test_extension_cpp_example_matches_the_build_evidence_schema():
    example = (
        Path(__file__).resolve().parents[2]
        / "examples"
        / "hardware"
        / "build-evidence.example.json"
    )
    document = json.loads(example.read_text(encoding="utf-8"))
    collected = evidence.collect_build_evidence(example, patch=None, wheel=None)

    assert collected["command_id"] == "extension-cpp-cuda-smoke"
    assert collected["module"] == document["module"]
    assert collected["wheel_member"] == document["wheel_member"]
    assert collected["observed_wheel_sha256"] is None
    assert collected["probe"] is None


@pytest.fixture
def build_inputs(tmp_path):
    patch = tmp_path / "migration.patch"
    patch.write_bytes(b"synthetic patch\n")
    wheel = tmp_path / "mxready_evidence_fixture-1.0-py3-none-any.whl"
    with ZipFile(wheel, "w") as archive:
        archive.writestr(MEMBER, CONTENT)
    document = {
        "schema_version": "1.0",
        "upstream_commit": "a" * 40,
        "command_id": "tests",
        "module": MODULE,
        "distribution": "mxready-evidence-fixture",
        "wheel_member": MEMBER,
        "patch_sha256": hashlib.sha256(patch.read_bytes()).hexdigest(),
        "wheel_sha256": hashlib.sha256(wheel.read_bytes()).hexdigest(),
    }
    sidecar = tmp_path / "build.json"
    sidecar.write_text(json.dumps(document), encoding="utf-8")
    return sidecar, patch, wheel, document


@pytest.mark.parametrize("source", ["installed", "other-wheel", "shadow", "missing"])
def test_probe_compares_the_file_imported_by_the_project_command(
    tmp_path, manifest_path, build_inputs, monkeypatch, source
):
    sidecar, patch, wheel, document = build_inputs
    site = tmp_path / "site"
    site.mkdir()
    (site / MEMBER).write_bytes(CONTENT)
    info = site / "mxready_evidence_fixture-1.0.dist-info"
    info.mkdir()
    (info / "METADATA").write_text("Name: mxready-evidence-fixture\nVersion: 1.0\n")
    (info / "RECORD").write_text(f"{MEMBER},,\n")
    archive_hash = "b" * 64 if source == "other-wheel" else document["wheel_sha256"]
    if source != "missing":
        (info / "direct_url.json").write_text(
            json.dumps(
                {
                    "url": "file:///home/private-user/build.whl",
                    "archive_info": {"hashes": {"sha256": archive_hash}},
                }
            )
        )
    shadow = tmp_path / "shadow"
    shadow.mkdir()
    (shadow / MEMBER).write_bytes(CONTENT)  # byte-for-byte identical, different source
    bundle_helper = str(Path(evidence.__file__).resolve())
    command = [
        sys.executable,
        "-c",
        (
            f"import sys, runpy; sys.path[:0] = {[str(site)]!r}; "
            f"sys.path[:0] = {[str(shadow)] if source == 'shadow' else []!r}; "
            f"import {MODULE} as tested; assert tested.VALUE == 42; "
            f"runpy.run_path({bundle_helper!r})['emit_wheel_origin']"
            f"({MODULE!r}, {document['distribution']!r}, {MEMBER!r})"
        ),
    ]
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["project_commands"][0]["command"] = command
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    monkeypatch.setattr(
        "mxready_runner.execute.verify_repository",
        lambda root, commit: {
            "working_directory": str(root),
            "commit": commit,
            "dirty": False,
        },
    )

    result = run_manifest(
        manifest_path,
        approve=lambda _: True,
        repository_dir=tmp_path,
        build_evidence_path=sidecar,
        patch_path=patch,
        wheel_path=wheel,
    )
    data = result.to_dict()["build_evidence"]
    expected = {
        "installed": ("distribution-file", document["wheel_sha256"]),
        "other-wheel": ("distribution-file", "b" * 64),
        "shadow": ("different-file", document["wheel_sha256"]),
        "missing": ("distribution-file", None),
    }
    assert result.commands[0].status == "passed", result.commands[0].stderr
    assert data["observed_patch_sha256"] == document["patch_sha256"]
    assert data["observed_wheel_sha256"] == document["wheel_sha256"]
    assert data["wheel_member_sha256"] == hashlib.sha256(CONTENT).hexdigest()
    assert data["probe"]["module_file_sha256"] == (
        None if source == "shadow" else hashlib.sha256(CONTENT).hexdigest()
    )
    assert (data["probe"]["origin"], data["probe"]["installed_wheel_sha256"]) == expected[source]
    assert "private-user" not in json.dumps(data)
    assert not result.commands[0].stdout


def test_evidence_respects_approval_and_bounds_probe_output(
    tmp_path,
    manifest_path,
    build_inputs,
    monkeypatch,
):
    sidecar, patch, wheel, document = build_inputs
    monkeypatch.setattr(
        "mxready_runner.execute.verify_repository",
        lambda root, commit: {
            "working_directory": str(root),
            "commit": commit,
            "dirty": False,
        },
    )

    def blocked(*args, **kwargs):
        pytest.fail("Cancellation must not read evidence files or run project commands")

    with monkeypatch.context() as context:
        context.setattr("mxready_runner.execute.collect_build_evidence", blocked)
        result = run_manifest(
            manifest_path,
            approve=lambda _: False,
            command_runner=blocked,
            build_evidence_path=sidecar,
            patch_path=patch,
            wheel_path=wheel,
        )
    assert result.overall_status == "cancelled"
    assert "build_evidence" not in result.to_dict()

    marker = evidence.PROBE_PREFIX + json.dumps(
        {
            **{key: document[key] for key in ("module", "distribution", "wheel_member")},
            "origin": "distribution-file",
            "module_file_sha256": "c" * 64,
            "installed_wheel_sha256": document["wheel_sha256"],
        }
    )
    for code, out in [(1, marker), (0, marker + "\n" + marker), (0, marker + "\n[TRUNCATED]")]:
        process = CompletedProcess([], code, out, "")
        result = run_manifest(
            manifest_path,
            approve=lambda _: True,
            command_runner=lambda *args, process=process, **kwargs: process,
            repository_dir=tmp_path,
            build_evidence_path=sidecar,
        )
        data = result.to_dict()["build_evidence"]
        assert data["probe"] is None
        assert data["observed_patch_sha256"] is None
        assert data["observed_wheel_sha256"] is None
        assert evidence.PROBE_PREFIX not in result.commands[0].stdout

    document["upstream_commit"] = "b" * 40
    sidecar.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(ManifestError, match="checkout"):
        run_manifest(
            manifest_path,
            approve=lambda _: True,
            command_runner=blocked,
            repository_dir=tmp_path,
            build_evidence_path=sidecar,
        )
