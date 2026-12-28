"""Assemble independent source downloads using only the Python standard library."""

import argparse
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Only package code and explicit resources. Never copy entire working directories.
CORE = (
    "__init__.py",
    "config.py",
    "errors.py",
    "models.py",
    "reference_urls.py",
    "i18n.py",
    "sanitize.py",
    "mcp/*.py",
    "persistence/*.py",
    "repository/*.py",
    "services/*.py",
    "scanning/*.py",
    "reporting/__init__.py",
    "reporting/badge.py",
    "reporting/markdown.py",
    "reporting/comparison.py",
    "reporting/finding_detail.py",
    "reporting/migration.py",
    "reporting/rescan.py",
    "reporting/source.py",
    "verification/*.py",
    "resources/__init__.py",
    "resources/rules/v1/*.yml",
    "resources/schemas/verification-result-v1.json",
)


def _select(root: Path, patterns: tuple[str, ...]) -> dict[str, Path]:
    result = {}
    for pattern in patterns:
        matched = sorted(root.glob(pattern))
        if not matched:
            raise FileNotFoundError(pattern)
        for path in matched:
            if not path.is_file() or path.resolve() != path:
                raise ValueError(f"Unexpected source file: {path}")
            result[path.relative_to(root).as_posix()] = path
    return result


def _archive(output: Path, name: str, folder: str, files: dict[str, Path]) -> None:
    with zipfile.ZipFile(output / name, "w") as zip_file:
        for relative, path in sorted(files.items()):
            info = zipfile.ZipInfo(f"{folder}/{relative}")
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            zip_file.writestr(info, path.read_bytes())


def build_components(output: Path) -> None:
    output.mkdir(parents=True, exist_ok=True)
    license_files = _select(ROOT, ("LICENSE",))
    mcp = _select(
        ROOT / "mcp", ("README.md", "pyproject.toml", "src/mxready_mcp/*.py", "tests/*.py")
    )
    mcp.update(
        _select(
            ROOT,
            (
                "src/mxready_runner/__init__.py",
                "src/mxready_runner/contracts.py",
                "src/mxready_runner/schema.py",
                "src/mxready_runner/evidence.py",
            ),
        )
    )
    for name, path in _select(ROOT / "src/mxready", CORE).items():
        mcp[f"src/mxready/{name}"] = path
    skill = _select(
        ROOT / "skills/mxready-migration", ("SKILL.md", "agents/openai.yaml", "references/*.md")
    )
    _archive(output, "mxready-mcp.zip", "mxready-mcp", license_files | mcp)
    _archive(output, "mxready-skills.zip", "mxready-migration", license_files | skill)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "dist")
    build_components(parser.parse_args().output)
