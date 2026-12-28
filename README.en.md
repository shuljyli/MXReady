# MXReady

[![CI](https://github.com/shuljyli/MXReady/actions/workflows/ci.yml/badge.svg)](https://github.com/shuljyli/MXReady/actions/workflows/ci.yml)
[![Version](https://img.shields.io/badge/version-1.0.4-blue)](CHANGELOG.md)
[![License](https://img.shields.io/badge/license-Apache--2.0-green)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.11%2B-blue)](pyproject.toml)

[中文](README.md) | **English**

MXReady scans PyTorch CUDA extensions for code that may need changes when moving to MetaX MXMACA.
For example, if a kernel assumes a warp always has 32 threads, the report flags the file and line and suggests a fix.

The scanner reads source files without running project code. Confirm compatibility on [MetaX hardware](docs/runner.md).

Version 1.0.4 uses ruleset v6. Regenerate baselines for strict CI comparisons. A scan with no
analyzable files keeps its diagnostic report and exits with code 1. Public and batch rescans
preserve previous reports. See the [CLI guide](docs/cli.md).

## Quick start

With Python 3.11+ and Git installed, run these commands in a virtual environment.

```bash
python -m pip install mxready
mxready-serve
```

Open <http://127.0.0.1:8000> and paste a public GitHub or Gitee repository URL to start a scan.
You can also browse a [sample report](examples/reports/pytorch-extension-cpp.md).

<details>
<summary>Other installation options</summary>

Choose an asset from [Releases](https://github.com/shuljyli/MXReady/releases) and follow the [installation guide](docs/installation.md).

- Windows · `mxready-1.0.4-windows.zip`
- Linux · `mxready-1.0.4-linux.zip`
- macOS · `mxready-1.0.4-macos.zip`
- Python wheel · `mxready-1.0.4-py3-none-any.whl`

</details>

## Use with a coding assistant

You can [download either component separately](docs/installation.md#单独使用-mcp-或-skill).

- The [MCP server](mcp/README.md) scans repositories, suggests migration steps and compares reports after edits.
- The [migration skill](skills/README.md) guides source and report reviews without requiring MCP.

[Documentation](docs/index.md) · [CLI](docs/cli.md) · [Contributing](CONTRIBUTING.md) · [Apache 2.0](LICENSE)

The development branch uses ruleset v9. Regenerate strict CI baselines. [Operator recommendations](docs/rules.md) list candidates, conditions and verification steps. Use `--require-clean-source` to require clean Git commits for the scan and baseline.

## Main contributors

**shuli-黍黎** (scanner and rules) · **Endrasn** (terminal and releases) · **Zhimeng** (web interface)

[Report an issue](https://github.com/shuljyli/MXReady/issues) · <shuli_ljy@outlook.com>
