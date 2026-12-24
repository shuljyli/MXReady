"""Exercise the terminal-to-provider boundary with no real keys or network."""

import asyncio
from unittest.mock import AsyncMock

from test_tui_app import _after_refresh
from test_tui_report_browser import finding
from test_tui_workflows import submit
from textual.widgets import Input, RichLog

from mxready.agent.config import AgentConfig, ConfigStore, ProviderConfig
from mxready.agent.providers.base import Completion, ToolCall
from mxready.tui.app import MXReadyApp
from mxready.tui.screens import ComparisonScreen


def test_plan_and_selected_baseline_have_explicit_lifetimes(tmp_path, report_factory, monkeypatch):
    before = report_factory(findings=[finding(relative_path="old.cu", evidence="private evidence")])
    after = report_factory(findings=[finding(relative_path="new.cu")])
    unrelated = report_factory(repository_name="elsewhere")
    for name, report in (("before", before), ("after", after), ("other", unrelated)):
        (tmp_path / f"{name}.json").write_text(report.model_dump_json(), encoding="utf-8")
    provider = ProviderConfig("mock", "openai", "https://offline.invalid", "fake", "fake")
    ConfigStore(tmp_path / "agent").save(AgentConfig().with_provider(provider))
    requests = []

    class Offline:
        def complete(self, messages, tools):
            available = {t.name for t in tools}
            requests.append(([m.content for m in messages], available))
            if messages[-1].role == "user":
                name = "compare_reports" if "compare_reports" in available else "migration_plan"
                return Completion("", (ToolCall("t", name),))
            return Completion("done")

    monkeypatch.setattr("mxready.agent.providers.build_provider", lambda *_: Offline())

    async def run():
        app = MXReadyApp(project_dir=tmp_path, agent_dir=tmp_path / "agent", language="en")
        app._resolve_secret = AsyncMock(return_value="fake")
        app._approve_action = AsyncMock(return_value=True)
        async with app.run_test(size=(70, 26)) as pilot:
            await app.workers.wait_for_complete()

            async def send(value):
                await submit(app, pilot, value)

            async def compare(value):
                await send(value)
                assert isinstance(app.screen, ComparisonScreen)
                await pilot.press("right")
                await _after_refresh(app)
                log = app.screen.query_one("#difference", RichLog)
                lines = "\n".join(line.text for line in log.lines)
                assert lines.index("Evidence:") < lines.index("Baseline:")
                await pilot.press("escape")
                await _after_refresh(app)
                assert app.focused is app.query_one("#command", Input)
                assert app.current_report.scan_id == after.scan_id

            await send("/plan")
            assert "/report" in str(app._transcript[-1])
            await send("/report after.json")
            await send("/findings --severity warning")
            await send("/plan")
            assert any("#1 new.cu" in str(item) for item in app._transcript)
            assert app.filters.severity == "warning" and not requests
            await send("/code")
            await send("/plan")
            assert any("#1 new.cu" in str(item) for item in app._transcript)
            assert not requests and not app._resolve_secret.called
            await send("original conversation")
            assert "compare_reports" not in requests[-1][1]
            assert "new.cu" in requests[-1][0][-1]
            await send("/scan")
            await compare("/compare before.json")
            assert any("removed 1" in str(item) for item in app._transcript)
            assert app._agent_session is None
            request_count = len(requests)
            app._approve_action.return_value = False
            await send("/code denied")
            assert len(requests) == request_count and app._agent_session is None
            assert str(before.scan_id) in app._approve_action.call_args.kwargs["detail"]
            app._approve_action.return_value = True
            await send("/code review changes")
            assert "compare_reports" in requests[-1][1]
            assert "denied" not in requests[-1][0]
            assert "original conversation" not in requests[-1][0]
            assert "old.cu" in requests[-1][0][-1]
            assert "private evidence" not in requests[-1][0][-1]
            assert str(before.scan_id) in app._approve_action.call_args.kwargs["detail"]
            await send("/scan")
            await send("/compare --reset")
            await send("/code repeat")
            assert "compare_reports" not in requests[-1][1]
            assert all("old.cu" not in value for value in requests[-1][0])
            await send("/scan")
            await compare("/compare before.json after.json")
            assert app._comparison is not None
            await send("/compare other.json")
            assert app._comparison is None
            await compare("/compare after.json before.json")
            assert app._comparison is None
            await compare("/compare before.json")
            await send("/report other.json")
            assert app._comparison is None and app._agent_session is None

    asyncio.run(run())
