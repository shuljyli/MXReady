# 前端功能补全方案（含 MCP 接入展示）

日期：2026-10-31

状态：FE-01～FE-09（P0/P1）已实施并验证；2026-11-02 继续补齐历史、验证详情、人工清单和报告对比。第 1～10 节保留最初方案的核对基线，第 11 节记录第一轮结果，第 12 节记录本次优化；旧方案中的“未实现”描述不代表当前状态。

## 1. 要补什么

优先补齐 **MCP 接入中心、完整规则浏览、报告中被遗漏的信息**，再完善报告检索、任务定位、验证说明和服务信息。

当前后端的大部分 HTTP 操作已经接入前端，主要问题是接口返回的信息没有完整展示，以及 CLI/MCP 能力在网页中无法被发现。另有部分功能虽然有内部存储，但没有公开查询或写入接口，不能仅靠前端补齐。

本文将开发范围分为：

- **P0：本轮应补**，包括用户明确要求体现的 MCP，以及已经存在的数据遗漏和错误版本展示。
- **P1：接着补**，利用现有接口完善查找、分享和使用引导。
- **后续扩展：需要新增后端能力**，单独说明依赖，不计入纯前端补全的交付承诺。

本方案承接 [前端重设计记录](frontend-redesign.md)，继续采用现有工作台样式。新增导航和复制操作是本轮功能扩展，替代旧设计中“单一工作区、不新增复制按钮”的范围约定。

## 2. 已有功能核对

下列能力已经存在，不应再作为“前端从零新增”列入开发量：

| 已有能力 | 当前前端位置 | 核对结果 |
| --- | --- | --- |
| 公开仓库扫描、可选分支/标签/提交 | `ScanForm` | 已接入 `POST /api/scans` |
| 扫描阶段、轮询和异常展示 | `ScanProgress`、`useScan` | 已接入任务查询；有请求中止与有界重试 |
| 通过 `?scan=<UUID>` 恢复任务和报告 | `useScan` | 已实现刷新恢复及 `popstate` 响应 |
| 静态状态、真机状态分开显示 | `ReportView`、`VerificationPanel` | 已实现 |
| 发现证据、文件行号、建议、参考链接 | `FindingCard` | 已实现，部分字段未展示 |
| 按严重级别筛选 | `ReportView` | 已实现，含方向键/Home/End 操作 |
| 分析警告、迁移清单 | `ReportView` | 已展示，清单关联和状态仍可补充 |
| JSON、Markdown、SVG 徽章 | 报告工具区 | 已有真实资源链接 |
| 验证包下载、结果上传 | `VerificationPanel` | 已接入；已有 1 MiB 和 JSON 文件检查 |
| 规则数量 | `App` | 已请求 `/api/rules`，但只使用规则数量 |

主要前端依据：[App.tsx](../frontend/src/App.tsx)、[useScan.ts](../frontend/src/hooks/useScan.ts)、[ReportView.tsx](../frontend/src/components/ReportView.tsx)、[FindingCard.tsx](../frontend/src/components/FindingCard.tsx)、[VerificationPanel.tsx](../frontend/src/components/VerificationPanel.tsx)。

## 3. 缺口与开发清单

| 编号 | 优先级 | 当前缺口 | 要增加的内容 | 数据或能力来源 | 后端改动 |
| --- | --- | --- | --- | --- | --- |
| FE-01 | P0 | 网页完全没有 MCP 入口 | 独立 MCP 接入中心、安装/配置复制、4 个工具说明、报告交接示例 | `mxready.mcp.server`、`pyproject.toml` | 基础展示不需要 |
| FE-02 | P0 | 规则接口只用于计数；页头写死“规则集 v1”，当前内置规则集实际为 v4 | 规则库页面、详情、搜索/筛选；版本与扩展版本动态展示 | `GET /api/rules` | 无 HTTP 契约变化；补全前端类型生成 |
| FE-03 | P0 | 优先复核文件与聚合命中次数未展示 | 优先复核文件列表、点击定位、每条发现的命中次数 | `summary.top_blockers`、`Finding.count` | 不需要 |
| FE-04 | P0 | 报告缺少复现所需的部分元数据 | 报告详情折叠区、规则摘要/扩展版本/分析配置、扫描 ID 与完整提交复制 | `ScanReport` | 不需要 |
| FE-05 | P0 | 验证说明只有 `inspect`，用户不容易理解环境检查与项目验证的差别 | `inspect`/`run` 两种流程说明、项目命令模板提示、验证结论范围说明 | runner、验证包、现有上传接口 | 不需要 |
| FE-06 | P1 | 发现较多时只能按级别筛选 | 分类、规则、文件筛选和文本搜索；迁移清单与发现互相定位 | `findings[]`、`migration_checklist[]` | 不需要 |
| FE-07 | P1 | 已支持按 URL 恢复，但没有显式打开/分享入口；任务身份信息较少 | 按扫描 ID 打开、复制报告链接、任务详情、预填同仓库新扫描 | `GET /api/scans/{id}`、现有 `?scan=` | 不需要 |
| FE-08 | P1 | 服务版本不展示，已打开报告没有主动刷新验证状态的操作，徽章只有链接 | 服务信息、刷新报告、徽章预览与嵌入代码复制 | `/api/health`、报告查询、`badge.svg` | 不需要 |
| FE-09 | P1 | 本地目录扫描、批量 CLI 在界面里不可发现 | “命令行使用”说明，提供真实命令与输入边界 | 已有 CLI、README | 仅说明无需改后端；网页执行另议 |

