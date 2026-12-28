# 远程验证 runner

MXReady Web 服务不接触 GPU，也不执行被扫描项目。它生成一个自包含 ZIP，供用户下载到自己控制的沐曦服务器上审阅和运行。

## ZIP 内容

```text
mxready.yml
SECURITY.md
project-commands.example.json
mxready_runner/
schemas/verification-result-v1.json
```

`mxready.yml` 使用 JSON 语法，因此既是合法 YAML，也能由 Python 标准库 `json` 读取。它固定包含扫描 ID、仓库 URL、40 位提交、runner 版本、环境检查和可选项目命令。`project-commands.example.json` 是项目命令的参考模板，默认清单不含项目命令；需要项目验证时，把模板中的占位内容替换为实际 smoke 命令后填入 `mxready.yml` 的 `project_commands`（见 [examples/verification/README.md](../examples/verification/README.md) 第 5 步）。

runner 的代码只依赖标准库，并已避免 3.11 专用 API，可直接在 Python 3.10 解释器运行；发布 wheel 的 `requires-python` 仍随宿主服务保留为 3.11+。它不依赖 PyYAML、Pydantic 或其他第三方包。

## `inspect` 与 `run`

解压后先阅读 `SECURITY.md` 和 `mxready.yml`，再执行环境检查：

```bash
python -m mxready_runner inspect \
  --manifest mxready.yml \
  --output result.json
```

`inspect` 只运行清单里的固定环境检查，不运行 `project_commands`。当前生成包检查：

- `uname -a`
- `python --version`
- `mx-smi --version`
- `mx-smi`
- PyTorch 版本、`torch.cuda.is_available()`、设备数量与首设备名称

所有配置的环境检查都会运行并写入结果；任意一项 `failed` 或 `unavailable` 都会使最终状态为 `failed`。PyTorch 检查只有在 `torch.cuda.is_available()` 为真且至少发现一个设备时才通过。`pytorch-device` 会额外输出首设备名称，用于与 `mx-smi` 输出的 GPU 型号人工交叉核对：确认 `torch.cuda` 指向的是同一块沐曦设备，而不是混卡环境中的其他设备或误装的 NVIDIA 版 PyTorch。

如清单经过人工补充并包含项目命令，可使用：

```bash
python -m mxready_runner run \
  --repo-dir /path/to/checkout \
  --manifest mxready.yml \
  --output result.json
```

`run` 会先列出项目命令，只有交互输入精确的 `yes` 才会执行。Web 生成的 MVP 清单默认不包含项目命令，因此成功结果证明的是相同提交所对应验证包的沐曦环境检查，不是完整项目功能或性能认证。

## 命令安全

清单只接受参数数组，不接受 shell 字符串。runner 会拒绝：

- 空命令；
- `sudo`；
- 常见包管理器或安装命令；
- 把重定向/管道/控制符作为可执行程序；
- 小于 1 秒或大于 600 秒的超时；
- 含控制字符或超长参数的命令。

执行使用 `subprocess.run(..., shell=False)`、逐命令超时和捕获输出。runner 不提升权限、不安装软件、不更改 GPU 驱动，也不主动联网或上传结果。

## `result.json`

结果契约为 `schema_version: "1.0"`，包含：

- 扫描 ID 与仓库提交；
- runner 版本；
- 环境指纹；
- 每项环境检查和项目命令的状态、返回码、耗时、stdout/stderr；
- UTC 开始/结束时间；
- `passed`、`failed` 或 `cancelled` 总状态。

每个 stdout/stderr 最多 16 KiB。输出会对常见 `TOKEN`、`PASSWORD`、`SECRET`、`KEY`、`AUTHORIZATION` 赋值及主目录用户名做脱敏，但自动脱敏不可能覆盖所有敏感格式。

## 构建产物来源（可选）

在可控主机上，保留实际参与构建的补丁和 wheel，并在构建时记录两者的 SHA-256。
把下面的结构保存为独立的 `build-evidence.json`，将占位的提交和摘要换成实测值。
`upstream_commit` 必须与本次扫描、验证清单和干净 checkout 的 40 位提交相同。
`command_id` 对应 `project_commands` 中要观测的一条命令。
`distribution` 使用小写连字符分隔的安装包名，`wheel_member` 是 wheel 根目录内的文件名。
对于二进制扩展，选择实际测试的扩展子模块与其 `.so` 或 `.pyd` 文件。
若构建使用了带迁移改动的独立提交，`upstream_commit` 填写扫描和验证使用的实际提交。
原始上游提交、构建命令、日志摘要和环境版本另存于构建记录。

