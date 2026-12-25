# MXReady 安装与发布方案

当前源码版本为 1.1.0。以下文件名对应本版本，实际可用附件以 GitHub Releases 和 PyPI 为准；
安装后核对实际包版本，不能用源码测试结果代替注册表产物验收。

## 选择安装方式

| 使用场景 | 方案 | 使用者需要准备 |
| --- | --- | --- |
| Windows 10/11 | `mxready-1.1.0-windows.zip` | Python 3.11+（含 pip）、Git、PowerShell 5.1+ |
| Linux | `mxready-1.1.0-linux.zip` | Python 3.11+（含 venv/pip）、Git、Bash |
| macOS（Apple Silicon / Intel） | `mxready-1.1.0-macos.zip` | Python 3.11+（含 pip）、Git、Bash |
| 只给编码助手接入扫描工具 | [MCP 源码包](../mcp/README.md) `mxready-mcp.zip` | 独立的 Python 3.11+ 虚拟环境、pip、Git、支持 stdio 的客户端 |
| 按迁移指南审阅源码或报告 | [迁移 Skill](../skills/README.md) `mxready-skills.zip` | 可直接阅读，也可放入宿主技能目录，无需 Python 或 MCP |
| 自行维护 Python 环境，只要能用起来 | PyPI 上的 `mxready` | Python 3.11+（含 pip）、Git |
| 已有 Python 环境 / 自动化部署 | `mxready-1.1.0-py3-none-any.whl` | Python 3.11+、Git |
| 容器部署 | 仓库中的 Dockerfile / Compose | Docker Engine + Compose；桌面系统也可用 Docker Desktop |
| 开发与修改源码 | Git 源码 + 开发脚本 | Python 3.11+、Git、Node.js 22+ |

三种平台安装 ZIP 包含预构建网页与 Python wheel。安装时创建包目录内的 `.venv`，
默认联网下载 Python 依赖；安装包不附带 Python、Git、GPU 驱动或完整离线依赖。
使用者无需 Node.js，也无需安装 PyTorch/CUDA/MXMACA 即可做静态扫描。
MXReady 的 wheel 自身为纯 Python、跨平台；依赖中的二进制 wheel 由 pip 根据当前系统和 CPU 选择。
若对应 Python/CPU 没有依赖 wheel，安装会明确失败，不会自动编译依赖。

这些包不是原生 `.exe`、`.msi`、`.deb`、`.rpm`、`.dmg` 或 `.app`，也没有系统代码签名。
Windows、Linux 和 macOS 包共享相同应用代码，区别是安装与启动入口。
建议先用 CI 覆盖的 Python 3.11/3.12；其他 Python 3.11+ 版本取决于依赖的支持情况。
沐曦硬件验证仍须在用户控制且配置好驱动的目标主机单独运行 runner。

## 单独使用 MCP 或 Skill

