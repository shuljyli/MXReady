# MXReady 命令行使用

`mxready`、`mxready-agent`、`mxready-scan`、`mxready-scan-public`、`mxready-build-bundle`、
`mxready-scan-batch`、`mxready-mcp` 与 `mxready-runner` 随安装包和开发环境提供
（安装方式见[安装与发布方案](installation.md)）。
本地 CLI 只用于开发者信任的本地目录；公开 Web API 不接受本地路径。
扫描命令与 Web 只读分析源码。可选的本地代码工作区可在提权并逐次批准后修改文件或执行命令。
真机验证命令由用户在受控主机上单独运行。

## 全屏交互终端（mxready）

这是一个持续命令输入的终端工作区：中间滚动查看输出与建议，底部输入命令，右侧显示项目、
任务和最近报告；终端变窄时侧栏自动隐藏。本地扫描和报告浏览均可离线使用，不调用语言模型。

```bash
# 从当前源码安装全屏终端
python -m pip install -e ".[tui]"
mxready
mxready /path/to/project --output-dir ./reports
mxready /path/to/project --no-state  # 本次不读写历史或报告目录索引
mxready --lang en /path/to/project    # 本次会话使用英文界面（zh|en）
# 源码开发环境（Windows 使用 .venv\Scripts\python.exe）
python -m pip install -e ".[dev]"
.venv/bin/python -m mxready
```

从包索引安装终端可使用 `python -m pip install --upgrade "mxready[tui]"`，实际发布版本以 PyPI 为准。
三平台均需 Python 3.11+、Git 与支持 ANSI / Unicode 的交互终端。macOS Apple Silicon
已完成本机交互检查；Windows / Linux 已实现平台适配并通过相应类型检查，实际终端交互验收仍待执行。
CI 三系统自动化结果以对应提交的 Checks 为准，不替代目标终端的字体、按键和缩放检查。

已有开发环境需重新安装以注册新增入口。启动时项目目录默认为当前目录；在界面内输入：

| 命令 | 用途 |
| --- | --- |
| `/scan [目录] [--repo-url URL] [--commit SHA]` | 扫描本地项目，目录默认 `.`，身份默认读取 origin / HEAD |
| `/public <URL> [--ref 分支/标签/提交]` | 扫描公开 GitHub / Gitee 仓库 |
| `/batch <清单文件或URL>` | 批量扫描，清单沿用下方 `mxready-scan-batch` 格式 |
| `/report [JSON路径]` | 打开报告；无当前报告时尝试恢复当前项目最近一次成功访问的报告 |
| `/findings [页码] [--severity blocker\|warning\|info\|all] [--rule ID] [--file 路径片段] [--query 词] [--reset]` | 搜索筛选发现，每页五项 |
| `/detail <编号> [页码]` | 查看发现的逐次位置、证据、建议和引用，编号与筛选无关 |
| `/plan [页码]` | 根据整份报告离线生成迁移任务，每页五项 |
| `/reports [--query 词] [--batch ID] [--all-projects]` | 显式选择已登记报告或批次结果，每页二十条 |
| `/compare [基线JSON] [当前JSON]` | 对比同仓库报告，单路径与当前报告比较，无参数选择基线 |
| `/compare --reset` | 解除选定的基线，保留当前报告 |
| `/bundle [JSON路径]` | 生成验证 ZIP，默认最近一次报告 |
| `/output [目录]` | 查看或设置后续任务的输出目录 |
| `/lang [zh\|en]` | 查看或切换界面语言；无参数时在中/英之间切换，选择会保存到状态库 |
| `/help` | 查看全部命令 |
| `/clear` | 清空屏幕，保留文件与命令历史 |
| `/cancel` | 取消当前任务并终止子进程树 |
| `/quit` | 停止运行中任务并退出 |

直接输入目录或 HTTPS URL 也可以开始扫描。带空格的路径请加引号，如
`/scan "C:\source code\extension"`。相对命令路径以启动时的项目目录为基准，`~` 展开为用户目录；
启动参数 `--output-dir` 的相对路径以启动命令所在目录为基准。
无 Git 身份的本地目录需要显式传入仓库 URL 与 40 位提交。这里的命令只调用现有扫描器，
不支持任意 shell 命令，不会安装依赖、构建或执行被扫描项目代码。

