# FlashAttention → PyTorch SDPA 数值对照

本示例只覆盖一个前向推理算例。Q、K、V 长度相同，batch 为 1、head 数为 2、序列长度
为 3、head dimension 为 64。输入由固定字面值组成，无需随机种子。输入和 SDPA 输出使用
FP16，参考值以 Python binary64 计算。

- FlashAttention 的 `flash_attn_func` 使用 `[B, L, H, D]`，迁移时将输入转成
  `[B, H, L, D]` 传给 SDPA，接回原调用方时将输出转回原布局。脚本直接构造 SDPA 布局。
- `causal=True` 对应 SDPA 的 `is_causal=True`。等长时每个位置只访问自己及之前的位置。
  使用 `attn_mask=None`、`dropout_p=0.0`、`scale=1/sqrt(64)=0.125`。无额外掩码、偏置、
  滑动窗口、变长打包、ALiBi 或 GQA。
- 两头使用不同的固定数据。参考逐行计算可见位置的缩放点积、减行最大值后的 softmax，再对
  V 加权求和。首行直接等于首个 V，后续行可检查权重、缩放和因果边界。
- 输出逐元素满足 `abs(actual - reference) <= 0.002 + 0.002 * abs(reference)` 才通过。
  最大相对误差只统计非零参考值。输出出现非有限值时比较失败，最大误差记为 `null`。

接口语义见 [FlashAttention 使用说明](https://github.com/Dao-AILab/flash-attention#how-to-use-flashattention)
和 [PyTorch SDPA 文档](https://docs.pytorch.org/docs/2.10/generated/torch.nn.functional.scaled_dot_product_attention.html)。

## 离线运行

可将 `check.py` 单独拷到工作目录。生成参考值只需 Python 3.10+ 标准库。SDPA 模式使用
当前解释器已安装的 PyTorch 和设备运行时，无需安装 FlashAttention。

```bash
python -I -S check.py reference > reference.json
python -I check.py sdpa --device cpu > sdpa-cpu.json
```

拿到授权的 C500 环境后，先按[真机验证交接](../README.md#1-核对环境)核对设备、驱动、
MXMACA 和 PyTorch 版本。选定实际设备索引，下面以名为 C500 的第 0 张卡为例。

```bash
python -I check.py sdpa --device cuda:0 --expect-device-name C500 --benchmark > sdpa-c500.json
```

由 PyTorch 的 CUDA 兼容接口显式寻址设备。指定索引不可用或名称不符时停在 `not-run`。
只有输出形状、精度、设备都符合预期且能读回时，才记录 `execution_status=completed`
和实际设备。运行完成与容差比较通过分别记录。没有 CPU 回退；设备上的 SDPA 执行也不足以
确定选用了哪种内核。该脚本没有执行 FlashAttention 本身，其他形状、精度和迁移场景尚未验证。

| 退出码 | 含义 |
| --- | --- |
| `0` | 已生成参考值，或指定设备上的输出通过数值比较。查看 `mode` 和状态字段。 |
| `1` | 已得到 SDPA 输出，数值比较失败。 |
| `2` | 命令参数错误。 |
| `3` | PyTorch、API 或请求设备不可用，或运行失败。查看 `execution_status` 和 `reason`。 |

JSON 包含脚本与样例摘要、Python 和 PyTorch 版本、设备选择、实际设备及误差统计。
如果 PyTorch 构建公开了 MXMACA 版本，报告会记录 `environment.torch_maca`。字段缺失时，
请按供应方确认的方式记录实际 MXMACA 版本，并将 `mx-smi --version` 的输出另存为环境附件。
工具或构建版本不能单独确认设备运行时版本。保留脚本所属 Git 提交和上述
环境信息，如需关联补丁、wheel 和实际载入产物，可另按[构建产物来源指南](../../../docs/runner.md#构建产物来源可选)
采集。该 JSON 用于算例复现，MXReady 报告页只接受标准 runner 结果。

## 可选延迟和显存测量

省略 `--benchmark` 时只做数值对照，`timing_ms` 和 `peak_memory_bytes` 均为
`null`。测量只接受明确的 `cuda:<索引>`，并与数值结果写入同一个 JSON。数值执行完成后，
用已在设备上的 Q/K/V 预热 5 次，再做以下测量。

- **延迟**使用主机单调时钟测量单次 SDPA 调用及随后的所选设备同步。重复 20 次，
  `timing_ms` 报告 `min`、`median` 和 `max`。范围包括 Python 调用、提交和同步等待，
  输入构造及输出回拷在范围外。设备同步等待该设备上的流，这个小算例只提供延迟样本。
  [PyTorch 设备同步](https://docs.pytorch.org/docs/2.10/generated/torch.cuda.synchronize.html)
- **显存**另跑一次前向，不把分配器查询计入延迟。同步后读取所选设备上已分配的字节数
  `benchmark.memory.baseline_allocated_bytes`，确认峰值能重置到该基准，再单次前向和同步。保持输出存活时
  读取 `peak_memory_bytes`，`benchmark.memory.peak_delta_bytes` 是两者之差。基准包含仍驻留
  的 Q/K/V。此指标取自当前进程的 PyTorch 分配器，范围为其统计的已分配张量内存。整卡占用、
  缓存中保留的空间和其他分配器占用需要另行测量。
  [PyTorch 峰值统计](https://docs.pytorch.org/docs/2.10/generated/torch.cuda.memory.max_memory_allocated.html) ·
  [重置峰值](https://docs.pytorch.org/docs/2.10/generated/torch.cuda.memory.reset_peak_memory_stats.html)

`benchmark.latency` 和 `benchmark.memory` 各自报告 `measured`、`not-run`、
`unsupported` 或 `failed`。未取得的数值保持 `null`。发生错误时可查看测量步骤，
托管设备不提供同步或分配器接口时也能保留已经取得的数值比较结果。可选指标不改变退出码；
数值失配仍退出 `1`。该算例的测量不足以推断吞吐、内核选择或完整模型性能。
