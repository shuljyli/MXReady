"""Acceptance for the two separately downloadable source archives."""

import os
import subprocess
import sys
import zipfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def test_components_are_installable_outside_checkout(tmp_path):
    output = tmp_path / "out"
    subprocess.run(
        [sys.executable, str(ROOT / "scripts/build_components.py"), "--output", str(output)],
        cwd=tmp_path,
        check=True,
    )
    with zipfile.ZipFile(output / "mxready-skills.zip") as archive:
        archive.extractall(tmp_path)
        assert all(p.startswith("mxready-migration/") for p in archive.namelist())
        assert not any(p.endswith(".py") for p in archive.namelist())
    skill = tmp_path / "mxready-migration"
    metadata = yaml.safe_load((skill / "SKILL.md").read_text(encoding="utf-8").split("---")[1])
    assert metadata["name"] == skill.name
    assert (skill / "LICENSE").is_file()
    for ref in (skill / "references").glob("*.md"):
        assert ref.relative_to(skill).as_posix() in (skill / "SKILL.md").read_text(encoding="utf-8")
    with zipfile.ZipFile(output / "mxready-mcp.zip") as archive:
        archive.extractall(tmp_path)
        assert not any(
            set(Path(p).parts) & {"agent", "tui", "api", "frontend", "data", ".venv", "__pycache__"}
            for p in archive.namelist()
        )
    package = tmp_path / "mxready-mcp"
    assert (package / "LICENSE").is_file()
    subprocess.run(
        [sys.executable, "-m", "build", "--no-isolation", "--outdir", str(output), str(package)],
        cwd=tmp_path,
        check=True,
        timeout=90,
    )
    installed = tmp_path / "installed"
    with zipfile.ZipFile(next(output.glob("*.whl"))) as wheel:
        wheel.extractall(installed)
        requires = wheel.read(
            next(p for p in wheel.namelist() if p.endswith(".dist-info/METADATA"))
        )
        assert b"Requires-Dist: mcp" in requires and b"fastapi" not in requires
    smoke = """
import sys
from pathlib import Path
installed = Path(sys.argv[1])
sys.path.insert(0, str(installed))
from mxready.config import Settings
from mxready.scanning.rule_loader import load_rule_catalog
from mxready.services.scans import ScanService
from mxready_mcp.workspace import Workspace
assert load_rule_catalog(Settings.from_env().rules_dir).rules
for name, module in sys.modules.items():
    if name.split(".")[0] in {"mxready", "mxready_mcp", "mxready_runner"}:
        assert Path(module.__file__).is_relative_to(installed), name
forbidden = ('mxready.agent','mxready.tui','mxready.api','fastapi')
assert not any(m.startswith(forbidden) for m in sys.modules)
"""
    subprocess.run(
        [sys.executable, "-I", "-c", smoke, str(installed)],
        cwd=tmp_path,
        env={k: v for k, v in os.environ.items() if not k.startswith("MXREADY_")},
        check=True,
        timeout=30,
    )