键盘操作：输入 `/` 显示命令建议，↑↓ 选择、Tab 补全；无建议时 ↑↓ 浏览恢复的历史及本次输入。
Enter 执行命令，Ctrl+P 打开可搜索命令面板，PgUp/PgDn 滚动结果，Esc 收起建议。
`/lang` 无参数时在中/英之间切换；也可用 `/lang zh|en`，或启动时传 `--lang zh|en`。
界面语言默认中文，选择保存到 TUI 状态库并在重启后恢复；`--lang` 只影响本次会话且优先于保存值。
Ctrl+C 中断当前任务（空闲时清空输入），Ctrl+L 清屏，Ctrl+Q 退出。
选择器中 ↑↓ 导航、Enter 打开、Tab 搜索、PgUp/PgDn 翻页、Esc 关闭并返回输入焦点；
长条目可按 `i` 打开完整缓存摘要并用 ↑↓ / PgUp/PgDn 滚动，Esc 返回列表。
对比弹层用 ←→ 或按钮切换分组，↑↓ 滚动内容，Esc 返回主报告。扫描中仍可筛选已加载报告，
但须等待任务完成后才能打开其他报告、对比或更换输出目录。
扫描在后台子进程中执行，界面可继续操作；一次只运行一个任务，
重复提交会提示等待或取消，不自动重试。取消不回滚已生成的文件；再次扫描会创建新目录。

默认报告与安装目录分离：macOS 为 `~/Library/Application Support/MXReady/reports`，
Linux 为 `${XDG_DATA_HOME:-~/.local/share}/mxready/reports`，Windows 为
`%LOCALAPPDATA%\MXReady\reports`；`MXREADY_DATA_DIR` 可覆盖数据目录。
输出目录优先级为显式 `--output-dir`、当前项目上次 `/output` 设置、默认 reports 目录；
恢复路径不创建目录，真正输出时再检查。启动项目始终由参数或当前目录决定。
每次扫描与验证 ZIP 使用独立的 `scan-<ID>`、`public-<ID>`、`batch-<ID>` 或 `bundle-<ID>`
子目录，保留旧文件。本地扫描仍使用原有的独占文件与扫描 ID 规则。
终端输出最多显示 256 KiB，达到上限后继续排空子进程输出，完整发现保存在报告文件中。

JSON 报告最多读取 20 MiB，兼容缺少 coverage / occurrences 的旧报告；来源文本中的终端控制字符
会转义，Rich 标记作为普通文本显示。硬件状态标为“导出时快照”：JSON 不含验证执行时间，
无法据此重新计算有效期，当前状态需从持有验证记录的 Web 服务读取。
终端扫描文件与 Web 数据库分开，结果不会自动出现在 Web 历史里。生成验证包不会运行 runner。

全屏入口要求 stdin / stdout 为终端。CI、管道与脚本请继续使用下方单次命令；
`mxready --help` 与 `mxready --version` 可在非交互环境使用，且无需安装 Textual。

### 从迁移计划到重扫复核

从仓库根目录启动终端，依次输入以下命令。全程可以离线操作。

```text
/report examples/reports/rescan/causal-conv1d-after.json
/plan
/detail 1
/compare examples/reports/rescan/causal-conv1d-before.json
```

`/plan` 不受当前筛选影响。相同规则 ID、版本、风险级别和类别的发现合成一项任务。
先看阻塞，再看警告。同级依次检查构建、依赖、内核语义、运行环境、测试和其他类别，
同类优先检查影响文件多、命中次数多的任务。提示级发现仍可用 `/findings` 查看。
每项显示最多三个原报告编号、相对路径、建议和验收步骤。任务排名会随重扫变化，
用 `/detail` 时请使用当前报告里的 `#` 编号。计划不修改文件或执行验证。

在[示例重扫](../examples/reports/rescan/README.md)中，`setup.py` 的一条警告消失，
它原来包含 18 次命中。当前计划仍有三项任务。按 Esc 关闭窗口，基线仍可供本次会话查询。
要请助手复核，可输入 `/code 解释这次重扫的差异，指出需要人工验证的步骤`。
若已在代码工作区，先用 `/scan` 返回，再用 `/compare --reset` 解除基线。

