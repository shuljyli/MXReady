# MXReady Skills

下载 `mxready-skills.zip` 并解压，或直接复制本目录中的 [mxready-migration](mxready-migration/SKILL.md) 整个文件夹。保留 `SKILL.md`、`agents/`、`references/` 的相对位置。放入宿主的技能目录，例如 Codex 的 `~/.codex/skills/mxready-migration/`。

使用示例

> 请用 $mxready-migration 检查这个 PyTorch CUDA 扩展迁移到沐曦 MXMACA 的风险，先列依据和复核步骤，暂不修改代码。

仅有 Skill 时可以人工审查源码或已有报告，不依赖 Python、MCP 或 MXReady 的 Web 服务。若宿主已接入 [MXReady MCP](../mcp/README.md)，可以进一步取得扫描证据、迁移计划并对比重扫结果。授权修改和执行测试仍由宿主管理。

贡献迁移经验时请附上来源、适用版本和可复核案例，明确哪些操作已经在目标设备验证。新增参考文件时请同步更新技能入口和独立包清单。
