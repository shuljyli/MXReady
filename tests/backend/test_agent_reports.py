"""Offline report evidence, workspace binding and actual model request boundaries."""

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from textual.widgets import Input

from mxready.agent.config import AgentConfig, ConfigStore, ProviderConfig
from mxready.agent.providers.base import Completion, ToolCall
from mxready.agent.tools.read import ReportSummaryTool, SearchFindingsTool
from mxready.tui.app import MXReadyApp
from mxready.tui.commands import format_command, parse_command
from mxready.tui.report_catalog import load_report

REPORTS = Path("examples/reports")


def _sample(name="causal-conv1d"):
    return load_report(REPORTS / f"{name}.json").report


def _architecture(report):
    return next(i for i, f in enumerate(report.findings, 1) if f.rule_id == "MXR-ARCH-002")


def test_report_tools_distinguish_snapshot_and_find_individual_evidence():
    report = _sample()
    number = _architecture(report)
    item = report.findings[number - 1]
    summary = ReportSummaryTool(lambda: report, "en").run({})
    assert "export snapshot" in summary and str(report.scan_id) in summary
    assert "ruleset" in summary
    item.occurrences[-1] = item.occurrences[-1].model_copy(
        update={"evidence": "only-the-last-location"}
    )
    tool = SearchFindingsTool(lambda: report)
    result = tool.run({"query": "only-the-last-location"})
    assert f"#{number} " in result and "MXR-ARCH-002" in result
    first = tool.run({"max_results": 1})
    second = tool.run({"max_results": 1, "offset": 1})
    assert "#1 " in first and "#2 " in second and "offset=1" in first


def test_finding_detail_paginates_positions_and_handles_legacy_reports():
    from mxready.agent.tools.base import ToolError
    from mxready.agent.tools.read import FindingDetailTool

    report = _sample()
    number = _architecture(report)
    item = report.findings[number - 1]
    tool = FindingDetailTool(lambda: report, "en")
    first = tool.run({"number": number})
    assert "18 hits" in first and "9 distinct" in first
    assert item.evidence in first and item.references[0].url in first
    assert "1/2" in first and "setup.py:199" not in first
    assert "setup.py:199" in tool.run({"number": number, "page": 2})
    for args in ({"number": 0}, {"number": True}, {"number": 1000}, {"number": number, "page": 3}):
        with pytest.raises(ToolError):
            tool.run(args)
    report = _sample("nvidia-apex")
    number = next(i for i, f in enumerate(report.findings, 1) if f.count > 1)
    item = report.findings[number - 1]
    unsafe = item.references[0].model_copy(update={"title": "unsafe\x07"})
    report.findings[number - 1] = item.model_copy(
        update={"evidence": "sample\x1b[2J\u202e", "references": [unsafe]}
    )
    result = tool.run({"number": number})
    assert "aggregate only" in result and "distinct" not in result
    assert "sample" in result and "\x1b" not in result and "\u202e" not in result
    assert "\x07" not in result
    assert "No scan report" in FindingDetailTool(lambda: None, "en").run({"number": 1})


@pytest.mark.parametrize(
    "value", ["/detail", "/detail 0", "/detail 1 -1", "/detail x", "/detail 1 2 3"]
)
def test_detail_validates_positive_indices(value):
    with pytest.raises(ValueError):
        parse_command(value)
    command = parse_command("/detail 12 2")
    assert parse_command(format_command(command)) == command


async def _submit(app, pilot, value):
    entry = app.query_one("#command", Input)
    entry.value = value
    done = asyncio.Event()
    assert app.call_after_refresh(done.set)
    await asyncio.wait_for(done.wait(), 5)
    await pilot.press("enter")
    await app.workers.wait_for_complete()