### AI 代码工作区（`/code` 与 `mxready-agent`）

可以先在扫描工作区体验单条发现的分析。以仓库根目录下的历史样例为例，以下命令均无需 API Key。

```text
/report examples/reports/causal-conv1d.json
/findings --rule MXR-ARCH-002
/detail 6
/detail 6 2
```

发现编号从 1 开始，始终对应这份报告中发现的原始顺序。筛选或翻页不会重新编号。
样例中第 6 项记录了 18 次命中，分布在 9 个不同起始行。每页最多 10 次命中和 5 条引用，
超长字段以省略号标记。旧报告没有逐次位置时只展示保留的聚合证据。详情不会改变筛选或列表页码。

安装可选的 BYOK（Bring Your Own Key）代码助手后，可用 `/code 解释发现 #6，给出复核步骤` 继续分析。
用户自行填写 OpenAI 兼容或 Anthropic Messages 端点、模型名与 API Key，程序不内置任何厂商
Key、默认端点或遥测。它不替代扫描器，也不改变“不执行被扫描仓库代码”的保证。

```bash
python -m pip install -e ".[agent]"
mxready-agent /path/to/project         # 独立入口，启动即进入代码工作区
mxready-agent /path/to/project --lang en
mxready --code /path/to/project        # 从 mxready 入口直接进入代码工作区
mxready-agent --agent-dir /secure/agent   # 覆盖配置与审计目录
```

扫描工作区与代码工作区各自保留输出和输入历史，使用 `/code`、`/scan` 往返切换；
切换时若任务正在运行会被拒绝，避免输出串台。代码工作区命令：

| 命令 | 用途 |
| --- | --- |
| `/code [消息]` | 在扫描工作区进入代码工作区；带消息时立即发送 |
| `/scan` | 返回扫描工作区（扫描上下文仍然保留） |
| `/plan [页码]` | 在本地查看当前报告的迁移任务，不向模型发送请求 |
| `/provider add <名称> --protocol openai\|anthropic --base-url URL --model MODEL` | 添加服务并弹出隐藏输入框录入 API Key |
| `/provider list` / `use <名称>` / `test [名称]` / `remove <名称>` | 查看、切换、连通性测试与删除服务 |
| `/model [名称]` | 查看当前模型，或修改当前服务的模型名 |
| `/permissions` | 查看只读状态、可用工具与审批规则 |
| `/elevate` / `/restrict` | 提权写文件/执行命令；每次操作仍需逐条批准 / 立即收回 |
| `/new` | 清空当前对话上下文（不删除配置） |
| `/clear` | 清空屏幕，保留对话上下文 |
| `/cancel` | 取消正在进行的模型请求或工具执行 |
| `/lang [zh\|en]` | 查看或切换界面语言 |
| `/help` / `/quit` | 代码工作区帮助 / 退出 |

每段报告对话首次发送前，终端会展示接收端、模型、报告 ID 和可请求的数据范围。
按 Esc 或 n 取消。选择允许后，同一段对话可继续查询报告。切换到内容不同的报告会新建模型对话、
清空代码输入历史并收回提权。原对话留在终端滚动区，不再发送。相同扫描 ID 对应不同内容时会提示冲突。
同一份报告在 `/scan` 和 `/code` 之间往返保留上下文。

报告工具包括 `report_summary`、`search_findings`、`finding_detail` 和 `migration_plan`。
搜索支持 `offset` 和 `max_results`，详情工具按 `number` 和 `page` 查询，计划按 `page` 翻页。
选定基线后，`compare_reports` 可按组查询，每页八条。默认 `changes` 包括新增、消失和有变化的保留项。
也可单查 `added`、`removed`、`retained`。两次独立扫描的分析条件确认一致时，
`blockers` 按 CI 规则列出新增、升级为阻塞或次数增加的阻塞项。仅当前报告的编号可查详情。
离线报告中的硬件状态仅为导出时快照。当前有效性请在 Web 服务中检查。

