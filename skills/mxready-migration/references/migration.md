# Source review for CUDA extensions

Treat examples as investigation prompts. Record the actual PyTorch, MXMACA, cu-bridge, driver and target device versions where available. Confirm any version-specific substitution in matching vendor documentation or installed headers before proposing it.

## Build and dependencies

- Trace `pyproject.toml`, `setup.py`, CMake, container and CI settings to the compiler and linker arguments actually selected. Check extension source lists, include directories and link paths together. A hardcoded CUDA location can affect packaging even if a runtime path was fixed.
- For `-gencode`, `sm_*` or `compute_*`, find the branch constructing the flags. Determine whether the build helper already selects target architectures. Keep the NVIDIA path intact for dual-target projects. Do not substitute an invented architecture string or silence every flag.
- For CUDA runtime and library calls, identify the exact signature and version. Check declaration, exported symbol, initialization, device and stream ownership, error behavior and numerical precision. A matching header name alone does not establish runtime support. If a mapping is undocumented, propose a small isolated check and label the mapping unresolved.

## Kernel review

- Follow the launch configuration to lane arithmetic, masks, collectives, barriers and shared memory. Document which threads participate and what happens in the final partial group. Avoid a global replacement of the number 32. It may also express data layout or a fixed tile dimension.
- For inline PTX, document the required semantics, data widths, address spaces and ordering. Consider a portable implementation only after identifying those requirements. For launch bounds, separate resource tuning from correctness.
- Specify reference inputs, shapes just below and above a tile boundary, odd sizes, non-contiguous layouts if supported, supported dtypes and backward gradients when relevant. Establish correctness before comparing throughput.

## Primary references to check

- [MetaX cu-bridge](https://gitee.com/metax-maca/cu-bridge)
- [MXMACA performance tuning guide](https://gitee.com/metax-maca/mxmaca-performance-tuning-guide)
- [PyTorch extension build interfaces](https://docs.pytorch.org/docs/stable/cpp_extension.html)
- [CUDA programming guide](https://docs.nvidia.com/cuda/cuda-programming-guide/) and [inline PTX](https://docs.nvidia.com/cuda/inline-ptx-assembly/index.html) for original behavior

Record the version and section actually consulted. These links alone do not substantiate a particular replacement.