def test_detail_in_filtered_list_needs_no_key_or_model(tmp_path):
    report = _sample()
    number = _architecture(report)
    (tmp_path / "report.json").write_text(report.model_dump_json(), encoding="utf-8")

    async def scenario():
        app = MXReadyApp(project_dir=tmp_path)
        async with app.run_test(size=(72, 30)) as pilot:
            await app._state_ready.wait()
            await _submit(app, pilot, "/report report.json")
            await _submit(app, pilot, "/findings --rule MXR-ARCH-002")
            assert any(f"#{number} " in str(line) for line in app._transcript)
            await _submit(app, pilot, f"/detail {number} 2")
            result = "".join(str(v) for v in app._transcript)
            assert "setup.py:199" in result and "18 次" in result
            assert app.filters.rule_id == "MXR-ARCH-002" and app.finding_page == 1
            assert app.workspace_mode == "scan" and app._agent_session is None
            await _submit(app, pilot, "/detail 999999")
            assert "范围" in str(app._transcript[-1])

    asyncio.run(scenario())


def test_agent_never_mixes_report_histories_or_unverified_local_files(tmp_path, monkeypatch):
    calls = []

    class Offline:
        def complete(self, messages, tools):
            calls.append(([m.content for m in messages], {t.name for t in tools}))
            if messages[-1].role == "user":
                return Completion("", (ToolCall("t", "report_summary"),))
            return Completion("done")

    monkeypatch.setattr("mxready.agent.providers.build_provider", lambda *_: Offline())
    store = ConfigStore(tmp_path / "agent")
    provider = ProviderConfig("mock", "openai", "https://offline.invalid", "fake-model", "fake")
    store.save(AgentConfig().with_provider(provider))

    async def scenario():
        app = MXReadyApp(project_dir=tmp_path, agent_dir=tmp_path / "agent", language="en")
        app._resolve_secret = AsyncMock(return_value="dummy")
        app._approve_action = AsyncMock(return_value=True)
        async with app.run_test():
            await app._state_ready.wait()

            async def ask(name, question):
                await app._open_report(REPORTS / f"{name}.json")
                await app._switch_workspace("code")
                await app._agent_request(question)
                await app._switch_workspace("scan")

            await ask("causal-conv1d", "first question")
            assert len(calls) == 2
            assert calls[-1][1] == {
                "report_summary",
                "search_findings",
                "finding_detail",
                "migration_plan",
            }
            assert "Dao-AILab" in calls[-1][0][-1]
            await ask("causal-conv1d", "follow up")
            assert "first question" in calls[-1][0]
            await ask("causal-conv1d-patched", "after patch")
            assert "first question" not in calls[-1][0]
            assert any("identity conflict" in str(line).lower() for line in app._transcript)
            await ask("bitsandbytes", "other repository")
            assert not any("causal-conv1d" in msg or "after patch" in msg for msg in calls[-1][0])
            assert "bitsandbytes" in calls[-1][0][-1]
            assert "first question" not in app.code_history
            assert any("first question" in str(line) for line in app._transcripts["code"])
            await app._switch_workspace("code")
            await app._set_elevated(True)
            assert not app.agent_elevated
            assert "report only" in app._permissions_text().lower()

    asyncio.run(scenario())


def test_source_requires_matching_remote_head_and_indexed_content(tmp_path, report_factory):
    import subprocess

    from mxready.models import ScanSource
    from mxready.repository.local import matches_workspace
    from mxready.scanning.indexer import build_file_index

    def git(*args):
        return subprocess.check_output(["git", "-C", str(tmp_path), *args], text=True).strip()

    git("init", "-q")
    git("remote", "add", "origin", "git@github.com:example/project.git")
    kernel = tmp_path / "kernel.cu"
    kernel.write_text("int x;\n", encoding="utf-8")
    git("add", "kernel.cu")
    git("-c", "user.email=test@example.org", "-c", "user.name=test", "commit", "-qm", "seed")
    head = git("rev-parse", "HEAD")
    report = report_factory(commit=head)
    assert not matches_workspace(tmp_path, report)
    source = ScanSource(
        kind="git-commit",
        actual_commit=head,
        dirty=False,
        input_digest=build_file_index(tmp_path).input_digest,
    )
    report = report.model_copy(update={"source": source})
    assert matches_workspace(tmp_path, report)
    other_head = report.repository.model_copy(update={"commit": "f" * 40})
    assert not matches_workspace(tmp_path, report.model_copy(update={"repository": other_head}))
    git("remote", "set-url", "origin", "https://github.com/example/other")
    assert not matches_workspace(tmp_path, report)
    git("remote", "set-url", "origin", "https://github.com/example/project")
    kernel.write_text("int y;\n", encoding="utf-8")
    assert not matches_workspace(tmp_path, report)
    dirty = source.model_copy(update={"kind": "working-tree", "dirty": True})
    assert not matches_workspace(tmp_path, report.model_copy(update={"source": dirty}))
    dirty = dirty.model_copy(update={"input_digest": build_file_index(tmp_path).input_digest})
    report = report.model_copy(update={"source": dirty})
    assert matches_workspace(tmp_path, report)
    kernel.write_text("int z;\n", encoding="utf-8")
    assert not matches_workspace(tmp_path, report)


