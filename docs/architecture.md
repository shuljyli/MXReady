# MXReady 架构与目录约定

MXReady 使用模块化单体，扫描服务只做静态分析；标准库 runner 在用户控制的主机执行审阅后的命令。

```text
src/
  mxready/
    api/             HTTP 契约、路由和请求防护
    cli/             扫描、报告、验证包、终端与 Web 启动命令入口
    mcp/             兼容原有 mxready.mcp.server 入口
    agent/           可选 BYOK 代码工作区：配置、密钥、Provider、工具与审计
    services/        扫描编排、心跳和 SQLite 队列消费者
    persistence/     SQLite 适配器、顺序迁移和租约原子操作
    repository/      URL/ref 校验、受限 Git 与归档获取
    scanning/        文件索引、事实提取、规则加载与评估
    reporting/       Markdown 与 SVG 输出
    verification/    验证结果校验与自包含 ZIP
    resources/
      rules/v1/      随 wheel/sdist 发布的默认规则
      schemas/       生成的版本化验证结果 schema
    app.py           应用组合与生命周期
    config.py        环境变量配置
    models.py        后端领域模型和对外契约
    tui/             可选 Textual 工作区（扫描与代码两套上下文）
  mxready_runner/
    contracts.py     环境检查约定，供后端和 runner 共用
    process.py       参数数组执行、采集上限与超时处理
    schema.py        标准库清单校验与结果对象
mcp/
  src/mxready_mcp/   stdio 工具与可信工作区扫描
  tests/             工作区授权、重扫和对比测试
skills/
  mxready-migration/ 可独立使用的迁移指南与案例
frontend/src/
  api/               HTTP 客户端与生成的响应类型
  hooks/             扫描状态、恢复与轮询生命周期
  components/        展示与表单组件
scripts/             开发运维入口、契约生成工具
packaging/           共享安装器与 Windows/Unix 模板
dist/                wheel/sdist、三平台安装包、独立 MCP 和 Skill ZIP（生成物，不提交）
tests/
  backend/           后端单元与接口回归
  runner/            标准库 runner 与进程边界回归
  integration/       sdist/wheel 和离开源码目录后的冒烟
  fixtures/          受控测试输入
  load/              本地 mock Git 压测
docs/                开发与部署文档
examples/            固定提交的证据与真机交接材料
```

## 依赖方向

API 和 CLI 调用应用服务或分析器；扫描器依赖领域模型，不依赖 HTTP。
应用服务负责工作流，通过 SQLite 适配器保存状态。runner 不导入 Web 包，也不依赖 Pydantic、
FastAPI 或 PyYAML。后端读取 runner 的 `contracts.py` 和包资源来构建可离线运行的 ZIP。

`mxready.agent` 是面向本地终端的可选层：`mxready.tui` 在代码工作区按需导入它，
`mxready-agent` 只包装终端启动器；`mxready.api`、`mxready.services`、`mxready.cli.serve`
与 `mxready_runner` 都不导入该包。因此未安装 `.[agent]` 时 Web、扫描 CLI 与 runner 行为不变，
安装后也不会让 Web 获得文件写入或命令执行能力。agent 的配置、密钥与审计存储在独立
`agent-dir` 中，不复用 Web 的 SQLite 数据库或扫描报告目录。

命令实现从 `scripts.*` 移入 `mxready.cli.*`，对外的 `mxready`、`mxready-agent`、
`mxready-scan`、`mxready-scan-public`、`mxready-build-bundle`、`mxready-runner` 名称保持一致。
直接导入旧 `mxready.storage` 的内部代码应改为 `mxready.persistence.sqlite`。

## 扫描任务生命周期

提交接口只在 SQLite 中创建 `queued` 记录并返回 202。每个 API 进程拥有固定数量的消费者线程，
消费者读取队列并用条件 UPDATE 原子领取任务，写入随机执行令牌和租约，随后开始受限 Git 获取。
心跳每隔租约时长的三分之一续租。阶段更新、报告写入和失败写入均校验令牌及未过期租约。

启动进程不再清空活跃任务。消费者定期把租约过期的执行标为 `SCAN_INTERRUPTED`，要求用户重新扫描；
未领取的队列任务继续执行。历史数据库中的无租约执行也按中断处理。失去租约的执行不能再覆盖状态。
正常退出会等待当前任务和心跳结束；异常退出后的临时目录可能残留，运维清理必须避开活跃任务。

这是单机、共享本地 SQLite 数据库的持久队列，没有独立进程的 CPU/内存隔离。
多个 API 进程必须使用相同本地数据库、规则与配置；不要通过网络文件系统跨主机共享 SQLite。
`MAX_CONCURRENT_SCANS` 限制排队与执行中的总准入数量，`SCAN_WORKER_THREADS` 控制每进程消费者数量。
进程内 IP 限流仍按进程计数，多进程部署应在代理层设置统一限流。

