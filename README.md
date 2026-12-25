# MXReady

[![CI](https://github.com/shuljyli/MXReady/actions/workflows/ci.yml/badge.svg)](https://github.com/shuljyli/MXReady/actions/workflows/ci.yml)
[![Version](https://img.shields.io/badge/version-1.1.0-blue)](CHANGELOG.md)
[![License](https://img.shields.io/badge/license-Apache--2.0-green)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.11%2B-blue)](pyproject.toml)

**中文** | [English](README.en.md)

你要把一段跑在 NVIDIA 显卡上的 PyTorch 代码搬到沐曦 GPU 上，但不知道会踩哪些坑。

MXReady 先把代码读一遍（只读，不运行），把可能出问题的地方列出来：哪里直接调了 NVIDIA 的编译器、哪里按“32 个线程一组”写死了（沐曦是 64）、哪里内联了 NVIDIA 专有的汇编、哪里依赖了跑不起来的库。每条都会说清楚是哪个文件、第几行、为什么有问题、建议怎么改。

扫描器不会改动代码，也不给“兼容性百分比”这种数字——命中几条规则推不出兼容概率。静态检查通过只代表没发现明显问题，真正的结论要在沐曦的机器上跑出来。

> MXReady 是社区原型，不是沐曦官方兼容性认证。静态检查通过不等于项目已经兼容 MXMACA；最终结论仍需要在相同提交和受控的沐曦 GPU 环境中验证。

## 单独使用 MCP 或 Skill

| 需要什么 | 下载内容 | 使用方式 |
| --- | --- | --- |
| 给现有编码助手增加扫描、证据查询和重扫对比 | [MCP 源码包](mcp/README.md) · `mxready-mcp.zip` | 准备 Git 和独立的 Python 3.11+ 虚拟环境，运行 `python -m pip install ./mxready-mcp.zip`，再配置 stdio |
| 让助手按迁移流程审查代码或报告 | [迁移 Skill](skills/README.md) · `mxready-skills.zip` | 解压后把完整的 `mxready-migration/` 放进宿主技能目录，无需 Python 或 MCP |

在 [GitHub Releases](https://github.com/shuljyli/MXReady/releases) 选择包含这两个附件的版本。
尚未发版的提交可从 [CI](https://github.com/shuljyli/MXReady/actions/workflows/ci.yml) 对应运行的 Artifacts 下载
`mxready-mcp-source` 或 `mxready-migration-skill`，先解开外层归档。
从源码根目录运行 `python scripts/build_components.py` 也可以生成两个 ZIP，输出到 `dist/`。
独立 MCP 包已包含所需的核心源码与规则，和完整应用分开安装。Skill 也可以直接复制
[单个技能目录](skills/mxready-migration)，独立使用时请区分人工审查和扫描结果。

## 它能做什么

- 接收 GitHub、Gitee 的公开 HTTPS 仓库，可以指定分支、标签或 40 位提交；
- 扫描 Python、C/C++、CUDA、CMake、Shell、TOML、YAML 等文本文件；
- 内置 **37 条规则**（`MXR-*`），每条结果都带文件、行号、命中的代码、建议和权威参考；
- 测试、示例和文档里出现的命中只算提示：仍然列进报告，但不会让整个项目被判成阻塞；
- 输出 JSON、Markdown、SVG 徽章和可打印的 HTML 报告（浏览器打印转 PDF），以及一个只依赖标准库的远程验证包；
- 静态结论和真机验证结论分开显示，不混在一起；
- 提供只读的本地目录 CLI，便于离线回归和生成示例报告；
- 可选 `mxready-mcp`：默认提供八个扫描与报告工具，可单独启用可信 Git 工作区扫描；
- React 单页界面与 FastAPI 服务可以打包成同一个部署单元。

网页界面提供“源码体检”“批量扫描”“扫描历史”“迁移进度”“规则库”“MCP 接入”和“命令行使用”页面；
报告支持优先文件定位、分页检索、对比分享、人工复核清单与 HTML 打印导出。MCP 与 Web 共用
数据目录时可共享公开仓库的报告。本地扫描需在启动时用 `--workspace` 指定可信 Git 根目录。
客户端可见命中的源码片段，最近四份本地报告仅保存在 MCP 进程内存中。

MVP 不包含私有仓库、自动修改源码、远程 GPU 服务器的 Docker 编排、云 GPU 调度、用户系统或百分比"兼容分数"。

## 在真实项目上发现了什么

[`NVIDIA/apex`](https://github.com/NVIDIA/apex) 在提交 `575968bc1f9127ccd61003a681472a83af4ff1a1` 上的体检结果：
**阻断 12 · 警告 65 · 提示 140**。完整报告见 [examples/reports/nvidia-apex.md](examples/reports/nvidia-apex.md)。

12 条阻断里最有代表性的四条：

| 位置 | 命中 | 为什么在沐曦上会坏 |
| --- | --- | --- |
| `csrc/welford.cu:36` | `#define WARP_SIZE 32` | 线程束宽度写死 32，沐曦是 64 |
| `nhwc_batch_norm_kernel.h:1245` | `int lane_id = threadIdx.x & 31;` | lane 0 和 lane 32 会被算成同一条 lane |
| `group_norm_nhwc.h:40` | `asm volatile("red.release.gpu.global.add.s32 …")` | 内联 PTX 绑定 NVIDIA 后端 |
| `setup.py:65` | `subprocess.check_output([cuda_dir + "/bin/nvcc", "-V"])` | 直接调 `nvcc` 探测版本，沐曦环境里没有这个命令 |

四条里有两条**能编译通过**，但 lane 计算和线程束宽度在 64 宽度的 wave 上会算出错误结果，测试也未必覆盖得到；
另两条在沐曦上直接编不过。这两类问题都会让一次迁移拖上几周。

另外两个固定提交的案例补上了阻断与修复闭环两侧的证据：

- [`bitsandbytes`](https://github.com/bitsandbytes-foundation/bitsandbytes)（`a616886`）：27 条发现、7 条阻断，
  报告见 [examples/reports/bitsandbytes.md](examples/reports/bitsandbytes.md)。
- [`causal-conv1d`](https://github.com/Dao-AILab/causal-conv1d)（`cd81f04`）：按报告修复后发现数下降、
  在 MetaX C500 上真机验证全部 `passed`，详见 [迁移案例记录](docs/migration-case-2026-11.md)。

## 架构

```text
React/Vite UI
      │ /api
      ▼
FastAPI ── SQLite 持久任务队列与报告
   │
   ├─ 原子领取 / 租约心跳 ── 受限 Git 获取 ── 只读文件索引 ── YAML 规则引擎
   ├─ JSON / Markdown / SVG 报告
   └─ 验证 ZIP ◀── 在用户控制的沐曦主机运行 ── result.json
```

Web 服务从不导入、安装、构建或执行被扫描仓库中的代码。远程 runner 只在用户控制的机器运行，并要求在执行项目命令前人工确认。

扫描核心与 runner 位于 `src/`，MCP 适配器位于 `mcp/src/`，迁移 Skill 位于 `skills/`。
默认规则和验证 schema 随安装包发布。目录约定、任务队列和升级说明见
[架构说明](docs/architecture.md)。修改模型后使用 `make contracts` 同步生成接口契约。

## 功能矩阵

| 能力 | 状态 | 验证方式 |
| --- | --- | --- |
| 公开仓库静态扫描（GitHub / Gitee，可指定分支、标签或 40 位提交） | 可用 | 端到端测试 + 示例报告 |
| 37 条 `MXR-*` 检查规则 | 可用 | 每条规则含正例与相似反例夹具 |
| 报告输出：JSON / Markdown / HTML / SVG 徽章 | 可用 | 契约测试 + `generate_contracts.py --check` |
| 迁移进度仪表盘（跨仓库聚合、阻塞项趋势） | 可用 | 后端聚合测试 + Vitest |
| 远程验证包与标准库 runner | 可用 | 安装包回归 + 安全边界测试 |
| 三平台安装 ZIP 与含网页的 wheel/sdist | 可用 | 发布工作流在 Windows / Linux / macOS 实际安装并启动 |
| React 单页界面 | 可用 | Vitest + TypeScript 严格模式 |
| 批量评估（`mxready-scan-batch`） | 可用 | CLI 回归 |
| MCP 服务（独立源码包或完整项目的 `.[mcp]`） | 默认 8 个工具，指定 `--workspace` 后增加 `scan_workspace` | 独立安装、stdio 调用与重扫对比 |
| [迁移 Skill](skills/mxready-migration/SKILL.md) | 可独立审查源码或导出的 JSON，可选接入 MCP | 独立打包、元数据和参考文件检查 |
| BYOK AI 代码工作区（`mxready --code` / `mxready-agent`，需 `.[agent]`） | 可用 | agent 单元测试 + TUI 工作区切换回归 |
| 真机沐曦 GPU 验证 | 已完成两次脱敏验证（MetaX C500：`pytorch/extension-cpp` @ `1c325b2`、`causal-conv1d` @ `cd81f04`） | runner `inspect` 五项环境检查与单卡 smoke 全部 `passed`；causal-conv1d 的构建使用了未提交上游的临时补丁，其他项目仍需各自验证 |

[CI](https://github.com/shuljyli/MXReady/actions/workflows/ci.yml) 在 Windows、Linux 和 macOS
上测试 Python 3.11–3.13，另有 Python 3.10 的 runner 作业。MCP 在三个系统上测试，Linux 额外验证独立安装。

## 已知限制

- **不提供兼容性结论**。所有输出止步于静态风险提示与人工复核建议；"已在沐曦环境验证"必须绑定到具体提交、
  在受控沐曦 GPU 上跑出 `verified` 结果，且不超过 30 天。
- **规则精度尚未用大规模真实项目统计**。正反例来自受控夹具并在公开仓库上复核（0 误报），
  系统性误报率与漏报率仍需更多真实项目统计，见[规则说明](docs/rules.md)。
- **真机验证结果有 30 天有效期**，过期后报告状态转为 `stale`，需要重新上传。
- **MVP 边界**：不支持私有仓库、不自动修改源码、不做云 GPU 调度、无用户系统、不给百分比兼容分数。

> 公开项目示例报告见 [examples/reports](examples/reports)：`pytorch-extension-cpp` 全部通过（4 条提示），
> `nvidia-apex`（12 条阻断）与 `bitsandbytes`（7 条阻断）为阻塞状态，`causal-conv1d` 保留修复前/后两份。
> 放在一起是为了说明报告会真的判绿，也会真的判红。远程验证流程见
> [examples/verification/README.md](examples/verification/README.md)。

## 安装与启动

当前源码版本为 **1.1.0**。发行包与 PyPI 的实际可用版本以各发布页面为准；
下载或安装时请核对版本与摘要。

普通使用者直接安装包含网页的发布包即可，无需 Node.js，也无需安装 PyTorch 或 GPU 驱动；
三平台均需预装 **Python 3.11+（含 pip/venv）和 Git**，首次安装默认联网下载 Python 依赖。

| 平台 | 安装包 | 完整解压后，在包目录中执行 |
| --- | --- | --- |
| Windows 10/11 | `mxready-1.1.0-windows.zip` | PowerShell：`.\install.ps1`，然后 `.\start.ps1` |
| Linux | `mxready-1.1.0-linux.zip` | `bash install.sh`，然后 `bash start.sh` |
| macOS（Apple Silicon / Intel） | `mxready-1.1.0-macos.zip` | `bash install.sh`，然后 `bash start.sh` |
| 自行管理 Python 环境 | PyPI 上的 `mxready` | `python -m pip install mxready`，然后 `mxready-serve` |
| 已有 Python 环境 | `mxready-1.1.0-py3-none-any.whl` | 在专用 venv 中 `python -m pip install <wheel路径>`，然后 `mxready-serve` |

启动后打开 <http://127.0.0.1:8000>，终端中按 `Ctrl+C` 停止服务。三种平台 ZIP 是 Python 应用安装包，
不附带 Python/Git，也不是原生 EXE、DMG 或系统包管理器安装程序。已发布的附件见
[GitHub Releases](https://github.com/shuljyli/MXReady/releases)；离线准备、摘要校验、升级、
卸载与 Windows 问题排查见 [安装与发布方案](docs/installation.md)。

维护者构建安装包：安装开发依赖后执行 `make release`（Windows：`.\scripts\make.ps1 release`），
产物在 Git 忽略的 `dist/`。服务器部署（裸机 / systemd / Docker / nginx）与 `MXREADY_*` 配置项
见 [部署文档](docs/deployment.md) 与 [.env.example](.env.example)。

### 源码开发

环境要求：Python 3.11+、Git、Node.js 22+（仅开发/构建前端时需要）。

```bash
make install                # 创建 .venv、安装开发依赖、npm ci（Windows：.\scripts\make.ps1 install）
bash ./scripts/dev.sh       # 前后端一键启动（Windows：.\scripts\dev.ps1）
```

`dev.sh` / `dev.ps1` 同时启动前端 <http://localhost:5173>（`/api` 代理到后端）与后端
<http://127.0.0.1:8000>（`--reload` 热重载）。开发模式请打开 5173；后端在已有
`frontend/dist` 时提供完整界面，API 文档位于 `/docs`，中文接口手册见 [docs/api.md](docs/api.md)。

统一命令入口（`install` / `dev` / `frontend` / `test` / `lint` / `typecheck` / `build` / `release` / `clean`）：

| 目标 | Windows (PowerShell) | Linux / macOS | 作用 |
| --- | --- | --- | --- |
| 安装依赖 | `.\scripts\make.ps1 install` | `make install` | venv + 后端依赖 + `npm ci` |
| 启动后端 | `.\scripts\make.ps1 dev` | `make dev` | uvicorn `--reload`，端口 8000 |
| 启动前端 | `.\scripts\make.ps1 frontend` | `make frontend` | Vite dev，端口 5173 |
| 运行测试 | `.\scripts\make.ps1 test` | `make test` | 后端 pytest（含覆盖率门槛） |
| 代码检查 | `.\scripts\make.ps1 lint` | `make lint` | Ruff 检查源码、测试、脚本和安装器，含 MCP |
| 类型检查 | `.\scripts\make.ps1 typecheck` | `make typecheck` | mypy 检查源码、脚本和安装器，含 MCP |
| 构建前端 | `.\scripts\make.ps1 build` | `make build` | `npm run build` 产出 `frontend/dist` |
| 生成安装包 | `.\scripts\make.ps1 release` | `make release` | 网页、wheel/sdist、三平台安装包及 MCP 和 Skill 源码包，输出到 `dist/` |
| 清理 | `.\scripts\make.ps1 clean` | `make clean` | 删除 `.pytest-temp` |

## 命令行工具

全屏终端目前属于未发布功能，请在包含本功能的源码目录、已激活的 Python 3.11+ 虚拟环境中安装：

```bash
python -m pip install -e ".[tui]"
python -m mxready
```

也可运行 `mxready` 进入全屏终端工作区：底部持续输入 `/scan .`、`/public URL`、`/report` 等命令，
中间查看扫描输出与整改建议，侧栏显示项目、任务和最近报告。
支持 `/` 命令提示、Tab 补全、↑↓ 历史、Ctrl+P 命令面板；Ctrl+C 取消任务，Ctrl+Q 退出。
界面支持中文 / English：`/lang` 切换，或启动时加 `--lang en`，选择会保存并在重启后恢复。
也可用 `mxready /path/to/project` 指定项目；报告默认写入用户数据目录下的 `reports`，
`--output-dir ./reports` 可覆盖。开发环境安装 `.[dev]` 已包含终端依赖。

终端支持 `/findings --severity blocker --query warp` 筛选、`/reports` 选择报告与批次结果，
以及 `/compare baseline.json` 对比当前报告。重启可恢复历史、输出偏好与摘要索引；
`--no-state` 关闭本次持久化。TUI / Web 详情展示报告记录的源码来源，缺失或矛盾值会明确提示。
状态目录、隐私与对比边界见 [CLI 文档](docs/cli.md)。

终端按 **macOS、Windows、Linux** 三平台实现，需要 Git 和支持 ANSI / Unicode 的交互终端；
终端功能本身无需 Node.js、PyTorch 或 GPU 驱动。当前平台验证证据如下：

| 平台 | 全屏终端验证情况 |
| --- | --- |
| macOS Apple Silicon | 终端已实际启动；本机交互测试覆盖扫描、取消、报告与键盘操作，中文预览已目视检查 |
| Windows | 已处理路径和进程树清理，对应类型检查通过；目标终端交互显示仍待实机验收 |
| Linux | 已处理 Unix 进程组和用户数据目录，对应类型检查通过；目标终端交互显示仍待实际验收 |

CI 配置覆盖三系统的 Python 3.11 / 3.12 / 3.13 自动化测试，实际结果见对应提交的 Checks；
自动化结果与目标终端的字体、按键、缩放验收分别记录。JSON 报告可以跨系统打开，
各机器的任务、命令历史与报告文件不会自动同步；终端输出也不会自动写入 Web 扫描历史。

`mxready-scan`（本地目录）、`mxready-scan-public`（公开仓库证据）、`mxready-build-bundle`（验证包）、
`mxready-scan-batch`（批量评估）与 `mxready-mcp`（供编码 Agent）的详细用法与退出码约定见
[命令行使用](docs/cli.md)。扫描命令只读分析，不执行被扫描代码。

### AI 代码工作区（自带 API Key）

在扫描工作区打开 `/report examples/reports/causal-conv1d.json`，输入 `/detail 6` 查看
18 次命中涉及的 9 个不同起始行，用 `/detail 6 2` 翻页。查看证据和引用无需 API Key。
可选的 `/code 解释发现 #6` 会在首次发送前展示接收端和数据范围。更换报告内容会隔离对话，
无法核对本地源码时模型仅能查询报告。

输入 `/plan` 可以离线查看有优先级的迁移任务、对应发现和验收步骤。
要检查修改效果，可用[补丁前后的示例报告](examples/reports/rescan/README.md)试一遍。
先打开修改后的报告，再选修改前的报告作基线。按 Esc 关闭对比窗口后，可选用
`/code 解释这次重扫的差异，列出下一步复核项`，或用 `/compare --reset` 解除基线。

```text
/report examples/reports/rescan/causal-conv1d-after.json
/compare examples/reports/rescan/causal-conv1d-before.json
```

终端提供可选的 BYOK（Bring Your Own Key）代码工作区。程序不内置任何厂商
Key、默认端点或遥测。安装 `.[agent]` 后，用 `mxready --code` 直接启动，或使用独立命令：

```bash
python -m pip install -e ".[agent]"
mxready-agent /path/to/project          # 独立入口，启动即进入代码工作区
mxready --code /path/to/project         # 从终端入口直接进入代码工作区
```

`/code` 与扫描工作区是两套独立上下文，用 `/scan` 和 `/code` 互相切换，切换不丢失已有对话或扫描输出。
工作区默认**只读**。未打开报告或工作区核对通过时，模型可读取文件、列出目录和搜索文本。
`/elevate` 后才允许写文件、应用补丁或执行命令，而且每次操作仍需在弹出的确认框中逐条批准，
`/restrict` 立即收回权限。OpenAI 兼容接口与 Anthropic Messages 接口都由用户填写 base URL、模型名
和 API Key；Key 只进入系统凭据库或本地加密 vault，不出现在命令行参数、历史、日志或审计记录中。
模型 API 调用是本工作区唯一的网络请求；Web 扫描服务与 runner 不会导入该模块，
“不执行被扫描仓库代码”的保证不变。命令一览、密钥目录与安全边界见
[命令行使用](docs/cli.md#ai-代码工作区code-与-mxready-agent) 和[安全模型](docs/security.md)。

本地扫描每次使用独立 ID；同名输出会整组追加扫描 ID，保留旧报告与可信基线。
本地报告会标明干净提交、未提交工作区或显式声明目录，并记录纳入分析的文件集合摘要；
指定提交与实际 HEAD 不符时拒绝输出，旧报告缺少来源字段时仍可读取。

## 状态含义

| 状态 | 含义 |
| --- | --- |
| `passed` | 未命中阻塞项或警告，仍需真机验证 |
| `warnings` | 有需要人工复核的迁移风险 |
| `blocked` | 有应在申请远程算力前处理的阻塞项 |
| `not-run` | 尚未上传沐曦环境验证结果 |
| `verified` | 相同提交的 `mx-smi` 与 PyTorch 设备检查通过，全部环境检查成功且结果不超过 30 天；不等同于完整项目认证 |
| `failed` | 验证命令失败 |
| `stale` | 验证结果超过 30 天，需要重新运行 |

报告故意不提供百分比兼容分数，因为规则命中数不能代表项目兼容概率。

## 测试

```bash
python -m ruff check src scripts tests packaging mcp/src mcp/tests
python -m ruff format --check src scripts tests packaging mcp/src mcp/tests
python -m mypy
python scripts/generate_contracts.py --check
python -m pytest --cov=mxready --cov=mxready_runner --cov-fail-under=80

cd frontend
npm test
npm run build
```

默认开发安装不含 MCP SDK。要运行 MCP 测试，在仓库根目录执行 `python -m pip install -e ".[dev,mcp]"`，
再按[贡献指南](CONTRIBUTING.md)验证两个独立包。

压力测试脚本（locust，本地 mock Git、不依赖公网）见 [tests/load/](tests/load/)。

## 文档导航

| 文档 | 内容 |
| --- | --- |
| [docs/architecture.md](docs/architecture.md) | 目录层级、依赖方向、任务生命周期与包资源约定 |
| [docs/deployment.md](docs/deployment.md) | 生产部署：裸机 / systemd / Docker / nginx / 备份 / 日志 / 配置项 |
| [docs/api.md](docs/api.md) | 中文 API 手册（含 curl 示例） |
| [docs/cli.md](docs/cli.md) | 命令行工具与 MCP 详细用法 |
| [开发计划](docs/development-plan-2026-11.md) | 当前实现、历史基线与待验证项 |
| [docs/installation.md](docs/installation.md) | 三平台安装包、离线准备、升级、发布构建与 Windows 排查 |
| [docs/report-workflow.md](docs/report-workflow.md) | 完整命中、扫描范围、报告对比、SARIF 与 CI 接入 |
| [docs/security.md](docs/security.md) | 安全模型 |
| [docs/rules.md](docs/rules.md) | 规则开发指南 |
| [docs/runner.md](docs/runner.md) | 远程验证 runner 指南 |
| [docs/migration-case-2026-11.md](docs/migration-case-2026-11.md) | 真实仓库案例：阻断诊断、修复与真机复验 |
| [examples/verification/README.md](examples/verification/README.md) | 真机验证交接 SOP |
| [CHANGELOG.md](CHANGELOG.md) | 版本变更记录 |
| [CONTRIBUTING.md](CONTRIBUTING.md) | 贡献流程与质量门 |
| [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) | 社区行为准则 |

## 安全边界

- 远程扫描仅允许 `github.com` 与 `gitee.com` 的公开 HTTPS 仓库。获取时禁用凭据、LFS 和子模块，并限制时间、体积和条目数。
- Web 扫描从不执行仓库代码；验证结果上限 1 MiB 并绑定扫描提交；
- runner 不使用 `sudo`、不安装软件，命令以 `shell=False` 执行，项目命令执行前要求人工确认；
- 公共部署前应开启限流与请求体大小限制。

部署前请完整阅读 [安全模型](docs/security.md) 与 [runner 指南](docs/runner.md)。

## 参与贡献

新规则必须同时提供正例、相似反例和一手技术资料。请阅读：

- [贡献指南](CONTRIBUTING.md)
- [规则开发指南](docs/rules.md)
- [远程验证指南](docs/runner.md)
- [安全模型](docs/security.md)

## MVP 路线图

1. 用三个公开 CUDA 扩展项目生成可复现报告并校正规则精度；
2. 在更多公开项目上完成相同提交的脱敏真机验证（已完成 `pytorch/extension-cpp` @ `1c325b2` 与 `causal-conv1d` @ `cd81f04`）；
3. 选择一个上游项目提交小范围、可评审的迁移 PR；
4. 根据真实适配反馈扩充规则与最小验证模板。

## 主要贡献人

- **shuli-黍黎** —— 项目发起人、主要开发者与维护者，构建核心扫描引擎和迁移规则，整理真实仓库迁移案例与沐曦真机验证结果。
- **Endrasn** —— 项目维护者，开发 TUI，改进扫描、报告和验证流程，完善跨平台 CI 与发布工具。
- **Zhimeng** —— 重构 Web 前端，完善扫描历史、报告与验证详情，扩展 TUI，并参与 CI 和发布维护。

## 许可证

本项目采用 [Apache License 2.0](LICENSE) 许可证。欢迎在遵守许可证条款的前提下使用、修改和分发。

## 联系方式

问题、建议与合作欢迎提交 GitHub Issue，或邮件联系：

- shuli_ljy@outlook.com
- 2199553510@qq.com
