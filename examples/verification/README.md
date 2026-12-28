# MetaX 真机验证交接

本目录提供 `pytorch/extension-cpp` 的远程验证交接脚本与只读辅助工具。验证 ZIP 不随仓库提交，需按项目 README 的 `mxready-build-bundle` 命令在本地生成。脱敏后的真机结果已随仓库提交为 `metax-verification-redacted.json`；新的结果只有在授权的沐曦服务器上运行、人工脱敏并核对提交后，才应新增或覆盖。

[FlashAttention → PyTorch SDPA 数值对照](flash-attention-sdpa/README.md)提供一个等长因果注意力算例，
可离线生成参考值，也可在明确选定的设备上比较 SDPA 输出。

## 1. 核对环境

请向服务器提供方确认：

- GPU 型号；
- 驱动、MXMACA、cu-bridge 与 PyTorch 的精确版本；
- 当前 PyTorch 是否按该 MXMACA 版本提供；
- `mx-smi` 命令存在且 `--version` 可用（若服务器提供的工具名或参数不同，先联系提供方确认等价命令，不要自行猜测）；
- 服务器 Python 版本（runner 代码可在 3.10 运行；wheel 安装仍要求 3.11+，镜像默认 3.10 时用源码目录运行，以沐曦官方 PyTorch wheel 支持的版本为准）；
- cu-bridge 工具链位置（官方环境通常在 `/opt/maca/tools/cu-bridge/bin/cucc` 与 `cmake_maca`），构建前确认存在；
- 是否允许在临时目录编译一个小型 PyTorch C++/CUDA 扩展。

不要在未知来源的生产主机上运行验证包。

## 2. 获取固定源码

在远程服务器的临时工作目录执行：

```bash
git init extension-cpp
cd extension-cpp
git remote add origin https://github.com/pytorch/extension-cpp.git
git fetch --depth 1 origin 1c325b202ae5e11de3cefb9a65be28f47949edd4
git checkout --detach FETCH_HEAD
git rev-parse HEAD
```

最后一条必须输出：

```text
1c325b202ae5e11de3cefb9a65be28f47949edd4
```

若服务器不能联网，应在本地从同一提交制作源码包并通过受控方式上传。

## 3. 解压并先做只读检查

先在本地按项目 README 生成 `pytorch-extension-cpp-verification.zip`，再把它上传到源码目录的上一级，然后在仓库根目录解压：

```bash
python -m zipfile -e ../pytorch-extension-cpp-verification.zip .
cat SECURITY.md
python -m mxready_runner inspect --manifest mxready.yml --output inspect.json
```

打开 `inspect.json`，确认 `mx-smi` 和 `pytorch-device` 均为 `passed`。任意检查失败或不可用时先停止，保存脱敏后的错误信息，不要硬改结果。

同时人工交叉核对：`pytorch-device` 输出的首设备名称应与 `mx-smi` 输出的 GPU 型号一致，即 `torch.cuda` 指向的正是 `mx-smi` 报告的沐曦设备。若设备名指向非沐曦型号（例如混卡环境中出现 NVIDIA 型号，或 `MACA Version` 显示 `unknown`），说明环境未按 MXMACA 正确配置，立即停止并检查是否误装了官方 NVIDIA 版 PyTorch。

## 4. 手工构建项目

runner 故意禁止包管理器，因此构建必须在 runner 外由操作者明确执行：

```bash
python -m pip install --no-build-isolation ./extension_cpp
```

可编辑安装（`-e`）可能只登记源码路径而不编译 `_C`，导致 smoke 导入时报 `extension_cpp` 缺少 `ops`；真机验证请使用上面的非 editable 安装，并确认构建产物来自本次运行。

这一步应使用服务器提供方认可的 MXMACA/cu-bridge/PyTorch 环境。不要使用 `sudo`，不要更换系统驱动。

## 5. 审阅并加入单卡 smoke command

从验证包内附的 `project-commands.example.json` 复制命令模板（示例为 `extension-cpp` 风格的 CUDA smoke），把其中的占位包名替换为实际项目后，填入 `mxready.yml` 的 `project_commands`：

```json
"project_commands": [
  {
    "id": "extension-cpp-cuda-smoke",
    "command": [
      "python",
      "-c",
      "import torch, extension_cpp; a=torch.randn(1024, device='cuda'); b=torch.randn(1024, device='cuda'); actual=extension_cpp.ops.mymuladd(a, b, 1.0); torch.testing.assert_close(actual, a * b + 1.0); print('MXReady extension_cpp CUDA smoke passed')"
    ],
    "timeout_seconds": 120
  }
]
```

确认代码只创建两个小张量、调用一个已构建算子并比较结果，不下载数据、不修改驱动。

## 6. 运行并人工确认

```bash
python -m mxready_runner run --manifest mxready.yml --output result.json
```

runner 会列出项目命令。再次核对后输入精确的 `yes`。成功标准：

- 所有环境检查为 `passed`；
- `extension-cpp-cuda-smoke` 为 `passed`；
- `overall_status` 为 `passed`；
- `repository_commit` 与上面的 40 位提交完全一致。

## 7. 脱敏后带回

人工检查 `result.json` 中的：

- 主机名、用户名和绝对 home 路径；
- 内网 IP、代理地址和镜像仓库地址；
- token、password、secret、key、authorization；
- 与验证无关的环境变量或内部资产信息。

只将脱敏后的副本保存为：

```text
examples/verification/metax-verification-redacted.json
```

该路径已入库，更新时保持同样的脱敏标准；随后在 MXReady 报告页上传该副本。不要修改提交号、状态或失败结果来制造 `verified`。

## 8. 脚本化辅助（可选，只读）

交接目录提供三个只读辅助脚本，与第 2/3/7 步一一对应；它们不修改驱动、不安装软件、不触碰验证结果：

| 步骤 | 脚本 | 作用 |
| --- | --- | --- |
| 2 | `checkout-commit.sh` | 锁定提交并校验 `rev-parse HEAD` 与期望提交一致，不一致即退出 |
| 3 | `run-inspect.sh` | 自动解压验证包、展示 `SECURITY.md`、运行 inspect 并输出检查摘要 |
| 7 | `pre-upload-check.sh` | 扫描 `result.json` 中的 home 路径、内网地址、敏感键与主机名残留 |

上传到服务器后先执行 `chmod +x checkout-commit.sh run-inspect.sh pre-upload-check.sh`，再按需运行。脚本默认值对应 `pytorch/extension-cpp` 与固定提交 `1c325b202ae5e11de3cefb9a65be28f47949edd4`，可通过 `MXREADY_REPO` / `MXREADY_COMMIT` 环境变量调整。

> 跨平台注意：本仓库在 GitHub Actions 中对三个脚本执行 `bash -n` 语法检查（job `server-handover-scripts`）。Windows 本机生成的脚本若报 "bad interpreter"，请用 `dos2unix` 或 `sed -i 's/\r$//'` 去除 CRLF 后再在服务器运行。

## 项目维护

- **Endrasn** —— 改进验证包、runner 校验与验证结果处理流程。完整贡献见[项目 README](../../README.md#主要贡献人)。
- **Zhimeng** —— 完善 Web 上的验证详情与历史记录。