def test_first_report_prompt_allows_escape_and_names_destination(tmp_path, monkeypatch):
    from mxready.tui.approval import ApprovalScreen

    calls = []

    class Offline:
        def complete(self, messages, tools):
            calls.append(messages[-1].content)
            if messages[-1].role == "user":
                return Completion("", (ToolCall("t", "finding_detail", '{"number":6}'),))
            return Completion("done")

    monkeypatch.setattr("mxready.agent.providers.build_provider", lambda *_: Offline())
    store = ConfigStore(tmp_path / "agent")
    provider = ProviderConfig("mock", "openai", "https://offline.invalid", "fake-model", "fake")
    store.save(AgentConfig().with_provider(provider))

    async def scenario():
        app = MXReadyApp(project_dir=tmp_path, agent_dir=tmp_path / "agent", language="en")
        app._resolve_secret = AsyncMock(return_value="dummy")
        async with app.run_test(size=(100, 32)) as pilot:
            await app._state_ready.wait()
            await app._open_report(REPORTS / "causal-conv1d.json")
            await app._switch_workspace("code")
            for key in ("escape", "y"):
                entry = app.query_one("#command", Input)
                entry.focus()
                entry.value = "Explain #6"
                await pilot.press("enter")
                async with asyncio.timeout(5):
                    while not isinstance(app.screen, ApprovalScreen):
                        refreshed = asyncio.Event()
                        assert app.call_after_refresh(refreshed.set)
                        await refreshed.wait()
                assert "offline.invalid" in app.screen.detail
                assert "Only the current report" in app.screen.detail
                assert calls == []
                await pilot.press(key)
                await asyncio.wait_for(app.workers.wait_for_complete(), 5)
            assert len(calls) == 2 and "18 hits" in calls[-1]
            await _submit(app, pilot, "Follow up")
            assert len(calls) == 4

    asyncio.run(scenario())


def test_changed_workspace_removes_tools_and_revokes_elevation(tmp_path, monkeypatch):
    from unittest.mock import Mock

    matched = Mock(return_value=True)
    monkeypatch.setattr("mxready.tui.app.matches_workspace", matched)
    calls = []

    class Offline:
        def complete(self, messages, tools):
            calls.append(([m.content for m in messages], {t.name for t in tools}))
            return Completion("done")

    monkeypatch.setattr("mxready.agent.providers.build_provider", lambda *_: Offline())
    store = ConfigStore(tmp_path / "agent")
    provider = ProviderConfig("mock", "openai", "https://offline.invalid", "fake-model", "fake")
    store.save(AgentConfig().with_provider(provider))

    async def scenario():
        app = MXReadyApp(project_dir=tmp_path, agent_dir=tmp_path / "agent", language="en")
        app._resolve_secret = AsyncMock(return_value="dummy")
        app._approve_action = AsyncMock(return_value=True)
        async with app.run_test():
            await app._state_ready.wait()
            await app._open_report(REPORTS / "causal-conv1d.json")
            await app._switch_workspace("code")
            await app._set_elevated(True)
            assert app.agent_elevated
            await app._agent_request("local question")
            assert "read_file" in calls[-1][1]
            matched.return_value = False
            await app._agent_request("remote question")
            assert not app.agent_elevated and "read_file" not in calls[-1][1]
            assert "local question" not in calls[-1][0]
            assert str(tmp_path) not in calls[-1][0][0]
            assert app._approve_action.await_count == 3

    asyncio.run(scenario())