```json
{
  "schema_version": "1.0",
  "upstream_commit": "<40 位提交>",
  "command_id": "smoke",
  "module": "example_extension",
  "distribution": "example-extension",
  "wheel_member": "example_extension/__init__.py",
  "patch_sha256": "<64 位小写十六进制>",
  "wheel_sha256": "<64 位小写十六进制>"
}
```

在用于验证的 Python 环境中，通过其包管理器手动安装具体的本地 wheel，保留安装生成的
`direct_url.json` 归档摘要。例如，使用 pip 安装时可在文件 URL 附上实测的 SHA-256。
仅传普通文件路径的安装可能缺少归档摘要。

```bash
python -m pip install --no-deps 'file:///absolute/path/to/example_extension-1.0-py3-none-any.whl#sha256=<64 位小写十六进制>'
```

确保审核后的 smoke 命令使用这个已准备好的 Python 环境。在该命令的 Python
进程内，使用目标模块完成断言后调用探针。解压 ZIP 的场景可按以下方式载入辅助文件，
已安装 MXReady 时也可以直接从 `mxready_runner.evidence` 导入 `emit_wheel_origin`。

```python
from runpy import run_path

# 此处执行已审阅的断言，使用本次实际要观测的模块。
emit_wheel_origin = run_path("/path/to/bundle/mxready_runner/evidence.py")["emit_wheel_origin"]
emit_wheel_origin("example_extension", "example-extension", "example_extension/__init__.py")
```

```bash
python -m mxready_runner run --manifest mxready.yml --repo-dir /path/to/checkout \
  --build-evidence build-evidence.json --patch migration.patch --wheel /path/to/built.whl \
  --output result.json
```

runner 经批准并确认 checkout 后，只读取显式传入的本地证据文件。补丁上限为 16 MiB，
wheel 上限为 512 MiB，单个模块文件上限为 256 MiB。它散列 wheel 内的指定条目，无需解压该文件，
并从成功命令的有界输出收集一次探针观测。探针使用这一进程中已导入模块的文件位置，
检查安装包的文件记录和归档摘要，不另行导入目标模块。新增证据只保存模块名、
wheel 内相对文件名、来源分类和摘要，省略本机绝对路径和安装 URL。

上传后在「验证详情与历史」中打开相应记录。出现冲突时会显示来源或摘要不匹配。
缺少可比对文件、模块探针、安装摘要或唯一对应的安装包时，结果为无法比对。
没有该扩展的结果显示未采集构建产物来源。摘要一致限于上传记录中的指定文件和安装元数据。
这项比对无法证明补丁曾参与构建、还原完整构建过程、认证供应链或证明所有依赖的来源。
硬件状态与 runner 退出码继续取决于原有环境检查和命令结果。

## 上传前检查

1. 确认 `scan_id` 和 `repository_commit` 对应当前报告；
2. 人工打开 `result.json`，删除或遮盖仍可能敏感的信息；
3. 确认文件不超过 1 MiB；
4. 通过报告页上传 `.json` 文件。

服务端会严格拒绝未知字段、错误类型、重复 ID、矛盾状态、不同提交、不同扫描 ID 和过大的文件。只有 `mx-smi` 与 `pytorch-device` 两项都通过的成功结果才能标记为 `verified`；成功结果超过 30 天会标记为 `stale`。

## 常见退出码

| 命令结果 | 退出码 |
| --- | ---: |
| 全部通过 | 0 |
| 有命令失败 | 1 |
| 用户取消或清单/文件错误 | 2 |

一个固定到真实公开提交、已完成真机验证并随仓库提交脱敏结果的完整示例见 [`examples/verification/README.md`](../examples/verification/README.md)。

项目命令执行前后核对实际 Git HEAD 和干净工作区；验证包及结果放在仓库外。详见[报告工作流](report-workflow.md)。