终端进入代码工作区、发送报告问题和请求提权时，会核对项目根目录的 Git 来源、提交、
工作区状态和已索引文件摘要。未通过核对时只提供上述报告工具，无法提权。公开扫描、旧报告或
仅声明来源的目录可能缺少本地证据。需要读取工作区时，请从目标 Git 仓库根目录启动终端，
将输出目录设在仓库外，再用 `/scan .` 生成新报告。

没有打开报告或报告与工作区匹配时，额外可用 `read_file`、`list_dir` 和 `search_text`。
提权后增加 `write_file`、`apply_patch`、`run_command`，三者都要求每次操作单独确认。
文件访问被限制在启动时的工作区内，拒绝 `..`、绝对路径逃逸、符号链接，以及 `.git`、`.ssh`、
`.env*`、`.mxready-agent`、`secrets.vault`、`audit.jsonl`、`state.db` 等敏感路径。
命令以参数数组、`shell=False` 执行，拒绝 `bash`/`cmd.exe`/`powershell` 等 shell 宿主，
默认超时 60 秒（可设 1–600 秒），stdout/stderr 各截断 16 KiB（合计 40 KiB），并剥离包含 key、
token、secret、password 等字样的环境变量。提权状态不会跨重启保存。

API Key 优先写入系统凭据库；不可用时回退到 `agent-dir/secrets.vault`，主密码仅在会话内存中，
使用 scrypt 派生密钥与 AES-GCM 加密。配置 `agent-dir/config.json` 只保存 `key_ref` 和
Key 的 12 位 SHA-256 指纹，绝不保存明文 Key；Key 也不会进入命令行参数、输入历史、界面回显或
`agent-dir/audit.jsonl`。`MXREADY_AGENT_API_KEY` 可仅为当前进程提供临时 Key，优先级最高且不落盘。
默认 `agent-dir` 为用户数据目录下的 `agent/`（与安装目录、Web 数据库分开），
可用 `--agent-dir` 覆盖；`MXREADY_DATA_DIR` 同时影响默认值。

模型请求使用 HTTPS（仅回环地址允许 HTTP），校验 TLS、忽略代理环境变量、不跟随重定向、
连接 10 秒、读取 180 秒；请求开始后不自动重试。一次对话最多 8 轮工具调用、20 万 token 预算，
单条消息最多 32 KiB。详细的密钥、网络、工具与审计边界见[安全模型](security.md)。


### 筛选、历史和报告选择

```text
/findings --severity blocker --file "csrc/" --query "warp"
/findings 2
/findings --severity all --rule "" --file "" --query ""
/findings --reset
/reports --all-projects --query "project"
/compare "baseline.json" "current.json"
```

不同筛选条件取 AND，关键词匹配标题、规则、路径、完整主/逐次证据、说明及建议中的任意字段；
文本使用 Unicode casefold，不区分大小写。规则 ID 去首尾空白并转大写后精确匹配；
路径只做字面子串匹配，匹配副本统一斜杠，不支持正则或 glob。关键词最多 256 字符，
路径条件最多 4096 字符、规则最多 100 字符，整条命令最多 8192 字符。
未提供的条件保持不变，空字符串清空单项。修改条件默认回第 1 页，也可同时指定新的页码；
无参数 `/findings` 保持当前页。`--reset` 不可混用其他参数；非法页码或参数保持原状态。
页数按聚合发现计，命中次数另显示为 ×N；筛选不会改变静态摘要、报告正文、导出或基线。

状态库为用户数据目录下的 `tui/state.db`，独立于 Web 的 `mxready.db` 和报告输出目录。
`--output-dir` 不改变状态库位置。每项目最多 200 条已接受的结构化命令，全库最多 100 个项目、
2000 份报告索引、200 个批次，每批最多 1000 条；超限只淘汰状态索引，不删除报告文件。
本机路径会留在用户状态库；URL 含用户信息、查询参数或片段时不保存该命令。
不保存任意原始输入、子进程输出、报告正文、环境变量或验证日志；恢复历史不执行命令。
解析/语义无效的输入只保留本次上下键编辑体验。`/clear` 仍只清屏。
使用 `--no-state` 完全关闭本次磁盘状态读写；库只读、损坏、锁超时或版本过新时提示一次并
降级为内存模式，保留原库，不阻断扫描。回退旧程序无需删除此独立文件。

