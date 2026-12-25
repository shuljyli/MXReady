# MXReady MCP

为编码助手提供 PyTorch CUDA 扩展迁移到沐曦 MXMACA 的静态证据。可单独运行，无需网页服务、内置 Agent 或 Skill。

## 安装源码包

准备 Python 3.11+ 和 Git。在新的虚拟环境中安装 `mxready-mcp.zip`，也可以将压缩包解压后在其中的 `mxready-mcp/` 执行 `python -m pip install .`。

```bash
python -m pip install ./mxready-mcp.zip
mxready-mcp --version
```

源码包包含本服务和同版本的核心扫描模块，需要 pip 安装第三方依赖。独立包与完整应用共用模块名，请分开安装。
完整仓库的 `mcp/` 只维护适配器。从仓库根目录运行 `python scripts/build_components.py` 生成 `dist/mxready-mcp.zip`，或执行 `python -m pip install -e ".[mcp]"` 开发完整应用。不要单独拷走适配器当作完整发行包。

## 客户端接入

在支持此格式的客户端中替换 Python 解释器和数据目录为本机绝对路径。Windows 可用虚拟环境下的 `Scripts/python.exe`。只使用 stdio，协议使用 stdout，诊断日志写 stderr。

```json
{
  "mcpServers": {
    "mxready": {
      "command": "/absolute/venv/bin/python",
      "args": ["-I", "-m", "mxready.mcp.server"],
      "env": {
        "MXREADY_DATA_DIR": "/absolute/data",
        "MXREADY_TEMP_DIR": "/absolute/data/tmp"
      }
    }
  }
}
```

若要检查**可信本地仓库**，在 args 末尾追加 `"--workspace", "/absolute/project"`，重启服务。
要求 Git 根目录有 HEAD 和指向 GitHub 或 Gitee 的 origin。请把数据目录放在仓库外。
客户端能获得工作区的文件路径和命中片段，可能继续发给模型。静态扫描会纳入符合索引规则的未提交文件，先确认允许共享这些内容。
默认没有本地扫描工具，模型不能指定目录。服务不提供写文件、应用补丁或运行项目命令的工具。

## 工具与示例

| 工具 | 输入与返回 |
| --- | --- |
| `scan_repository` | 公开仓库 `repo_url`，可选 `ref`、`timeout_seconds`、`max_findings`。记录返回的提交和扫描 ID |
| `get_scan` | 公开任务超时后用 `scan_id` 查询原任务，不重复提交 |
| `get_report` | `scan_id`，支持 `severity`、`file`、`max_findings` 和 `cursor`。分页时保持同一筛选条件 |
| `list_rules` / `explain_rule` | 按类别或级别查询规则，按 `rule_id` 查询原理、建议和引用 |
| `get_finding_detail` | `scan_id`、原报告 `number` 和 `page`，每页十次命中、五条引用 |
| `get_migration_plan` | `scan_id`、`page`，每页五项任务，含建议、验收步骤和最多三个示例位置 |
| `compare_reports` | `baseline_id`、`current_id`、`group`、`page`，每页八项。组别为 changes、added、removed、retained 或 blockers |
| `scan_workspace` | 可选 `max_findings`。仅明确启用时可用，本进程在内存中保留最近四次本地扫描，每份报告上限 20 MiB |

页码从 1 开始。计划和对比可选 `language` 为 zh 或 en。报告的 `number` 与列表排序、筛选和任务排名无关。
本地扫描同步返回，直接用 ID 查看详情、计划和对比。进程重启后需要重扫，本地报告不会写入 Web 数据库。公开任务与 Web 共享时须共用本地数据目录。目录应只包含允许该客户端读取的报告。

例如，启用本地扫描后，让助手调用 `scan_workspace`，将结果的 `scan_id` 交给 `get_migration_plan`，选取第一项的 `locations[0].number` 查询证据。授权修改后再次扫描，用前后两个 ID 对比。分析条件不同或未知时 `new_blockers` 为 null。消失项可能源自文件改名或范围变化。静态结果无法证明硬件兼容。

## 开发验收

在独立源码包中安装后可执行 `python -m pip install pytest` 和 `python -m pytest tests`。测试使用临时 Git 仓库，通过真实 stdio 会话完成扫描、改动和重扫，无需模型密钥。
