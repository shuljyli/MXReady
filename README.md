# MXReady

[![CI](https://github.com/shuljyli/MXReady/actions/workflows/ci.yml/badge.svg)](https://github.com/shuljyli/MXReady/actions/workflows/ci.yml)
[![Version](https://img.shields.io/badge/version-1.0.4-blue)](CHANGELOG.md)
[![License](https://img.shields.io/badge/license-Apache--2.0-green)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.11%2B-blue)](pyproject.toml)

**中文** | [English](README.en.md)

MXReady 用于评估 PyTorch CUDA 扩展迁移到沐曦 MXMACA 时的风险。
例如，代码把线程束宽度写死为 32 时，报告会标出文件和行号，并给出修改建议。

扫描只读源码，不运行项目代码。实际兼容性仍需[真机验证](docs/runner.md)。

1.0.4 使用规则集 v6。严格 CI 对比需重新生成基线。没有可分析文件时，
扫描命令保留诊断报告并退出 1。公开和批量重扫保留既有报告，详见[命令行手册](docs/cli.md)。

## 快速开始

准备 Python 3.11+ 和 Git，在虚拟环境中运行以下命令。

```bash
python -m pip install mxready
mxready-serve
```

打开 <http://127.0.0.1:8000>，粘贴 GitHub 或 Gitee 公开仓库地址，开始扫描。
也可以先看一份[示例报告](examples/reports/pytorch-extension-cpp.md)。

<details>
<summary>其他安装方式</summary>

在 [Releases](https://github.com/shuljyli/MXReady/releases) 选择对应平台的附件，按[安装指南](docs/installation.md)操作。

- Windows · `mxready-1.0.4-windows.zip`
- Linux · `mxready-1.0.4-linux.zip`
- macOS · `mxready-1.0.4-macos.zip`
- Python wheel · `mxready-1.0.4-py3-none-any.whl`

</details>

## 接入编码助手

两者均可[单独下载](docs/installation.md#单独使用-mcp-或-skill)。

- [MCP 服务](mcp/README.md) 可扫描仓库、查询迁移建议、对比修改前后的报告。
- [迁移 Skill](skills/README.md) 可单独审查源码或报告，无需安装 MCP。

[完整文档](docs/index.md) · [命令行](docs/cli.md) · [参与贡献](CONTRIBUTING.md) · [Apache 2.0](LICENSE)

开发版使用规则集 v9，严格 CI 对比需重建基线。[算子迁移建议](docs/rules.md) 会列出候选算子、适用条件和验证步骤。使用 `--require-clean-source` 可要求扫描及基线来自干净的 Git 提交。

## 主要贡献人

**shuli-黍黎**（扫描引擎与规则） · **Endrasn**（终端与发布） · **Zhimeng**（Web 界面）

[反馈问题](https://github.com/shuljyli/MXReady/issues) · <shuli_ljy@outlook.com>
