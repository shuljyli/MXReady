# MXReady 规则开发指南

规则集位于 `src/mxready/resources/rules/v1/`，由 `manifest.yml` 固定版本与加载顺序。规则是受信任的项目代码，应和 Python 代码一样接受评审；用户提交的仓库不能提供或覆盖规则。

## 清单文件

```yaml
schema_version: "1.0"
ruleset_version: "2"
rule_files:
  - core.yml
```

- `schema_version`：清单契约版本，目前只能为 `"1.0"`；
- `ruleset_version`：写入每份报告的规则集版本；
- `rule_files`：相对文件名列表，只允许安全的 `.yml`/`.yaml` 文件名，不能重复或包含路径。

每个规则文件最大 1 MiB，必须解析为非空规则数组。

## 规则字段

```yaml
- id: MXR-TOOLCHAIN-001
  version: 1
  title: 检测直接 nvcc 工具调用
  category: toolchain
  severity: blocker
  file_globs: ["**/*.py", "**/*.sh"]
  patterns:
    - type: regex
      expression: '\bnvcc\b'
      flags: [IGNORECASE]
  message: 说明为什么这个模式值得复核。
  recommendation: 给出可执行的复核与验证动作。
  references:
    - title: MetaX-MACA cu-bridge
      url: https://gitee.com/metax-maca/cu-bridge
```

| 字段 | 约束 |
| --- | --- |
| `id` | `MXR-[A-Z]+-[0-9]{3}`，全规则集唯一 |
| `version` | 大于等于 1；语义变化时递增 |
| `title` | 非空、面向用户的简短标题 |
| `category` | 小写字母开头，只含小写字母、数字、连字符 |
| `severity` | `blocker`、`warning` 或 `info` |
| `file_globs` | 非空、安全、去重的正斜杠相对 glob |
| `patterns` | 一个或多个 `regex`、`dependency`、`fact` 模式 |
| `message` | 解释检测到的代码事实，不下无证据的确定性结论 |
| `recommendation` | 明确要求复核、迁移或真机验证的下一步 |
| `references` | 至少一个公开 HTTPS 一手资料链接 |

严重级别建议：

- `blocker`：若不处理，常常无法进入目标工具链构建阶段；
- `warning`：存在平台假设或依赖风险，需要人工复核；
- `info`：识别项目形态或迁移入口，不代表错误。

## 候选替代算子的验证边界

`compatible_alternatives` 是静态迁移提示，不证明调用路径、后端可用性、数值一致性或性能。
例如检测到 `flash-attn` 依赖时，标准等长注意力可以评估 PyTorch SDPA，但需先对齐 Q/K/V
布局和掩码语义；`cu_seqlens` 变长打包、滑动窗口和 ALiBi 不能直接替换。推理还应显式将
`dropout_p` 设为 `0.0`。