## 报告、契约与资源

验证记录保存原始执行时间，读取报告时推导当前 `verified` / `stale` 状态；不会改写历史结果。
原先下载到本地的文件不会自动变化，需要重新下载。静态状态仍与硬件验证状态分开。

SQLite 的顺序迁移 v6–v9 增加 `verification_runs`、查询索引、旧记录导入和 `checklist_progress`。
验证上传在同一事务中追加历史并更新当前报告；当前结论仍采用最后上传的一次结果。
旧库只导入仍保存的最后一条验证，未知上传时间使用 null，不根据任务更新时间猜测。
人工清单状态单独存储、读报告时合并，避免验证上传覆盖用户进度；扫描执行的令牌和租约校验保持原有约束。
清理扫描时通过外键级联删除对应历史和人工进度；升级前仍应备份数据库。

扫描历史和验证历史均由后端分页；完整报告保持现有 HTTP 契约，前端每页渲染 50 条发现并在当前浏览器会话保存筛选。
同仓库对比按规则 ID 与文件路径匹配，忽略单纯行号移动；严重级别与次数变化单独展示。CI 基线策略对同仓库且分析条件一致的报告比较新增、升级或次数增加的阻塞项。
规则摘要、版本或分析参数不同会提示对比条件变化，数量变化不等于已完成迁移。

`mcp/src/mxready_mcp/` 是独立 stdio 适配器，`src/mxready/mcp/server.py` 保留旧启动入口。
公开扫描沿用 SQLite 任务服务。本地扫描显式启用，复用 CLI 的静态分析管线和报告模型，
独立在内存中保存快照。阻塞扫描、存储读取与报告对比放到线程执行。
`skills/mxready-migration/` 是无运行时依赖的迁移说明，不导入适配器或应用。
`scripts/build_components.py` 从单一源码树选择依赖与规则，生成独立源码包，不维护第二份扫描实现。
`get_scan` 查询原任务；`get_report` 的游标绑定扫描和筛选，按级别、文件、行号和规则排序，每页最多 500 条。
请求超时或客户端取消只结束等待，不取消已入队的扫描；租约过期执行仍按中断处理，不自动重放。

报告记录完整合并规则的 SHA-256、扩展规则版本和分析参数。旧报告缺少这些可选字段时仍可读取。
`analysis_config.prefilter` 记录预过滤的实际生效状态（`on` / `off` / `unavailable`），
用于区分"配置关闭"与"内部解析接口不可用而降级"。
规则引擎限制唯一命中数，并在模式、文件和命中边界检查时间预算；时间预算不保证中断单次阻塞的正则调用。
文件索引保存行偏移，命中行号通过二分定位。
正则规则先经必需字面量预过滤，只对可能命中的候选文件执行完整正则；预过滤不可用时整条规则退化为
全量扫描，结论不变。

修改模型后运行 `make contracts` 或 `.\scripts\make.ps1 contracts`，同步生成 TypeScript 响应类型和
验证结果 JSON Schema；CI 执行 `python scripts/generate_contracts.py --check`。
JSON Schema 描述结构约束，状态一致性、提交绑定、必需硬件检查和有效期仍由后端语义校验负责。

默认规则与 schema 通过包资源读取，工作目录不影响默认规则选择。显式设置 `MXREADY_RULES_DIR`
仍可覆盖默认目录。发布脚本在临时源码树中将网页合入 `mxready.resources/frontend/`，
发布 wheel 默认读取包内网页；源码开发默认使用 `frontend/dist/`，缺失时为 API-only 模式。
`MXREADY_FRONTEND_DIR` 可覆盖两种默认路径。构建流程不把网页复制进受版本管理的 `src/`。

`mxready-serve` 负责安装后的启动参数和各系统的用户数据目录，复用现有 `create_app`；
开发和服务器直接使用 uvicorn 时保留原有工作目录相对路径约定。安装模板不包含业务逻辑，
构建编排保留在 `scripts/`。安装与发布约定见 [安装方案](installation.md)。

人工复核使用 `finding_reviews` 追加表，按 scan/rule/path 索引并分页；新迁移在既有
checklist 表之后执行，删除扫描时级联删除。复核状态与 ScanReport 的机器结论分开保存。
复核分页在同一个 SQLite 读事务中获取总数和记录，避免并发追加造成页内数量与总数不一致。
Web 批量是现有单项扫描 API 的受限客户端编排，批次索引保存在标签页会话中；
服务器扫描历史始终是任务记录来源。详细契约和失败处理见 `docs/report-workflow.md`。
