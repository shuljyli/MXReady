"""Test an actual stdio session against a disposable checkout, without fetching anything."""

import asyncio
import os
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("mcp.server.fastmcp")
from mcp import ClientSession, StdioServerParameters  # noqa: E402
from mcp.client.stdio import stdio_client  # noqa: E402


def checkout(root: Path):
    root.mkdir()

    def git(*args):
        subprocess.run(
            [
                "git",
                "-c",
                "user.name=Fixture",
                "-c",
                "user.email=test@example.invalid",
                "-c",
                "commit.gpgsign=false",
                *args,
            ],
            cwd=root,
            check=True,
            capture_output=True,
        )

    git("init")
    git("remote", "add", "origin", "https://github.com/example/project.git")
    (root / "setup.py").write_text("raise RuntimeError('never run this file')\n")
    (root / "example.cu").write_text("int lane = threadIdx.x % 32;\n")
    git("add", ".")
    git("commit", "-m", "fixture")


def test_workspace_rescan(tmp_path):
    root = tmp_path / "with spaces"
    checkout(root)

    async def scenario():
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "mxready.mcp.server", "--workspace", str(root)],
            cwd=tmp_path,
            env={
                **{k: v for k, v in os.environ.items() if not k.startswith("MXREADY_")},
                "MXREADY_DATA_DIR": str(tmp_path / "data"),
                "MXREADY_TEMP_DIR": str(tmp_path / "temp"),
            },
        )
        async with (
            asyncio.timeout(55),
            stdio_client(params) as streams,
            ClientSession(*streams) as client,
        ):
            await client.initialize()
            tools = {t.name: t for t in (await client.list_tools()).tools}
            assert "path" not in tools["scan_workspace"].inputSchema["properties"]
            assert len(tools) == 9

            async def call(name, **kwargs):
                res = await client.call_tool(name, kwargs)
                assert not res.isError, res.content
                assert "error" not in res.structuredContent, res.structuredContent
                return res.structuredContent

            first = await call("scan_workspace")
            assert first["source"]["kind"] == "git-commit"
            sid = first["scan_id"]
            task = (await call("get_migration_plan", scan_id=sid))["tasks"][0]
            number = task["locations"][0]["number"]
            detail = await call("get_finding_detail", scan_id=sid, number=number)
            assert task["rule_id"] == detail["rule_id"] and detail["hits"]
            assert detail["file"] == "example.cu"
            (root / "example.cu").write_text("int lane = 0;\n")
            second = await call("scan_workspace")
            assert second["source"]["kind"] == "working-tree"
            assert second["source"]["input_digest"] != first["source"]["input_digest"]
            assert second["scan_id"] != sid
            diff = await call("compare_reports", baseline_id=sid, current_id=second["scan_id"])
            assert diff["conditions_status"] == "same"
            assert diff["counts"]["removed"] > 0
            assert (await call("get_report", scan_id=sid))["source"] == first["source"]
            assert not (tmp_path / "data" / "mxready.db").exists()

    asyncio.run(scenario())


def test_workspace_requires_explicit_root(tmp_path):
    from mxready_mcp.workspace import Workspace

    with pytest.raises(ValueError):
        Workspace(Path("."))
    with pytest.raises(ValueError):
        Workspace(tmp_path / "absent")
    checkout(tmp_path / "root")
    nested = tmp_path / "root" / "nested"
    nested.mkdir()
    with pytest.raises(ValueError, match="repository root"):
        Workspace(nested).scan()


def test_workspace_rejects_replaced_checkout(tmp_path):
    from mxready_mcp.workspace import Workspace

    root = tmp_path / "project"
    checkout(root)
    workspace = Workspace(root)
    # A link created after selection must not redirect the scan.
    other = tmp_path / "other"
    other.mkdir()
    target = tmp_path / "other" / "link"
    try:
        target.symlink_to(root, target_is_directory=True)
    except OSError:
        pytest.skip("Symlinks unavailable")
    assert Workspace(target).root == workspace.root
    root.rename(tmp_path / "old")
    root.symlink_to(other, target_is_directory=True)
    with pytest.raises(ValueError, match="moved"):
        workspace.scan()