启动只恢复历史、输出偏好和轻量目录，不自动扫描或读取报告正文。目录来源仅限显式打开的 JSON、
本次任务输出和已有索引，不递归搜索用户目录。列表摘要为“上次读取”，打开时重新有界校验。
浏览条件只在 scan ID 与内容 SHA-256 同时匹配时恢复；文件变化会清空旧条件。
缺失/无效报告保留原因，需显式提供修复后的路径重新打开。
`--all-projects` 扩展列表范围，不改变 `/scan` 默认目录和相对路径基准。

批量扫描结束打开结果列表，用户选择后才替换当前报告。`blocked` 是静态结论，不是执行失败；
批次完成/失败/取消与每项结果分开记录。CSV 缺失、损坏或超限时提示“批次汇总不可用”，
失败数量保持未知，只展示本次目录内校验过的 JSON；已完成报告在失败/取消后仍可登记。
汇总路径只接受目录内直接子文件，Markdown 后缀映射为同名 JSON；拒绝路径越界和元数据不一致。

对比分新增、消失、保留、级别变化、次数变化五组，每页五项；匹配键为规则 ID 与区分大小写的
相对路径，行号移动不会产生新增。不同仓库、重复键或相同 scan ID 的内容冲突会拒绝。
分析条件变化允许浏览但警示具体差异；缺少规则摘要时无法确认条件一致。
“消失”不代表已修复，级别和次数变化可能重叠；CI 基线仍保持原有严格条件。
对比不写新扫描报告，关闭后保留主报告、筛选和页码。
传入两个路径时，只有后一份与已打开报告内容一致，才会把基线用于报告对话，其余情况仅供本地查看。
更换或解除基线会结束原模型会话、清空代码输入历史并收回提权。重新选择失败或取消时不会沿用旧基线。
对话开始前会再次确认数据范围。更换当前报告内容也会解除基线。

TUI 摘要、对比和 Web 详情区分干净 Git 提交、工作区快照、显式声明目录与未记录来源，
完整显示关联提交、实际 HEAD、工作区状态和已索引文件集合摘要；未知值不补算，矛盾记录会警示。
工作区源码链接只指向关联提交，可能与命中内容不同；声明目录的提交未核对来源。
这些记录不证明签名、完整构建来源或硬件验证有效期。

## 离线 fixture 扫描（mxready-scan）

```bash
mxready-scan tests/fixtures/repositories/cuda_extension \
  --repo-url https://github.com/example/cuda-extension \
  --commit dddddddddddddddddddddddddddddddddddddddd \
  --output data/reports
```

PowerShell 单行写法：

```powershell
mxready-scan tests/fixtures/repositories/cuda_extension --repo-url https://github.com/example/cuda-extension --commit dddddddddddddddddddddddddddddddddddddddd --output data/reports
```

命令生成 `<仓库>-<commit12>.json`、`.md`、`.svg` 和 `.sarif`。每次扫描具有独立的扫描 ID；
任一种同名输出已存在时，四个文件统一改用 `<仓库>-<commit12>-<scan_id无连字符>`，保留旧文件。
终端会打印本次实际文件名。退出码为：`0` 表示通过或仅有警告，`2` 表示存在阻塞项，`1` 表示操作失败。

