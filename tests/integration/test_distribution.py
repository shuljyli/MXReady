import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path
from runpy import run_path

from mxready.scanning.rule_loader import load_rule_catalog


def test_release_archives_contain_ui_and_platform_installers(tmp_path):
    root = Path(__file__).resolve().parents[2]
    build = run_path(str(root / "scripts" / "build_release.py"))
    source = tmp_path / "checkout"
    shutil.copytree(root / "src", source / "src", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(root / "mcp" / "src", source / "mcp" / "src")
    for filename in ("pyproject.toml", "README.md", "LICENSE"):
        shutil.copy2(root / filename, source / filename)
    for folder in ("packaging", "docs"):
        shutil.copytree(root / folder, source / folder)
    frontend = source / "frontend" / "dist"
    (frontend / "assets").mkdir(parents=True)
    (frontend / "index.html").write_text('<script src="/assets/test.js"></script>')
    (frontend / "assets" / "test.js").write_text('console.log("release-ui");')
    staging = tmp_path / "staged"
    build["stage_source"](source, staging)
    output = tmp_path / "release"
    result = subprocess.run(
        [sys.executable, "-m", "build", "--no-isolation", "--outdir", str(output), str(staging)],
        capture_output=True,
        # 子进程在 Windows 中文代码页下输出 GBK 字节；固定 utf-8 + replace 解码，
        # 否则 reader 线程抛 UnicodeDecodeError，失败时的断言信息会被截断。
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    wheel_path = next(output.glob("*.whl"))
    archives = build["build_archives"](source, wheel_path, output, "0.1.0")
    assert len(archives) == 3
    for archive in archives:
        prefix = archive.stem + "/"
        with zipfile.ZipFile(archive) as bundle:
            names = {name.removeprefix(prefix) for name in bundle.namelist()}
            assert {
                "install.py",
                "INSTALL.md",
                "LICENSE",
                "WHEEL.sha256",
                "runtime-constraints.txt",
            } <= names
            extension = "ps1" if "windows" in archive.stem else "sh"
            assert {f"install.{extension}", f"start.{extension}"} <= names
            assert not any(".venv" in name or "mxready.db" in name for name in names)
    installed = tmp_path / "installed-release"
    with zipfile.ZipFile(wheel_path) as wheel:
        wheel.extractall(installed)
    smoke = """
import sys
sys.path.insert(0, sys.argv[1])
from mxready.config import Settings
from mxready.app import create_app
from fastapi.testclient import TestClient
settings = Settings.from_env()
assert settings.frontend_dist.is_absolute()
with TestClient(create_app(settings, start_worker=False)) as client:
    assert '/assets/test.js' in client.get('/').text
    assert client.get('/assets/test.js').text == 'console.log("release-ui");'
    assert client.get('/api/missing').status_code == 404
"""
    result = subprocess.run(
        [sys.executable, "-I", "-c", smoke, str(installed)],
        cwd=tmp_path,
        env={k: v for k, v in os.environ.items() if not k.startswith("MXREADY_")},
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_wheel_runs_outside_checkout_with_rules_schema_and_runner(tmp_path, report_factory):
    root = Path(__file__).resolve().parents[2]
    source = tmp_path / "source"
    source.mkdir()
    for filename in ("pyproject.toml", "README.md", "LICENSE"):
        shutil.copy2(root / filename, source / filename)
    shutil.copytree(root / "src", source / "src", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(root / "mcp" / "src", source / "mcp" / "src")
    result = subprocess.run(
        [sys.executable, "-m", "build", "--no-isolation", "--outdir", str(tmp_path / "dist")],
        cwd=source,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    installed = tmp_path / "installed"
    with zipfile.ZipFile(next((tmp_path / "dist").glob("*.whl"))) as wheel:
        assert "mxready_mcp/server.py" in wheel.namelist()
        wheel.extractall(installed)
    report_path = tmp_path / "report.json"
    report_path.write_text(report_factory().model_dump_json(), encoding="utf-8")
    # 期望的规则清单取自源码树，作为唯一基准；冒烟脚本只负责验证 wheel 装出来的
    # 规则集与之逐条一致，避免"打包漏了 YAML"这类只在安装后才暴露的缺陷。
    expected_ids = ",".join(
        rule.id
        for rule in load_rule_catalog(
            Path(root / "src" / "mxready" / "resources" / "rules" / "v1")
        ).rules
    )
    smoke = """
import io, sys, zipfile
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from mxready.app import create_app
from mxready.config import Settings
from mxready.models import ScanReport
from mxready.scanning.rule_loader import load_rule_catalog
from mxready.verification.bundle import build_verification_bundle
from mxready.cli.scan_repository import main
from mxready.cli.terminal import main as terminal_main
from importlib.metadata import distribution
from importlib.util import find_spec
from unittest.mock import patch
from fastapi.testclient import TestClient
entry = next(item for item in distribution('mxready').entry_points if item.name == 'mxready')
assert entry.value == 'mxready.cli.terminal:main'
with patch('sys.stdin.isatty', return_value=True), patch('sys.stdout.isatty', return_value=True):
    if find_spec('textual') is not None:
        with patch('mxready.tui.app.MXReadyApp.run') as run:
            assert terminal_main([]) == 0
            run.assert_called_once()
    else:
        assert terminal_main([]) == 1
installed_ids = ','.join(rule.id for rule in load_rule_catalog(Settings().rules_dir).rules)
assert installed_ids == sys.argv[3], installed_ids
with TestClient(create_app()) as client:
    assert client.get('/api/health').status_code == 200
report = ScanReport.model_validate_json(Path(sys.argv[2]).read_text(encoding='utf-8'))
if find_spec('textual') is not None:
    import asyncio
    from mxready.tui.app import MXReadyApp
    from mxready.tui.commands import Command
    from mxready.tui import report_catalog
    assert Path(report_catalog.__file__).is_relative_to(Path(sys.argv[1]))
    async def terminal_recovery():
        project = Path.cwd()
        state = project / 'isolated-tui' / 'state.db'
        first = MXReadyApp(project_dir=project, state_path=state)
        async with first.run_test():
            await first.workers.wait_for_complete()
            await first._open_report(Path(sys.argv[2]))
            await first._apply_filters(Command('findings', query='installed'))
        second = MXReadyApp(project_dir=project, state_path=state)
        async with second.run_test():
            await second.workers.wait_for_complete()
            assert second.current_report is None
            assert second.store.latest(project).metadata.scan_id == str(report.scan_id)
            await second._open_report(Path(sys.argv[2]))
            assert second.filters.text_query == 'installed'
        assert state.is_file()
    asyncio.run(terminal_recovery())
with zipfile.ZipFile(io.BytesIO(build_verification_bundle(report))) as bundle:
    assert 'schemas/verification-result-v1.json' in bundle.namelist()
    bundle.extractall('bundle')
Path('fixture').mkdir()
Path('fixture/setup.py').write_text('from torch.utils.cpp_extension import CUDAExtension')
assert main(['fixture','--repo-url','https://github.com/example/project',
             '--commit','a'*40,'--output','reports']) in (0,2)
"""
    clean_env = {
        k: v for k, v in os.environ.items() if k != "PYTHONPATH" and not k.startswith("MXREADY_")
    }
    result = subprocess.run(
        [sys.executable, "-I", "-c", smoke, str(installed), str(report_path), expected_ids],
        cwd=tmp_path,
        env=clean_env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    runner = subprocess.run(
        [sys.executable, "-S", "-m", "mxready_runner", "--help"],
        cwd=tmp_path / "bundle",
        env=clean_env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=10,
        check=False,
    )
    assert runner.returncode == 0, runner.stderr