从包含对应附件的 [Release](https://github.com/shuljyli/MXReady/releases) 下载安装包。
未发版的提交可在 [CI](https://github.com/shuljyli/MXReady/actions/workflows/ci.yml) 对应运行的
Artifacts 中下载 `mxready-mcp-source` 或 `mxready-migration-skill`，先解开外层归档。
也可在仓库根目录运行 `python scripts/build_components.py`，仅用 Python 标准库构建这两份 ZIP。

- **MCP** 在新虚拟环境中执行 `python -m pip install ./mxready-mcp.zip`，再运行
  `mxready-mcp --version`。pip 会安装第三方依赖。ZIP 已包含所需扫描源码与规则，
  只复制仓库的 `mcp/` 目录会缺少这些模块。独立包与完整应用使用相同的模块名，请分开安装。
- **Skill** 解压后把整个 `mxready-migration/` 目录复制到宿主的技能目录，
  保留 `SKILL.md`、`agents/` 和 `references/` 的相对位置。也可以直接复制
  [仓库中的技能目录](../skills/mxready-migration/)。

## 获取与校验

维护者执行下文的完整构建命令后，在 `dist/` 获得三种平台安装 ZIP、两个独立组件 ZIP、通用 wheel、源码包及
`SHA256SUMS.txt` 和 `build-provenance.json`。发布到 GitHub 后可从
[Releases](https://github.com/shuljyli/MXReady/releases) 获取；若版本没有附件，应先自行构建。
含网页的 wheel 与源码包同样发布到 [PyPI](https://pypi.org/project/mxready/)，联网环境可直接
`python -m pip install mxready`，见下文「PyPI 在线安装」。
CI 的 `Release packages` 工作流也提供打包产物下载；手动运行不创建公开 Release，`v*` 标签通过安装矩阵后才发布附件。

校验下载文件（把占位的文件名替换为实际 ZIP 名称）：

```powershell
Get-FileHash .\mxready-1.1.0-windows.zip -Algorithm SHA256
```

Linux 可在附件所在目录执行 `sha256sum -c SHA256SUMS.txt`，macOS 执行
`shasum -a 256 -c SHA256SUMS.txt`；这两个批量命令需要下载清单中的全部文件。
只下载一个 ZIP 时，单独计算该 ZIP 的 SHA-256 并对照清单对应行。
安装器还会校验包内 wheel 的摘要；摘要用于发现传输或解压损坏，不代替发布者签名。

## Windows 安装与启动

先确认 `py -3 --version`（或 `python --version`）为 3.11+，`git --version` 可用。
将 ZIP **完整解压**到当前用户可写的目录，例如 `C:\Users\你的用户名\Apps\`，进入解压目录：

```powershell
.\install.ps1
.\start.ps1
```

机器上有多个 Python 时，先执行 `$env:PYTHON = "C:\Python311\python.exe"` 指定解释器，
再运行 `.\install.ps1`。

若 Windows 拦截从网络下载的脚本，核对来源和摘要后，执行
`Unblock-File .\install.ps1` 与 `Unblock-File .\start.ps1`。
若执行策略仍阻止脚本，可以只为本次运行使用：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\install.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .\start.ps1
```

也可以直接运行 `py -3 install.py`，再运行
`.\.venv\Scripts\python.exe -m mxready.cli.serve`。
安装过程不需要管理员权限。不要把解压目录放在只读的 `Program Files` 下。

## Linux 安装与启动

确认 `python3 --version` 为 3.11+、`git --version` 可用。Debian/Ubuntu 若缺少 venv，
由系统管理员安装对应版本的 `python3-venv`；其他发行版使用自己的包管理器。
完整解压 ZIP 到用户可写目录，进入该目录：

```bash
bash install.sh
bash start.sh
```

如果默认 `python3` 过旧，可显式选择已安装的版本：

```bash
PYTHON=python3.11 bash install.sh
```

不需要 `sudo pip`。有图形桌面时在浏览器中打开服务地址；服务器长期运行方案见部署文档。

## macOS 安装与启动

安装适合本机 CPU 的 Python 3.11+，并确认 `python3 --version` 与 `git --version` 可用。
Python 可从 [python.org](https://www.python.org/downloads/macos/) 安装，Git 可通过
Apple Command Line Tools 提供。完整解压到用户可写目录，例如 `~/Applications/`，进入目录：

```bash
bash install.sh
bash start.sh
```

Intel 与 Apple Silicon 使用同一个 macOS ZIP；pip 按所运行的 Python 架构选择依赖。
不要混用两种架构的虚拟环境，也不要复制其他电脑的 `.venv`。

## 使用、数据与升级

三平台启动后均打开 <http://127.0.0.1:8000>；健康检查为
<http://127.0.0.1:8000/api/health>。终端保持运行，`Ctrl+C` 停止服务。
端口被占用时，使用 `bash start.sh --port 8123` 或 `.\start.ps1 --port 8123`。
包目录可以包含空格、中文，但安装后不应移动整个目录：venv 的入口可能记住原路径。
需要移动时，在新位置重新运行安装脚本并重建 `.venv`。

`mxready-serve` 的默认数据库目录与程序目录分离：

| 平台 | 默认数据目录 |
| --- | --- |
| Windows | `%LOCALAPPDATA%\MXReady`（未设置时回退 `~/AppData/Local/MXReady`） |
| Linux | `${XDG_DATA_HOME:-~/.local/share}/mxready` |
| macOS | `~/Library/Application Support/MXReady` |

目录内包含 `mxready.db` 和扫描临时目录 `tmp/`。`--data-dir` 可以指定数据位置；
其次使用 `MXREADY_DATA_DIR`，最后使用上述系统默认值。`MXREADY_TEMP_DIR` 可单独覆盖临时目录。
升级前停止服务并备份数据库；把新版本解压到新目录、运行安装和启动脚本即可复用原有数据。
不要同时启动两个不同版本来升级同一个数据库。卸载时停止服务并删除安装目录，历史数据保留；
确认不再需要历史报告后再手动删除用户数据目录。

直接使用 `uvicorn mxready.app:create_app --factory` 时，数据目录仍默认是工作目录下的 `data/`，
方便现有开发与服务器配置继续使用。只有 `mxready-serve` 使用上述用户目录约定。
若从旧的源码启动方式迁移，先停止旧服务，再指定 `--data-dir` 指向原有 `data/` 的绝对路径。

环境变量配置见源码中的 `.env.example` 和部署文档；启动脚本不自动加载 `.env`。
默认监听 `127.0.0.1`。共享网络部署前按安全模型设置反向代理、访问控制与 TLS。

## PyPI 在线安装

PyPI 上的 `mxready` 与 GitHub Release 的 wheel 是同一份产物：发布工作流先在三平台安装并启动通过，
再上传注册表，wheel 内含网页、规则与验证 schema，因此不需要 Node.js，也不需要自行构建前端。

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install mxready
mxready-serve
```

Windows 把 `python3` 改为 `py -3`、`.venv/bin/` 改为 `.venv\Scripts\`。启动后同样打开
<http://127.0.0.1:8000>。

随包安装的命令有 `mxready-serve`、`mxready-scan`、`mxready-scan-public`、`mxready-scan-batch`、
`mxready-build-bundle`、`mxready-runner`。要在完整应用中启用 MCP 服务，可用
`python -m pip install "mxready[mcp]"` 安装。数据库沿用 `mxready-serve` 的系统默认目录，
升级只需 `python -m pip install -U mxready`，历史报告保持不变。

希望与宿主 Python 环境隔离时改用 pipx 或 uv，两者都会建立独立虚拟环境并把命令放入 PATH：

```bash
pipx install mxready
uv tool install mxready
```

PyPI 安装按包声明的版本范围联网解析依赖，不保证与 ZIP 内 `runtime-constraints.txt` 的取值完全一致，
也不提供离线安装；需要固定依赖版本或离线部署时，仍按上文的 ZIP 安装器与下文的离线准备步骤执行。

若 pip 的默认索引被设为国内镜像站，刚发布的版本同步到镜像存在延迟，此时 `pip install mxready` 会报
`No matching distribution found`；临时加 `--index-url https://pypi.org/simple` 从官方索引安装即可，
不必为一次安装改动全局 pip 配置。

## wheel 安装与离线准备

已经维护 Python 环境的用户可以直接安装 wheel；推荐为 MXReady 建立专用 venv：

```bash
python3 -m venv .venv
.venv/bin/python -m pip install ./mxready-1.1.0-py3-none-any.whl
.venv/bin/mxready-serve
```

Windows 将上面的 `python3` 改为 `py -3`、`.venv/bin/` 改为 `.venv\Scripts\`。
wheel 已包含网页、规则与验证 schema，无需重新构建网页。
普通 `python -m build` 从开发源码构建的包可能不含网页，完整分发请使用发布脚本。

ZIP 安装器使用包内 `runtime-constraints.txt` 固定核心运行依赖版本。直接安装 wheel 仍按其声明的版本范围解析；
需要与 ZIP 一致时，从相同发布 ZIP 取出该文件，给 pip 增加 `--constraint runtime-constraints.txt`。
约束不包含可选 MCP 或开发依赖，也不代表所有 CPU/Python 组合均已验证。

如需离线安装，先在**相同操作系统、CPU 架构与 Python 版本**的联网机器上解压对应 ZIP，
进入解压目录，下载依赖 wheel：

```bash
python3 -m pip download --only-binary=:all: --constraint runtime-constraints.txt --dest packages ./packages/mxready-1.1.0-py3-none-any.whl
```

Windows 使用 `py -3 -m pip download`。将整个目录复制到离线机器，执行
`bash install.sh --offline` 或 `.\install.ps1 -Offline`。
目标机器仍需预装 Python（含 venv/pip）和 Git。运行本地目录扫描无需公网，
Web 公开仓库扫描仍需要访问 GitHub/Gitee；离线安装不意味着可离线克隆远程仓库。

## 维护者构建与目录约定

在安装开发依赖后执行：

```bash
make release
# Windows PowerShell
# .\scripts\make.ps1 release
```

底层入口是 `python scripts/build_release.py`，默认执行 `npm ci` 和 `npm run build`，
把前端复制到临时源码树的包资源中，再从 sdist 构建 wheel。随后生成三种平台安装 ZIP，
调用 `scripts/build_components.py` 构建 MCP 和 Skill，统一计算 SHA-256。
已在本次构建中完成前端构建时，可以传 `--skip-frontend-build`，复用 `frontend/dist/`。
构建器会检查 wheel 中是否包含全部网页资源。前端构建或 Python 打包失败时不输出本次新包。
输出位置可以通过 `--output <目录>` 调整；同名产物会被本次成功构建覆盖。

```text
packaging/                 受版本管理的安装模板
  install.py               共享安装逻辑
  runtime-constraints.txt   发布 ZIP 的核心运行依赖版本
  windows/                 PowerShell 安装、启动脚本
  unix/                    Bash 安装、启动脚本
scripts/build_release.py   构建编排，不放业务逻辑
scripts/build_components.py 独立打包 MCP 和 Skill
src/mxready/cli/serve.py    安装后的生产启动入口
docs/installation.md       安装、升级、离线与构建说明
dist/                      本地生成，Git 忽略
  mxready-1.1.0-windows.zip
  mxready-1.1.0-linux.zip
  mxready-1.1.0-macos.zip
  mxready-mcp.zip
  mxready-skills.zip
  mxready-1.1.0-py3-none-any.whl
  mxready-1.1.0.tar.gz
  SHA256SUMS.txt
  build-provenance.json
```

平台安装 ZIP 内仅保留 `packages/`、安装/启动入口、共享安装器、依赖约束、安装说明、许可证和 wheel 摘要。
`.venv/` 安装时生成；用户数据库不放入发布包。不要提交 `dist/`、`build/`、下载依赖或虚拟环境。
源码目录中的 `src/mxready/resources/` 只保留受维护的规则与 schema；网页资源仅在临时打包目录中合并。

`.github/workflows/release.yml` 在 `v*` 标签或手动触发时构建，并在 Windows/Linux/macOS 上
解压对应 ZIP、运行安装入口，在源码目录之外检查网页、静态资源、规则与验证 ZIP。
通过后才上传构建附件；这不表示已经在所有 CPU、所有 Python 版本或沐曦真机上完成验证。

### PyPI 受信发布者（一次性配置）

发布使用 PyPI 的 Trusted Publishing（GitHub Actions 换取 OIDC 短期令牌），仓库里不保存 API token：

1. PyPI 账号开启两步验证；
2. 项目还不存在时，从 PyPI 账号侧栏的 **publishing** 添加 GitHub Actions 的 *pending publisher*，
   填 Project name `mxready`、Owner `shuljyli`、Repository `MXReady`、Workflow name `release.yml`、
   Environment `pypi`；首次成功发布即创建该项目，并把这条 pending 配置转成正式受信发布者；
3. pending publisher 在实际使用前不保留名字，若期间被他人抢注则配置失效；项目存在后，配置改到
   项目页面的 **Publishing** 下维护。

`v*` 标签触发时 `pypi` 作业排在 `install` 矩阵之后，只上传 wheel 与 sdist。PyPI 不允许覆盖已发布
版本，重跑同一标签会直接失败，需要先递增 `pyproject.toml` 的版本号。

### 首个版本从本地上传（可选，一次性）

上一条路径需要仓库里已有带 `pypi` 作业的发布工作流；项目还不存在、又想先把包发出去时，可以在本地
构建后直接上传，两条路径二选一：

```bash
npm --prefix frontend ci && npm --prefix frontend run build
python scripts/build_release.py --output dist --skip-frontend-build
python -m pip install twine
twine check dist/mxready-1.1.0-py3-none-any.whl dist/mxready-1.1.0.tar.gz
twine upload dist/mxready-1.1.0-py3-none-any.whl dist/mxready-1.1.0.tar.gz
# Username 填 __token__，Password 填 PyPI 账号级 API token
```

项目还不存在时无法创建 project-scoped token，因此首次上传要用账号级（Entire account）token，
上传成功后改回项目级或直接改用受信发布者。本地构建的 wheel 与 CI 产物功能一致但字节摘要不同，
所以同一版本的 `SHA256SUMS.txt` 只能对应一个渠道；从下一个版本起改由 `v*` 标签统一发布，
两个渠道就是同一份产物了。

维护者的证据留存命令和逐项发布门槛见 [发布验收](release-acceptance.md)。
安装矩阵保留每组的在线和 `--no-index` 检查日志；后者不等于操作系统已断网。

`build-provenance.json` 记录 Git 提交、构建 Python/平台、已安装构建依赖版本和前端锁文件/运行约束的 SHA-256，
并纳入 `SHA256SUMS.txt`。从没有 Git 元数据的源码 ZIP 构建时提交为 null；该记录不保证构建字节完全一致，
也不能替代各平台安装日志。更新依赖约束后必须重新执行安装验收。

服务器的 systemd、Docker、代理和备份方案见源码中的 `docs/deployment.md`；
完整安全约束见 `docs/security.md`；硬件验证流程见 `docs/runner.md`。
打包依据：[PyPA 打包指南](https://packaging.python.org/en/latest/tutorials/packaging-projects/)、
[setuptools 包资源说明](https://setuptools.pypa.io/en/latest/userguide/datafiles.html)。

## Windows 开发环境问题排查

从源码安装开发依赖（`.\scripts\make.ps1 install`）时的常见问题如下。

### pytest 临时目录

仓库已在 `pyproject.toml` 中将 pytest 临时目录固定到项目本地 `.pytest-temp/`（已加入 `.gitignore`），
因此正常测试不会写入 `%TEMP%\pytest-of-*`。

若看到 `%TEMP%\pytest-of-<用户名>` 报 `PermissionError`，通常是某个提权终端运行 pytest 时创建了
带异常权限的残留目录。该目录普通权限无法删除，可改用固定 basetemp 运行（无需处理僵尸目录）：

```powershell
.\.venv\Scripts\python.exe -m pytest --basetemp="$env:TEMP\mxr-pytest"
```

若确要清理僵尸目录，请在**管理员 PowerShell** 中执行：

```powershell
takeown /f "$env:TEMP\pytest-of-*" /r /d y
icacls "$env:TEMP\pytest-of-*" /grant "$env:USERNAME:(OI)(CI)F" /t /c
Remove-Item -Recurse -Force "$env:TEMP\pytest-of-*"
```

### 安装失败排查

如果运行 `.\scripts\make.ps1 install` 时失败，按下面顺序检查：

1. **执行策略**：先运行 `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`。
2. **Python**：`py -3.11 --version` 或 `python --version` 应显示 3.11+。没有 `py` 启动器时，
   在 <https://www.python.org/downloads/> 安装时勾选 “Add python.exe to PATH”。
3. **Node.js**：`node --version` 应为 20.19+ 或 22.12+，`npm --version` 可用；否则安装 Node.js 22 LTS。
4. **Git**：扫描功能依赖 `git --version` 可用。
5. **网络下载失败**：国内环境优先使用镜像：

   ```powershell
   $env:PIP_INDEX_URL = "https://pypi.tuna.tsinghua.edu.cn/simple"
   .\.venv\Scripts\python.exe -m pip install -e ".[dev]"

   cd frontend
   npm ci --registry=https://registry.npmmirror.com
   cd ..
   ```

6. **重复安装**：`make.ps1 install` 可以安全重跑，会刷新 Python 可编辑安装并按锁文件重新执行 `npm ci`。
7. **PowerShell 兼容性**：入口脚本保持 ASCII 源码，可由 Windows PowerShell 5.1 和 PowerShell 7
   直接解析；项目运行日志仍使用 UTF-8。

如果以上步骤仍失败，请把 `install` 的完整报错和 `py --version`、`node --version`、`npm --version`、
`git --version` 输出一起发给项目维护者（shuli_ljy@outlook.com / 2199553510@qq.com）。