后端依据：[扫描路由](../src/mxready/api/scans.py)、[规则路由](../src/mxready/api/rules.py)、[领域模型](../src/mxready/models.py)、[规则加载器](../src/mxready/scanning/rule_loader.py)、[规则集清单](../src/mxready/resources/rules/v1/manifest.yml)、[MCP 服务](../src/mxready/mcp/server.py)。

注意：资源目录名 `rules/v1/`、报告 `schema_version: "1.0"`、规则集 `ruleset_version: "4"` 是不同概念。页头应读取接口的 `version`，不能从目录名或 schema 版本推导规则集版本。

## 4. MCP 必须在前端中明确体现（FE-01）

### 4.1 页面入口和作用

侧栏新增 **“MCP 接入”**，与“源码体检”“规则库”并列；首页增加简短入口“让编码 Agent 使用 MXReady”，报告页增加“交给 Agent 继续分析”。移动端也必须能找到这些入口。

MCP 首次出现时解释为 **模型上下文协议（Model Context Protocol）**：让支持该协议的编码 Agent 调用 MXReady，取得有规则、文件、行号和证据的迁移分析结果。

接入页应包含以下内容：

| 区域 | 用户能看到和执行的操作 |
| --- | --- |
| 能力介绍 | 支持扫描公开仓库、读取报告、列出规则和解释规则；说明静态结果与真机结果分开 |
| 安装步骤 | Python 3.11+、Git、独立环境、可选 `mcp` 依赖；复制安装命令 |
| 客户端配置 | Python 可执行文件绝对路径、数据目录等配置项；生成、复制 stdio 配置示例 |
| 工具目录 | 展示 5 个工具、参数、默认值和调用示例 |
| 报告交接 | 复制当前 `scan_id`、提交、报告地址及 `get_report` 参数；复制单条 `explain_rule` 参数 |
| 排查说明 | 解释依赖未安装、Python 路径不对、数据目录不一致、报告尚未完成与结果截断 |

### 4.2 必须准确展示的工具

| 工具 | 已实现参数及默认值 | 前端应解释的行为 |
| --- | --- | --- |
| `scan_repository` | 必填 `repo_url`；`ref=null`；`timeout_seconds=300`；`max_findings=20` | 扫描公开仓库并等待结果；超时限制为 30–1800 秒，返回发现数限制为 1–500 |
| `get_report` | 必填 `scan_id`；`max_findings=50`；可选 `cursor`、`severity`、`file` | 读取同一数据库里已完成的报告，返回发现数限制为 1–500；级别与文件在服务端过滤，`cursor` 只能续用同一扫描的同一次查询 |
| `get_scan` | 必填 `scan_id` | 等待超时后继续读取任务状态或失败原因，不会新建扫描 |
| `list_rules` | `category=null`；`severity=null` | 分类和级别可选，过滤不区分大小写；级别为 `blocker`/`warning`/`info` |
| `explain_rule` | 必填 `rule_id` | 精确匹配规则 ID，返回规则依据、建议、适用文件和参考资料 |