本地报告记录 `source` 元数据。`git-commit` 表示 HEAD 已核对、Git 状态干净，且每个纳入分析的文件都被 Git 跟踪并纳入工作区状态检查。
`working-tree` 表示工作区有变动、分析纳入了未跟踪或 Git 跳过状态检查的文件，或稀疏检出缺少扫描范围内的已跟踪文件。
例如 `.gitignore` 忽略的源码仍可能参与本地扫描。`declared-directory` 表示 Git 来源由调用者声明。
`actual_commit` 记录 HEAD，`dirty` 记录 Git 状态。仅因稀疏检出缺少文件时，
`dirty` 仍为 `false`。`input_digest` 为排序后的已索引路径及文件摘要集合的 SHA-256。
它只描述参与分析的文件，不是完整仓库、构建产物或可信执行证明。旧报告无此字段时继续读取。
显式 `--commit` 与可探测的 HEAD 不同，或扫描前后 HEAD、工作区状态或已核对的 Git 索引变化时，退出 1 且不写报告。
工作区扫描仍然可用，报告会提示扫描内容或范围可能与关联提交不同。
启用 `--require-clean-source` 时，当前报告和所用基线都必须具有干净提交来源，详见[基线 CI 策略](report-workflow.md#基线-ci-策略)。
请同时检查 `coverage`，干净提交来源允许存在因大小、编码等限制而跳过的文件。
若参与分析的文件不在 Git 索引中（包括被忽略的生成源码），报告会标记为
`working-tree` 并通过 `LOCAL_UNTRACKED_INPUT` 记录文件数。
`dirty` 保留 Git 的状态判断，因此此时也可能为 false。

公开仓库和批量 CLI 与本地 CLI 共用终端编码回退，西文旧代码页使用英文摘要；
编码无法表示的用户路径以转义字符输出，不会因打印结果而中断扫描或漏写批量汇总。

在 Git 仓库目录中运行时可省略 `--repo-url` 与 `--commit`，命令默认读取 `origin` 地址与当前 `HEAD`（SSH 形式的 `origin` 会转换为 HTTPS 地址）；探测不到时会在报错信息里指明需要显式传入的参数。

终端直接输出极简检查结果（命中按严重程度排序，最多列出 5 条，其余见报告文件）：

```text
MXReady: blocked | 阻断 1 · 警告 2 · 提示 3
  阻断 MXR-TOOLCHAIN-001 检测直接 nvcc 工具调用 (setup.py:5)
  警告 MXR-DEPENDENCY-001 检测 flash-attn 依赖 (requirements.txt:2)
  警告 MXR-PATH-001 检测硬编码 CUDA 安装路径 (setup.py:4 x2)
  提示 MXR-CMAKE-001 识别 CMake CUDA 语言 (CMakeLists.txt:2)
  提示 MXR-HEADER-001 识别 cuda_runtime.h 头文件 (csrc/kernel.cu:1)
  … 其余 1 项见报告文件
报告: cuda-extension-dddddddddddd.json / cuda-extension-dddddddddddd.md / cuda-extension-dddddddddddd.svg
```

## 公开仓库证据与验证包（mxready-scan-public / mxready-build-bundle）

使用标签生成公开报告时，沿用同一套主机白名单、Git 限制和只读分析器。
每次扫描都有独立 ID。JSON、Markdown、SARIF 任一同名文件已存在时，整组文件名追加扫描 ID。
重复执行后请使用终端打印的实际名称生成验证包。

```bash
mxready-scan-public https://github.com/pytorch/extension-cpp \
  --ref 1c325b202ae5e11de3cefb9a65be28f47949edd4 \
  --label pytorch-extension-cpp \
  --output examples/reports
```

GitHub 的 Git 传输超时或内部失败时，该本地证据命令可以改用提交锁定的安全归档；每个 HTTP 请求有 60 秒总时限，压缩与展开后的内容受 50 MiB 限制，归档中的目录和符号链接也计入 10,000 条目上限。Web API 仍使用受限 Git 获取路径。

从 JSON 报告生成安全默认验证 ZIP：

```bash
mxready-build-bundle examples/reports/pytorch-extension-cpp.json \
  --output examples/verification/pytorch-extension-cpp-verification.zip
```

生成清单默认不含项目命令（ZIP 内附 `project-commands.example.json` 模板，需人工审阅并替换为实际 smoke 命令后填入清单）。请先阅读 [真机验证交接](../examples/verification/README.md)，再在自己控制的沐曦服务器上人工补充并执行命令。

## 批量评估多个仓库（mxready-scan-batch）

迁移评估通常面对一批仓库。`mxready-scan-batch` 接收清单文件（每行一个仓库，
可选分支/标签/40 位提交，`#` 注释）或直接传 URL，逐仓复用与单仓扫描相同的安全
获取与只读分析管线，输出每仓报告和汇总总表：

```bash
mxready-scan-batch repos.txt --output data/batch
# 或混合来源：mxready-scan-batch repos.txt https://github.com/pytorch/extension-cpp
```

```text
[1/3] pytorch/extension-cpp → warnings（阻断 0 · 警告 2 · 提示 1）
[2/3] example/missing-repo → 失败: REPOSITORY_NOT_FOUND: 未找到仓库或指定分支、标签、提交，请检查输入。
[3/3] example/cuda-ext → blocked（阻断 1 · 警告 2 · 提示 3）
汇总: 成功 2 · 失败 1（其中阻塞 1）
报告: data/batch/batch-summary.csv 与 data/batch/batch-summary.md
```

`batch-summary.csv`（UTF-8 BOM，Excel 可直接打开）逐仓记录提交、状态、三档计数、
主要规则与报告文件；`batch-summary.md` 生成带链接的汇总表，适合直接贴进评估结论。
同一提交的不同 ref 各自保留报告，CSV 指向实际导出文件。
已有汇总时，新汇总的 CSV 与 Markdown 文件名会追加同一个批次 ID。
退出码：`0` 全部成功且无阻塞，`2` 成功但存在阻塞仓库，`1` 存在扫描失败。

输入方式请按场景选择：Web 支持单仓和每批最多 10 个公开仓库 URL，提供进度、失败项新建重试与汇总 JSON；本地目录使用 `mxready-scan`，大型清单使用上述批量 CLI。Web 批量在文本框逐行输入，不上传清单文件或源码 ZIP。
验证 runner 生成的 `result.json` 是真机验证结果，不是待扫描的源码输入。

## MCP（供编码 Agent 调用）

`mxready-mcp` 把同一套扫描管线暴露为 Model Context Protocol 工具。它的用途是让编码 Agent
在动手改代码前拿到可核验的迁移事实，而不是凭模型记忆猜测 CUDA 与 MXMACA 的差异。

独立使用时，按 [MCP 安装说明](../mcp/README.md) 在新环境安装 `mxready-mcp.zip`。
[迁移 Skill](../skills/README.md) 可以独立阅读源码或导出的 JSON。
完整应用的开发环境可在仓库根目录安装 MCP 依赖。

```bash
python -m pip install -e ".[mcp]"
mxready-mcp
```

默认使用 stdio 传输，日志写入 stderr，stdout 只承载协议消息。前八个工具默认启用。

| 工具 | 作用 |
| --- | --- |
| `scan_repository` | 扫描公开仓库，在超时内返回按严重度排序的发现（含 file:line、证据与建议） |
| `get_report` | 按 `scan_id` 读取报告，支持 `cursor` 分页、`severity` 和 `file` 筛选 |
| `get_scan` | 查询原任务的进度或失败原因，不重复创建扫描 |
| `list_rules` | 列出内置规则，可按 `category` / `severity` 过滤 |
| `explain_rule` | 返回单条规则的判据、建议与一手引用 |
| `get_finding_detail` | 用 `scan_id` 与原始 `number` 查询具体命中位置、建议和引用 |
| `get_migration_plan` | 按 `scan_id` 获取按优先级排列的任务、位置和验收步骤 |
| `compare_reports` | 用 `baseline_id`、`current_id` 比较同仓库快照，`group` 选择分组 |
| `scan_workspace` | 启动时显式传入 `--workspace` 才注册，仅扫描已选定的可信 Git 根目录 |

扫描公开 GitHub / Gitee 仓库时，Web 与 MCP 需要使用同一本地数据目录才能互相查询报告。
本地模式示例为 `mxready-mcp --workspace /absolute/path/to/trusted-repo`，要求有 HEAD 和 GitHub/Gitee origin。
本地报告包含工作区未提交的内容，只在本进程内存保留最近四份。请在授权共享源码片段后启用。
用 `scan_workspace` 返回的 ID 查询计划，按 `locations` 里的 `number` 复核证据，修改后重扫，
再用前后两个 ID 对比。列表按严重度排序，排序位置和任务排名都不能替代 `number`。
核对来源、范围和分析条件后再解释差异。静态结果不能证明真机兼容。
网页的“MCP 接入”可生成默认 stdio 配置，不自动开启本地目录访问。

## 远程验证 runner

`mxready-runner` 是只依赖标准库的真机验证 CLI，见 [runner 指南](runner.md) 与
[真机验证交接](../examples/verification/README.md)。
