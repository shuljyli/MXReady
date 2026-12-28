# 参与 MXReady

感谢你帮助改善国产 GPU 迁移工具链。MXReady 优先接受范围小、证据明确、可离线验证的贡献。

## 本地开发

准备 Python 3.11+、Git 和 Node.js 22+，在仓库根目录安装依赖并启动开发服务。

| 平台 | 安装依赖 | 启动前后端 |
| --- | --- | --- |
| Linux / macOS | `make install` | `bash scripts/dev.sh` |
| Windows PowerShell | `.\scripts\make.ps1 install` | `.\scripts\dev.ps1` |

打开 <http://localhost:5173>。Vite 将 `/api` 请求转发到本地后端，接口文档位于
<http://127.0.0.1:8000/docs>。运行下文的 Python 命令前，请先激活项目的 `.venv`。

## 开发流程

1. 从最新 `main` 创建短生命周期分支；
2. 先添加能失败的测试，再实现功能或修复；
3. 保持 Web 扫描的“永不执行仓库代码”边界；
4. 运行完整质量门；
5. 在 PR 中说明问题、证据、测试结果和对外契约变化。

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

## CI 平台覆盖

推送分支或提交 PR 后，在 [CI](.github/workflows/ci.yml) 中按任务名和系统查看结果。
Ubuntu、Windows 和 macOS 都会运行 Python 3.11–3.13 测试、MCP 测试、Python 3.10
独立 runner 测试、前端检查与构建，以及 Chromium 桌面和移动视口测试。
浏览器测试失败时，下载对应的 `browser-failures-<系统标签>` 查看报告和跟踪文件。
Docker、依赖审计、交接脚本检查和独立 MCP 安装验证在 Ubuntu 上运行。

## 贡献 MCP 或迁移 Skill

修改 [MCP 服务](mcp/README.md) 时，在 `mcp/src/mxready_mcp/` 开发 stdio 工具。
扫描、规则和报告逻辑复用 `src/mxready/`。保留 `mxready-mcp` 和
`python -m mxready.mcp.server` 两个入口。工具参数或返回值变化时，同步
[CLI 手册](docs/cli.md)、[网页接入页](frontend/src/components/McpIntegration.tsx)
和 [Skill 调用示例](skills/mxready-migration/references/mcp.md)。

默认开发环境不含 MCP SDK。从仓库根目录运行以下命令，避免可选依赖缺失导致测试被跳过。
安装 MCP 后，mypy 仍使用 Python 3.11 目标。它仅跳过间接依赖 `rpds` 使用新语法的
外部类型声明，项目源码和 MCP 适配器仍参与检查。

```bash
python -m pip install -e ".[dev,mcp]"
python -m pytest tests/backend/test_mcp_server.py tests/integration/test_mcp_stdio.py mcp/tests -v
```

本地扫描的回归应覆盖默认不注册 `scan_workspace`、启用后只能读取宿主选定的可信 Git 根目录、
修改后可重扫对比、本地报告不写入 Web 数据库。静态检查过程中不得运行被扫描项目的代码。

修改 [迁移 Skill](skills/README.md) 时，入口在 `skills/mxready-migration/SKILL.md`。
将案例和适用条件写入 `references/` 并从入口链接。用只有源码或导出 JSON 的场景复核说明，
确保没有 Python 和 MCP 时仍可使用。标明哪些是人工判断、扫描发现或真机结果。
涉及代码修改时，先展示差异、理由和风险，由宿主处理授权和执行。

### 验证独立下载

在装有开发依赖的环境里运行以下命令。新增共享模块或资源时，检查打包脚本的文件清单。

```bash
python scripts/build_components.py
python -m pytest tests/integration/test_components.py -q
```

集成测试会从仓库外运行构建脚本，检查 Skill 的元数据和参考文件，再构建 MCP wheel 并核对导入来源。
手动验收时将 `dist/mxready-mcp.zip` 和 `dist/mxready-skills.zip` 复制到仓库外的空目录。

- MCP 使用未安装完整 MXReady 的新虚拟环境。执行 `python -m pip install ./mxready-mcp.zip`、
  `python -m pip check` 和 `python -I -m mxready.mcp.server --version`。
  完整的 stdio 测试见 [MCP 开发验收](mcp/README.md#开发验收)。
- Skill 解压后单独复制 `mxready-migration/`，检查入口中的相对链接，按[示例](skills/README.md)做一次人工审查。

## 贡献规则

每条新规则必须包含：

- 稳定且不重复的 `MXR-<类别>-<三位编号>`；
- 一份会命中的最小正例；
- 一份语义相近但不应命中的反例；
- 对真实项目误报风险的说明；
- 至少一个一手资料链接，例如 MXMACA/cu-bridge、PyTorch、CMake 或 CUDA 官方文档；
- 面向人工复核的措辞，不得把静态模式描述为确定的不兼容。

不要仅引用博客、搜索结果页或无法追溯的二手结论。完整字段约束见 [docs/rules.md](docs/rules.md)。

## 安全变更

涉及仓库获取、路径处理、文件读取、命令执行、上传、HTML/SVG/Markdown 输出的变更，必须增加对应安全回归测试。不要为了扫描更多项目而放宽硬限制；若确需改变限制，请单独提案并解释威胁模型。

runner 的命令白名单、人工确认、`shell=False`、超时、脱敏和输出上限属于安全契约，不能在普通功能 PR 中绕过。

主包位于 `src/`，MCP 适配器位于 `mcp/src/`，依赖方向见[架构说明](docs/architecture.md)。修改模型后运行
`make contracts`（Windows：`.\scripts\make.ps1 contracts`），提交生成的 TypeScript 类型和 JSON Schema。
保持 runner 仅依赖标准库。涉及任务执行时覆盖并发领取、租约失效、重启恢复；涉及包资源时覆盖
`tests/integration/test_distribution.py`，验证 wheel 在源码目录之外可用。

安装模板保留在 `packaging/`，完整发布使用 `make release`（Windows：
`.\scripts\make.ps1 release`）；不要提交 `dist/` 或将已构建网页复制到受版本管理的 `src/`。
发布包应使用 `scripts/smoke_release.py` 在目标系统验证安装与启动，详见
[安装与发布方案](docs/installation.md)。

## 文档与界面

- 根目录只维护[中文 README](README.md) 和[英文 README](README.en.md)。安装、功能表和命令示例应双向同步。
- 对用户可见的静态状态和硬件状态必须始终分开；
- 不得引入百分比兼容分数；
- 中英文术语首次出现时应清楚解释；
- UI 变更需要可访问名称、键盘行为和响应式测试；
- 文档中的命令必须与当前 CLI/API 实现一致。

## 提交信息

推荐使用简短的约定式前缀，例如：

```text
feat: add CMake architecture rule
fix: avoid matching commented compiler flags
docs: explain verification result expiry
test: cover symlink traversal boundary
```

## 漏洞报告

请不要在公开 Issue 中粘贴密钥、访问令牌、私有仓库内容或可直接利用的细节。先按 [docs/security.md](docs/security.md) 中的披露流程联系维护者。