表中记录 2026-11-02 的 5 个工具。第 3 节和第 11 节记录初版的 4 个工具，后续增加的
`get_scan` 和 `get_report` 分页见第 12 节。现行的 8 个默认工具和可选的工作区扫描见
[MCP 工具说明](../mcp/README.md#工具与示例)。

`scan_repository` 和 `get_report` 的发现按严重级别、路径、起始行排序，返回 `returned_findings`、`total_findings`、`findings_truncated`。接入说明必须提醒：Agent 收到的默认结果可能只是部分发现，不能把返回条数当作完整报告总数。

扫描等待超时会返回 `SCAN_TIMEOUT` 和扫描 ID，不代表服务端任务已被取消。后续可用扫描 ID 再查报告；未完成时会返回 `SCAN_NOT_COMPLETED`。

### 4.3 安装与配置示例

源码安装示例必须标注“在源码根目录、已激活目标 Python 环境后执行”：

```bash
python -m pip install -e ".[mcp]"
```

客户端启动命令展示 `mxready-mcp`，同时提供更明确的等价方式：**目标 Python 的绝对路径**配合参数 `-m mxready.mcp.server`，避免客户端找错 Python 环境。

以下是拟在页面生成的 Windows 示例，只适用于采用 `mcpServers` 格式的客户端；路径须由用户填写，其他客户端按其实际配置格式转换：

```json
{
  "mcpServers": {
    "mxready": {
      "command": "C:\\path\\to\\python-env\\Scripts\\python.exe",
      "args": ["-m", "mxready.mcp.server"],
      "env": {
        "MXREADY_DATA_DIR": "C:\\path\\to\\mxready-data",
        "MXREADY_TEMP_DIR": "C:\\path\\to\\mxready-data\\tmp"
      }
    }
  }
}
```

页面还应提供 Linux/macOS 路径示例。配置必须用结构化对象和 `JSON.stringify` 生成，正确处理空格、引号和 Windows 反斜杠。复制成功与失败均显示反馈；剪贴板不可用时保留可手动选中的文本。网页不替用户执行安装命令或修改客户端配置文件。

### 4.4 Web 与 MCP 的数据衔接

MCP 自己使用 `Settings.from_env()` 初始化扫描服务和 SQLite，不是对当前网页 HTTP 服务的远程转发。要互相读取报告，Web 与 MCP 必须运行在能访问**同一个本地 SQLite 数据目录**的环境，并使用一致的规则与相关配置。

尤其要提示：`mxready-serve` 默认选择系统用户数据目录，而 MCP 默认读取工作目录下的 `data/`。二者未显式统一时，即使都能启动，也可能查不到对方的扫描 ID。配置界面不能根据浏览器 URL 猜测后端磁盘路径，须让用户填写实际目录；远程部署时，本机 MCP 不能靠填写远程目录字符串共享数据库。

报告页“交给 Agent”复制的内容应带上扫描 ID、完整提交、Web 报告链接、规则/工具版本，并附以下调用参数示例。下面是**工具名与参数说明**，不是可直接发送给所有客户端的 MCP 协议报文：

```json
{
  "tool": "get_report",
  "arguments": {
    "scan_id": "00000000-0000-0000-0000-000000000001",
    "max_findings": 50
  }
}
```

实际复制时替换为当前报告 ID。未共享数据目录时，提示 Agent 使用 `scan_repository` 对同一仓库的**完整提交**重新扫描，避免默认分支变化导致分析对象不同。

### 4.5 目前不能显示的状态

现有实现采用 stdio，未提供 MCP HTTP/SSE 路由、安装状态接口或客户端连接状态接口。因此基础版前端应显示“stdio 接入方式”和配置说明，不能显示未经检测的“已连接”“MCP 已安装”或“一键远程连接成功”。

`/api/health` 只能说明 Web 服务健康，不能证明 MCP 依赖已安装或客户端已连接。若以后需要真实探测，必须增加有明确检测范围的后端契约；“依赖已安装”和“客户端已连接”仍须区分。

依据：[server.py](../src/mxready/mcp/server.py)、[Settings](../src/mxready/config.py)、[Web 启动器](../src/mxready/cli/serve.py)、[可选依赖与命令入口](../pyproject.toml)、[MCP 回归用例](../tests/backend/test_mcp_server.py)。

## 5. 规则库与动态版本（FE-02）

新增“规则库”页面，复用 `GET /api/rules` 的完整返回值，不需要新增规则查询 HTTP 接口。

- 页头显示接口的 `version`、实际规则数，以及存在时的 `extra_version`。加载失败时显示未知/重试状态，不回退到写死的 v1。
- 规则列表展示 ID、标题、分类、默认严重级别、规则版本；支持标题/ID 搜索、分类与级别筛选。
- 详情展示 `message`、`recommendation`、`file_globs`、`references`、`confidence` 和可选 `updated`。匹配模式 `patterns` 放在技术详情中。
- `confidence` 用“有资料依据 / 需人工复核”等文字解释，不能转换成准确率或兼容率。
- 报告发现中的规则 ID 可进入规则详情，并支持复制 `explain_rule` 参数。

需要区分**当前规则库**与**历史报告**：规则库的默认级别不一定等于报告发现的最终级别。路径上下文、文档字符串和工具链画像可能影响结果；当前规则版本也可能已经变化。报告继续以自身的 `severity`、`rule_version`、消息和证据为准，不能用最新规则覆盖历史结论；版本不一致时明确提示。

当前 `frontend/src/api/types.ts` 把 `RuleCatalog.rules` 缩减为 `{ id }[]`，且缺少 `extra_version`。实施时建议将 `RuleCatalog` 加入 [契约生成脚本](../scripts/generate_contracts.py) 的 TypeScript 模型集合，连同 `RuleDefinition`/`RulePattern` 一起生成，移除重复手写的最小类型。此项不改变 HTTP 响应结构。

## 6. 报告缺失信息与关联操作（FE-03、FE-04、FE-06）

### 6.1 优先复核文件

报告摘要后新增“优先复核文件”，按后端 `summary.top_blockers` 的顺序展示；点击文件可筛选或定位该文件的发现。

该字段优先选有阻塞项的文件，没有阻塞项时会回退到有警告的文件，因此页面不能固定命名为“阻塞文件”。空列表显示“暂无优先复核文件”。

### 6.2 发现卡与检索

补充 `category`、`rule_version`、`count`。当 `count > 1` 时显示“同规则在此文件聚合命中 N 次”。`summary` 的数量表示聚合后的发现条数，不能与命中次数总和混用。

聚合发现只保留一段证据，起止行覆盖合并后的范围；没有逐次命中列表。不要把这个范围渲染为连续每行都命中，也不要承诺点击次数可以展开全部匹配代码。

P1 增加按分类、规则、文件筛选，以及针对标题、规则 ID、路径、消息的文本搜索。所有筛选可组合、可清除，展示“当前结果数 / 全部发现数”；保留现有严重级别筛选的可访问性和键盘操作。

### 6.3 报告元数据

新增“报告详情”折叠区：

| 字段 | 展示要求 |
| --- | --- |
| `scan_id`、`schema_version` | 完整值；扫描 ID 可复制，用于打开报告和 MCP 查询 |
| `repository.commit` | 完整 40 位提交可见、可复制；保留仓库外链 |
| `ruleset_digest` | 完整 SHA-256，可复制；旧报告为 null 时显示“未记录” |
| `extra_ruleset_version` | 有值显示，无值显示“无扩展规则版本记录” |
| `analysis_config` | 展示后端实际记录的参数；旧报告为空时显示“未记录分析配置” |
| `analysis_config.prefilter` | 保留 `on`/`off`/`unavailable` 的区别；技术解释置于详情中 |

元数据是对已生成报告的说明，不添加让用户在报告页修改扫描器配置的假设置项。

### 6.4 迁移清单

保留现有动作和受影响文件，补充 `rule_id`、关联发现入口及 `completed` 的只读状态。文件较多时可折叠，不能截断后无法查看。

后端当前生成清单时默认 `completed=false`，没有完成状态更新接口。基础版只读展示，不加可勾选且声称已保存的复选框；完成状态也不能改变静态或真机结论。

依据：[模型与汇总逻辑](../src/mxready/models.py)、[聚合和清单生成](../src/mxready/scanning/analyzer.py)、[路径上下文](../src/mxready/scanning/path_context.py)、[规则说明](rules.md)。

## 7. 验证、任务与其他能力（FE-05、FE-07～FE-09）

### 7.1 真机验证说明

验证区已有上传下载，本轮补充操作说明和结论范围：

- `inspect`：只运行清单中的固定环境检查，不运行项目命令。
- `run`：用于已人工补充 `project_commands` 的清单；项目命令必须经过审阅，并在 runner 中精确输入 `yes` 才执行。
- 默认下载包的 `project_commands` 为空，`project-commands.example.json` 只是模板，用户需要按项目实际情况修改。
- “已验证”代表上传结果满足后端校验，绑定同一提交且未过期；不能写成完整项目功能、性能或迁移认证。

两种命令都提供可复制文本，但网页不运行 runner。继续保留上传前脱敏检查、1 MiB 上限、JSON 请求体、错误码、上传中禁用和成功后更新报告。

当前 API 只返回 `verification_status`，无法据此判断某次验证究竟执行了哪些项目命令，也无法展示实际验证时间、设备详情或失败日志；这些属于后续接口扩展。

### 7.2 打开任务、分享与重新扫描

新增“打开已有扫描”输入框，校验 UUID 后复用当前恢复逻辑；报告页提供“复制报告链接”和“同仓库重新扫描”，后者预填仓库与完整提交，由用户显式提交新任务。

进度/任务详情补充 `id`、`requested_ref`、`resolved_commit`、`created_at`、`updated_at`；尚未解析提交时明确显示等待解析。失败页保留任务身份和错误码，支持复制诊断信息。

读取失败后的“继续查看”仍是重新读取原任务；`SCAN_INTERRUPTED` 应提示创建新扫描，不能写成“恢复执行”或“自动重放”。离开页面、导航切换和中止浏览器请求均不代表取消后端任务。

新增规则库/MCP 导航时要保留扫描状态。可使用 `?page=rules`、`?page=mcp` 与现有 `?scan=` 组合，返回源码体检后继续查看原任务；导航不得隐式重新提交扫描，也不能无意清除原扫描 ID。

### 7.3 服务、刷新与徽章

使用 `GET /api/health` 展示当前 Web 服务版本与请求状态，和历史报告记录的 `tool_version` 分开。加载失败可以重试，不阻止新建体检页面使用，也不充当 MCP 健康检测。

报告页增加“刷新报告”按钮，重新调用 `getReport`，获得后端按当前时间推导的验证状态。前端不根据静态扫描时间计算验证到期时间。

徽章工具补充 SVG 预览、复制图片地址和 Markdown 嵌入代码。地址使用当前部署的真实来源和扫描 ID；提示外部 README 展示要求该地址可被访问，本机 `localhost` 地址不能用于公开展示。通过图片元素展示现有 SVG，不把响应注入为 HTML。

### 7.4 命令行使用说明

提供本地目录扫描和批量评估的介绍、现有 README 中的实际命令，并明确：

- Web 输入仍是单个公开仓库 URL；本地目录由 `mxready-scan` 在用户主机读取。
- 多个公开仓库由 `mxready-scan-batch` 处理，输出逐仓报告和批量汇总。
- CLI 写出的本地报告文件不会仅因存在于磁盘而自动出现在 Web 数据库中。
- 这里提供使用说明和复制操作，不提供源码 ZIP 上传、读取浏览器本地目录或 Web 批量执行的虚假入口。

依据：[runner 指南](runner.md)、[验证包生成](../src/mxready/verification/bundle.py)、[扫描服务](../src/mxready/services/scans.py)、[服务健康接口](../src/mxready/app.py)、[本地扫描 CLI](../src/mxready/cli/scan_repository.py)、[批量 CLI](../src/mxready/cli/scan_batch.py)。

## 8. 需要后端扩展的能力

以下能力有使用价值，但当前不能作为“后端已提供接口、前端只是没显示”来实施：

| 能力 | 当前实际情况 | 若实施需增加什么 |
| --- | --- | --- |
| MCP 安装/连接检测 | 没有公开探测接口，stdio 客户端位于其他进程 | 明确检测对象的能力信息 API；Web 依赖检测不能冒充客户端握手结果 |
| 服务端取消任务、远程执行 MCP | 网页批量扫描复用 `POST /api/scans` 准入限制，前端只能中止轮询；没有取消路由，也没有供客户端远程调用的 MCP 执行入口 | 分别设计取消语义、任务状态、访问控制及协议边界，不能用前端按钮替代 |

原表中的「服务端扫描历史、分页」「真机验证详情与实际时间和剩余有效期」「多次验证历史」「勾选并保存迁移清单」已在 2026-11-02 交付，对应 `GET /api/scans`、`GET /api/scans/{scan_id}/verification-runs`、`GET /api/scans/{scan_id}/verification-runs/{run_id}`、`PATCH /api/scans/{scan_id}/checklist/{rule_id}`，见第 12 节与 [API 手册](api.md)。这些记录仍只共享同一部署的数据，没有账号隔离。

本轮不引入私有仓库、账号系统、自动修改源码、云 GPU 调度或百分比兼容分数。Web 服务继续只做静态分析，runner 保持用户主机执行、命令白名单、`shell=False`、人工确认、超时、脱敏和输出限制。

## 9. 实施文件和顺序

建议按下列顺序推进，每一步先添加可失败的回归用例，再实现功能：

1. **公共外壳与规则契约**：扩展导航，保留 `useScan` 状态；将 `RuleCatalog` 纳入类型生成，修正动态版本。
2. **MCP 接入中心**：完成独立入口、安装/config 复制、工具说明和报告交接，优先满足 MCP 可发现、可使用的要求。
3. **P0 报告与验证补全**：优先文件、命中次数、元数据、规则关联、`inspect`/`run` 说明。
4. **P1 使用体验**：组合检索、按 ID 打开、任务详情、分享、刷新、服务信息、徽章和 CLI 使用说明。
5. **后端扩展另开工作项**：有真实接口、契约和相应测试后，再增加历史、验证详情等页面。

建议改动位置如下；新组件名是建议，不代表已经存在：

| 文件/组件 | 工作内容 |
| --- | --- |
| `frontend/src/App.tsx`、`hooks/useScan.ts` | 公共导航、页面恢复、保留扫描上下文、服务/规则信息 |
| 新增 `components/McpIntegration.tsx` | MCP 接入说明、配置生成、工具目录、排查帮助 |
| 新增 `components/RuleCatalogView.tsx` | 完整规则库、检索与详情 |
| 新增可复用复制组件/方法 | 复制反馈、失败回退、报告/提交/参数复用 |
| `components/ReportView.tsx`、`FindingCard.tsx` | 补字段、关联、筛选、分享、刷新及 MCP 交接 |
| `components/ScanProgress.tsx`、`VerificationPanel.tsx` | 任务元信息、验证说明、范围提示 |
| `api/client.ts`、`api/types.ts`、`api/generated.ts` | 健康查询、完整规则类型；生成文件通过脚本更新 |
| `scripts/generate_contracts.py` | 将规则模型加入 TypeScript 契约生成 |
| `frontend/src/styles.css` 及对应测试 | 沿用现有样式，补移动端、键盘、焦点和错误状态 |

## 10. 验收要求

| 范围 | 必须验证的结果 |
| --- | --- |
| MCP | 首页、导航和报告均可找到入口；4 个工具名/默认值与后端一致；复制内容可解析；不伪造安装或连接状态 |
| MCP 数据衔接 | 配置明确实际 Python 与数据目录；分别覆盖共享目录能读报告、不共享目录查不到报告的说明/交互 |
| 规则 | 页头跟随接口版本；规则搜索/筛选/详情可用；扩展版本、空状态、加载失败和历史版本差异正确展示 |
| 报告 | 聚合次数不改变发现总数；优先文件包含警告回退场景；缺少摘要/配置的旧报告可正常阅读 |
| 生命周期 | 切换 MCP/规则库后原扫描可继续查看；刷新、浏览器返回、读取重试均不重复创建任务；中断任务要求新扫描 |
| 验证 | `inspect` 与 `run` 区别清楚；不把环境检查当项目认证；刷新状态由后端决定；上传边界与错误仍可用 |
| 可访问性/响应式 | 新导航、筛选、复制有可访问名称和键盘操作；焦点可见；移动端不发生整页横向溢出 |
| 安全 | 证据、日志和配置作为文本处理；复制不执行命令；不增加 Web 执行仓库代码的路径 |

实施后至少运行前端 `npm test`、`npm run typecheck`、`npm run build`。改动契约生成时运行 `python scripts/generate_contracts.py --check` 及相关 Python 回归；如新增后端接口或持久化，再执行相应后端质量门。MCP 真实握手与 Web/共享数据库联动需单独留存实际执行结果，不能由页面截图或 mock 测试替代。

最初方案基于源码和既有测试的静态阅读。随后实施已完成下述验证；未覆盖的验收范围仍须单独取得执行证据。

## 11. 第一轮实施结果与实际验证（2026-11-01）

### 已交付

| 编号 | 实际交付 |
| --- | --- |
| FE-01 | 首页、侧栏、报告中的 MCP 入口；stdio 接入中心；Windows/Linux/macOS 路径示例及可编辑配置；四工具参数、报告交接、失败排查和手动复制回退 |
| FE-02 | 完整规则库及搜索/分类/级别组合筛选；资料与模式详情；历史规则版本差异提示；页头动态规则版本与扩展版本；由 Python 模型生成完整规则类型 |
| FE-03 | 优先复核文件和跳转筛选；聚合命中次数与范围说明；发现条数仍沿用后端 summary |
| FE-04 | 报告 ID、完整提交、规则摘要、扩展版本、分析配置；可复制标识；旧报告空值回退 |
| FE-05 | inspect/run 的说明及命令复制、项目命令模板引导；同提交环境验证与完整项目认证的区别 |
| FE-06 | 分类/规则/文件与文本组合检索、清除筛选、结果数、迁移清单与发现关联、清单只读状态 |
| FE-07 | 按 UUID 打开扫描、报告链接复制、固定完整提交的重新扫描预填、任务详情和诊断复制；后台扫描跨页面保持运行 |
| FE-08 | Web 服务版本与重试、报告主动刷新、刷新和上传竞态防护、徽章图片预览与 Markdown/地址复制 |
| FE-09 | 独立命令行使用页，说明本地目录和批量扫描命令、输出、退出码及与 Web 的数据范围 |

本轮复用既有 HTTP API，未新增服务端业务路由、数据库迁移或 runner 依赖。规则类型进入 `generate_contracts.py` 的生成范围，HTTP 响应结构不变。静态分析、验证上传和 runner 的执行安全边界保持原有约束。

### 自动化结果

环境：Windows、Python 3.14.0、Node.js 24.12.0；项目虚拟环境安装了声明的可选依赖 MCP 1.30.0，用于协议验证，未改变核心依赖或前端依赖清单。

| 检查 | 实际结果 |
| --- | --- |
| `cd frontend && npm test` | 10 个测试文件、61 项用例通过 |
| `cd frontend && npm run typecheck` | 通过 |
| `cd frontend && npm run build` | 通过；生成物仅位于 `frontend/dist/` |
| `python -m pytest --cov=mxready --cov=mxready_runner --cov-fail-under=80` | 493 项通过；覆盖率 89.27% |
| `python -m ruff check src scripts tests packaging` | 通过 |
| `python -m ruff format --check src scripts tests packaging` | 113 个文件通过 |
| `python -m mypy` | 60 个源文件通过 |
| `python scripts/generate_contracts.py --check` | 通过 |

新增回归覆盖配置转义、相对路径拒绝、剪贴板失败、历史规则版本、危险参考 URL、文本转义、组合筛选、旧报告元数据、刷新失败与过期请求、扫描跨页完成、扫描 ID 校验和中断任务身份保留。

首次完整测试中，wheel 构建遇到一次 Windows 临时文件重命名 `WinError 5`；该用例在新目录单独复测通过，随后完整重跑的 493 项全部通过，未为此修改打包代码。完整测试仍有既有的 TestClient 弃用提示与 SQLite 连接 ResourceWarning。

### 实际页面与 MCP 联动

- 使用生产构建和真实 FastAPI 服务，在独立的 `data/frontend-feature-check/` 数据目录中对受控源码 fixture 生成报告，未读取或修改用户已有的报告数据库。
- 在实际浏览器检查 320、390 和 1440 像素视口；已修正 MCP 长配置文本导致的网格溢出。检查过的 MCP、规则库、报告和 CLI 页面没有整页横向溢出；长代码在自身区域滚动。
- 实际验证规则组合筛选、按扫描 ID 打开、报告定位、复制链接、MCP 配置 JSON、固定提交的 Agent 交接、返回报告刷新、徽章预览，以及报告详情/运行说明的 Enter 键展开；浏览器未记录页面错误或警告。
- 使用标准 MCP 客户端通过 stdio 启动本地服务，完成初始化、工具枚举、规则查询、规则解释、报告读取和截断标记检查。`scan_repository` 调用验证了不安全仓库地址会被拒绝，没有进行新的公开仓库网络扫描。
- Web 与 MCP 共用上述数据库时能读取同一扫描 ID；另启独立数据目录时得到 `SCAN_NOT_FOUND`，与接入页说明一致。本机执行摘要保存在 `data/frontend-feature-check/mcp-smoke.json`（运行证据，不提交）。

这些结果不替代 Linux/macOS 的实际安装、发布候选完整验收、新公开仓库扫描或沐曦真机验证。跨平台安装和 GPU 结果仍按 [发布验收](release-acceptance.md) 分别留存证据。第一轮暂缓的历史列表、验证详情和可写清单已在第 12 节补充实现；MCP 连接探测和远程执行仍不在本地 stdio 展示页的能力范围内。

## 12. 后续优化与功能扩展（2026-11-02）

| 问题或缺口 | 本次实现 | 验收重点 |
| --- | --- | --- |
| 上传完成时已离开旧报告 | 中止旧请求并校验当前扫描；验证与清单分别合并 | 延迟上传不覆盖新建扫描页，刷新不覆盖写入结果 |
| MCP 等待阻塞协议线程 | 阻塞操作移到工作线程，增加 `get_scan` | 等待扫描时仍能响应规则查询；真实 stdio 初始化 |
| MCP 大报告截断 | `get_report` 支持绑定扫描/筛选的游标，级别及文件过滤，每页最多 500 条 | 超过 500 条可连续读取，非法或跨查询游标被拒绝 |
| 没有扫描历史 | 后端分页、仓库搜索、状态筛选；前端历史页打开原任务 | 参数绑定、稳定排序和空/失败状态 |
| 验证只保留当前结论 | 追加验证历史、详情、执行时间、有效期、环境指纹和检查/命令输出 | 旧库只导入最后一条，未知上传时间为 null；详情日志再次脱敏 |
| 人工整改清单只读 | 独立保存处理状态，上传结果不覆盖人工记录 | 刷新恢复；不改变静态或硬件结论 |
| 缺少报告对比 | 同仓库对比新增、移除和仍存在的发现；提示规则/配置变化 | 行号移动不误判新增，不接受跨仓库对比；证据变化按新增/移除处理 |
| 大报告渲染与筛选恢复 | 每页 50 条；按扫描 ID 保存会话内筛选 | 千条发现浏览器检查；翻页聚焦标题、移动端无整页溢出 |
| MCP 测试被可选依赖跳过 | 新增 Windows/Linux/macOS MCP CI，显式安装可选依赖 | 工具枚举、参数边界和真实 stdio 子进程握手 |
| 缺少自动浏览器验收 | Playwright 桌面/手机流程进入 CI | 扫描、导航、历史、清单、验证上传/脱敏、分页与恢复 |
| 缺少真实源码标注回归 | 三个项目的固定提交片段、人工复核标签和评估脚本 | 已标注范围的误报/漏报/级别变化；4 个片段不代表总体准确率 |
| 发布依赖解析会漂移 | ZIP 安装约束、构建来源记录及摘要 | 安装包带约束；隔离安装实际检查；wheel 直接安装仍遵循版本范围 |

新增 HTTP 路由、分页响应和数据库 v6–v9 迁移见 [API 手册](api.md) 与 [架构说明](architecture.md)。
报告 JSON 原有结构、验证上传契约和标准库 runner 保持兼容；新增字段类型已进入契约生成。
扫描历史及人工记录是同一部署共享数据，不提供账号隔离；MCP 接入页已同步五个工具与分页/超时恢复说明。

浏览器测试通过 `tests/browser/serve.py` 使用独立临时数据库和受控源码，真实执行静态扫描流程，仓库获取由 fixture 替代。
这不等于完成公网 Git 获取或新的沐曦 GPU 验证，也不替代真实旧版本样本库和跨平台安装的发布验收。

### 本次本地验收结果

环境：Windows 11 / Python 3.14.0 / Node.js 24.12.0，安装可选 MCP 依赖后执行。

| 命令/范围 | 实际结果 |
| --- | --- |
| `python -m pytest --cov=mxready --cov=mxready_runner --cov-fail-under=80` | 509 项通过，覆盖率 89.51%；含 MCP 并发、分页、安全参数与 stdio 握手 |
| `cd frontend && npm test` | 13 个文件、68 项通过 |
| `cd frontend && npm run build` | TypeScript 检查与生产构建通过 |
| `cd frontend && npm run test:e2e` | Chromium 桌面 1440×960、手机 320×720，共 4 项通过 |
| Ruff 检查/格式、mypy（默认、Windows、Linux 目标）、生成契约检查 | 通过 |
| 固定提交代码片段评估 | 4 项通过；已标注范围内无误报、漏报和级别变化 |
| UI wheel/sdist 和三平台 ZIP 构建 | 通过；生成物位于忽略目录 `dist/` |
| Windows ZIP 在线隔离安装及重启检查 | 通过；网页、资源、扫描、标准库 runner、默认用户数据目录与报告重启持久化可用 |

本地日志保存在 `data/optimization-review/`，安装证据保存在 `dist/optimization-final-evidence-online/`。
中途有一次 Windows 临时打包目录的 `WinError 5` 文件重命名失败，在新临时目录重试通过，未绕过打包步骤。
全量测试仍报告既有的 TestClient 弃用提示及两项测试 SQLite 连接资源提示；没有失败用例。
本机安装是联网执行，不能称为断网安装；Linux/macOS 安装和新的硬件验证未在本机执行。