先用固定的小输入和参考实现核对掩码、输出形状与数值，再用相同输入在原设备与目标设备运行。
记录 PyTorch/MXMACA 版本、形状、数据类型和容差；训练路径还要分别验证梯度。
参考：[PyTorch SDPA](https://docs.pytorch.org/docs/stable/generated/torch.nn.functional.scaled_dot_product_attention.html)
和 [FlashAttention 调用说明](https://github.com/Dao-AILab/flash-attention#how-to-use-flashattention)。

## 三种模式

### `regex`

对匹配 `file_globs` 的已索引文本做 Python 正则搜索。

```yaml
- type: regex
  expression: '\bfind_package\s*\(\s*CUDAToolkit\b'
  flags: [IGNORECASE]
```

- 表达式必须非空且不超过 1,000 字符；
- 支持 `ASCII`、`DOTALL`、`IGNORECASE`、`MULTILINE`、`VERBOSE`；
- flags 不能重复；
- 正则应尽量锚定调用上下文，避免仅匹配一个常见单词；
- 匹配证据最多保留 240 字符。

引擎会从表达式中提取"命中必然包含"的必需字面量做预过滤，判定不可能命中的文件直接跳过、
不进入正则。提取是保守的：拿不出字面量（或依赖的内部解析接口不可用）时退化为全量扫描，
**跳过的集合只会更小，结论与全量扫描完全一致**。

由此有两条约束：

- 大小写请用 `flags: [IGNORECASE]` 声明，不要写内联 `(?i)` 或 `(?i:...)`。内联写法只对作用域
  局部生效，而规则读者通常只看 `flags`，容易误判整条规则的大小写语义；
- 表达式尽量包含至少 3 个字符的固定字面量（如 `nvcc`、`find_package`）。只有短分支或纯字符类
  的表达式无法预过滤，在大仓库上会明显变慢。多分支 `(?:a|b)` 要求**每个**分支都能给出字面量，
  否则整条规则放弃预过滤——这是为了保证零漏报。

### `dependency`

匹配从 `pyproject.toml`、Poetry 配置、`requirements*.txt` 以及 `setup.py` 静态提取并规范化的依赖名。
`setup.py` 只读取 `install_requires` / `setup_requires` / `tests_require` / `extras_require` 中的
字面量字符串（列表或元组写法均可），变量等动态值不求值、不采集。

```yaml
- type: dependency
  name: flash-attn
```

依赖名按 Python 包名规则把 `-`、`_`、`.` 统一处理；不要在该模式中写版本条件。

### `fact`

匹配解析器产生的布尔或字符串事实。

```yaml
- type: fact
  name: uses_torch_cuda_extension
  equals: true
```

当前布尔事实包括：

- `imports_apex`
- `imports_tensorrt`
- `invokes_nvcc_directly`
- `invokes_nvidia_smi`
- `references_cuda_home`
- `uses_cmake_cuda_language`
- `uses_cmake_cuda_package`
- `uses_cmake_torch_package`
- `uses_cu_bridge_toolchain`
- `uses_hardcoded_cuda_path`
- `uses_torch_cpp_extension`
- `uses_torch_cpp_extension_load`
- `uses_torch_cuda_extension`

其中被内置规则直接消费的是 `imports_apex`、`imports_tensorrt`、`uses_cmake_cuda_language`、
`uses_cu_bridge_toolchain`、`uses_torch_cpp_extension_load`、`uses_torch_cuda_extension`。
其余事实属于**扩展点**：`MXREADY_EXTRA_RULES_DIR` 指向的自定义规则可以直接引用它们，
不要求内置规则消费——但新增事实仍必须先在 `facts.py` 中实现保守的静态提取并补独立测试。

`uses_cu_bridge_toolchain` 的证据面限定在构建与部署文件（`Makefile` / `*.mk` / `*.sh` /
`*.py` / `*.cmake` / `CMakeLists.txt` / `Dockerfile`），标记来自 cu-bridge 用户手册列出的
入口与环境变量：`make_maca`、`cmake_maca`、`cucc`、`CUCC_PATH`、`CUCC_CMAKE_ENTRY`、
`cu-bridge` 路径。`MACA_CLANG_PATH` **不算**证据——它由 MACA SDK 设置，原生 MACA 项目
同样会出现。

## 工具链画像与严重级别降级

命中规则的严重级别取决于一个前提："项目尚未接入 MXMACA 兼容层"。检测到
`uses_cu_bridge_toolchain` 后，这个前提不再普遍成立，`scanning/toolchain.py` 会对
**声明式构建文件**里的构建入口类命中做一次降级：

| 条件 | 结果 |
|---|---|
| `Makefile` / `*.mk` / `CMakeLists.txt` / `*.cmake` 中的 `NVCC = nvcc` | blocker → warning |
| `.py` / `.sh` 中的 `nvcc` 调用 | **保持 blocker** |
| 源码语义类规则（PTX、线程束宽度） | 不受影响 |

只降一级、不降到 `info`：cu-bridge 接管的是构建入口，无法证明每个 `nvcc` 调用都走了
包装器；`.py` / `.sh` 里是运行时命令，`subprocess.run(["nvcc", ...])` 仍可能绕过
`make_maca` 注入的 `PATH`。

降级必须留痕，否则就是用配置把结论藏起来。实现上有两处强制：

1. 被降级的 `Finding.message` 末尾追加降级说明（含原因与复核提示）；
2. `analysis_warnings` 增加一条 `TOOLCHAIN_CU_BRIDGE_DOWNGRADE`，写明规则 ID 与文件数。

降级在 `summarize_findings` **之前**生效，否则 `summary` 的计数会与 `findings` 的级别
对不上——`test_summary_counts_follow_the_downgraded_severity` 守着这条。

## 路径上下文与文档字符串

静态规则看不到"这段代码是交付产物还是验证材料"，因此除工具链画像外还有两处
**只降级、不隐藏**的处理。它们都发生在 `summarize_findings` 之前，且都保留文件：

### 1. 非交付路径封顶为提示

`scanning/path_context.py` 按**路径段精确匹配**判定文件角色（不做子串匹配，
`contest/`、`latest/` 不算测试目录），命中 `blocker` / `warning` 时统一封顶为 `info`：

| 角色 | 路径段 | 理由 |
|---|---|---|
| 测试/夹具 | `tests` `test` `testing` `fixtures` `testdata`；文件名 `test_*` / `*_test` | 命中的是测试代码本身，不代表交付产物的迁移风险 |
| 基准测试 | `benchmarks` `bench` `benches` | 基准代码一般不随交付构建 |
| 示例 | `examples` `samples` `demo` | 示例代码一般不随交付构建 |
| 文档 | `docs` `doc` `documentation` | 命中的是文档里的代码片段 |

这些文件**仍然被索引、仍然出现在报告里**——"看不见"比"级别低"更危险。降级在
`Finding.message` 末尾写明原因，并在 `analysis_warnings` 写一条 `PATH_CONTEXT_DEMOTION`
（按角色聚合，含规则 ID 与文件数）。路径上下文先于工具链画像生效，避免对一条
早已是 `info` 的 finding 追加"从 blocker 降为 warning"这种错误说明。

同时，`scanning/indexer.py` 整目录跳过测试运行器的临时目录（`.pytest*`、`.benchmarks`）：
那是夹具的运行时副本，不属于仓库内容，每次运行内容还会漂移。

### 2. 文档字符串不构成行为

`scanning/python_source.py` 识别模块 / 类 / 函数首条字符串常量的行区间，命中若**完整**
落在这个区间内，降为 `info` 并在 `message` 注明。典型场景：一段文档写着
`subprocess.run(["nvcc", ...])` 作为反例，被 `MXR-TOOLCHAIN-001` 判成 blocker。

豁免范围刻意收窄：普通字符串字面量**不豁免**——`os.system("nvcc main.cu")` 的命令就在
字符串里，豁免它会制造真实漏报。Python 解析失败（生成代码、语法错误）一律不豁免。

## 证据与去重

每条 finding 固定包含规则 ID/版本、严重级别、类别、相对路径、起止行、原始行证据、说明、建议和参考资料。相同规则、文件、起始行与证据只保留一次，最终结果按严重级别、路径、行号和规则 ID 稳定排序。

不要在证据里拼接仓库外数据，也不要执行预处理器、Python 导入或构建系统来“获得更多事实”。

## 一手资料政策

优先级如下：

1. MXMACA、cu-bridge、沐曦性能调优指南等维护者资料；
2. PyTorch、CMake、CUDA 等上游官方文档；
3. 对应开源项目自己的仓库文档。

参考链接必须直接支持规则所陈述的技术事实。规则措辞应使用“需要复核”“可能固化假设”“请在目标环境验证”，不能把静态命中冒充硬件测试结论。

## 严重度口径

三档严重度对应的是**迁移工作量的分档**，不是“问题严重程度”的主观排序。判据参照 SYCLomatic（Intel dpct）Analysis Mode 的 High/Medium/Low 人力估算，并把“能不能编译通过”作为最重要的分界线：

| 级别 | 判据 | 对应 dpct 档位 | 典型例子 |
| --- | --- | --- | --- |
| `blocker` | 迁移后**编译不过**，或**能编译但结果错**（静默语义缺陷） | High | 直接调 `nvcc`、内联 PTX `asm`、按 32 做线程束算术 |
| `warning` | 语法可迁移，但**语义假设需要人工复核**才能确认 | Medium | `-gencode arch=...` 架构假设、只在 CUDA 可用时运行的测试 |
| `info` | **机械可替换**，上游或沐曦已提供等价 shim / 官方 wrapper | Low | `cudaMalloc` → `mcMalloc`、`thrust::` → `mcThrust::` |

判级的三条硬规则：

1. **“能编译但算错”一律进 `blocker`。** 线程束宽度是最典型的例子：NVIDIA warp 为 32、MXMACA wave 为 64，按 32 硬编码的位运算和规约步数在沐曦侧编译和运行都不报错，但结果错位。这类缺陷在 CI 里不会暴露，只能靠静态检查拦。
2. **规范写法不得判成 `blocker`。** 例如 `__ballot_sync(0xffffffff, ...)` 是 CUDA 中“整个 warp 参与”的标准表达，判成阻塞项会命中几乎所有 kernel，直接摧毁报告可信度。这类只按 `warning` 提示复核。宁可漏一条，不可错一片。
3. **官方已声明“对用户不感知”的库降为 `info`。** 沐曦《AI 训练用户手册》明确 mcThrust / mcCUB 提供 API 不变的 wrapper，因此 `thrust::` / `cub::` 只做登记，不阻断迁移。判级必须能指到一手资料，不能凭印象。

## 覆盖边界

MXReady 是**只读静态评估器**：不构建、不执行、不做 Clang AST 分析。这个定位换来的是“拿到仓库就能评”，代价是存在明确的盲区。以下内容是**已知且刻意接受**的，不要当成缺陷去补规则：

- **看不到预处理后的代码。** 宏展开体、`#if` 分支的实际取舍、`#include` 引入的间接调用都不在视野内。规则匹配的是源文件字面文本。
- **看不到模板实例化。** `thrust::device_vector<T>` 之类只能按字面命中，无法判断 `T` 的实际类型，也无法跟踪模板元编程生成的 kernel。
- **看不到运行时分派。** 函数指针表、`dlopen`、`getattr` 动态调用、插件式后端切换都不可见。
- **正则逐行匹配（`(?m)`）为主。** 跨行构造只命中起始行；多行 `asm` 块仅报首行位置，证据仍是单行原文。加规则时应使用前瞻而不是跨行消耗，避免回溯开销。
- **二进制与生成产物不扫。** `.so` / `.ptx` / 代码生成器的输出不在扫描范围内，需要先让用户把生成物排除或用 `--exclude` 处理。
- **线程束宽度只识别字面量 `32`。** 无法判断 `warpSize` 在运行时的实际取值，也无法识别经过多轮变量传递后才用于算术的常量。
- **依赖规则只看声明，不看解析结果。** 不读 lockfile 的真实解析图，`requirements.txt` 的条件标记和外层约束可能使判断偏保守。

当你需要**转换**而不是**评估**时，正确工具是 hipify-clang 或 SYCLomatic——它们要求项目可编译、依赖 Clang AST，能给出改写后的源码；MXReady 与它们是互补关系，不是替代关系。

## 测试要求

在 `tests/fixtures/repositories/rule_cases/` 添加最小代码，并在 `tests/backend/test_core_rules.py` 中加入：

- 正例：只包含触发该规则所需的最少文本；
- 相似反例：例如注释、普通字符串、近似依赖名或无调用上下文的工具名；
- 预期严重级别；
- 主资料 URL。

先运行测试观察失败，再改 YAML 或事实提取器：

```bash
python -m pytest tests/backend/test_core_rules.py tests/backend/test_rule_engine.py -v
python -m ruff check src scripts tests packaging
python -m ruff format --check src scripts tests packaging
```

最后必须运行全量质量门，避免规则相互影响。

## 固定提交的真实源码片段回归

`tests/fixtures/corpus/reviewed.json` 记录 `pytorch/extension-cpp`、`NVIDIA/apex`、`NVIDIA/cuda-samples`
的固定提交、源文件 Git blob、原始行号和最小代码片段。每个片段标注预期规则/级别、禁止误报的规则和复核说明。
回归不联网、不导入或执行这些代码：

```bash
python scripts/evaluate_rule_corpus.py --output data/corpus-results.json
python -m pytest tests/backend/test_rule_corpus.py
```

输出分别列出已标注范围内的误报、漏报、级别变化和未标注命中，前三类导致非零退出码。
目前的 4 个片段用于检查 CUDA 头文件、内联 PTX 和 `warpSize` 相似反例，是小规模原始规则信号基线，
不覆盖完整项目、构建配置、路径上下文或迁移结果，不能据此计算产品准确率或兼容百分比。
扩充时必须核对固定提交原文并补充复核说明；不要把扫描器自己的输出直接当作正确标签。
