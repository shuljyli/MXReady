from pathlib import Path

import pytest

from mxready.models import Severity
from mxready.scanning.facts import extract_project_facts
from mxready.scanning.indexer import build_file_index
from mxready.scanning.rule_engine import evaluate_rules
from mxready.scanning.rule_loader import load_rule_catalog

EXPECTED_RULES = {
    "MXR-TOOLCHAIN-001": Severity.BLOCKER,
    "MXR-PATH-001": Severity.WARNING,
    "MXR-PYTORCH-001": Severity.INFO,
    "MXR-DEPENDENCY-001": Severity.WARNING,
    "MXR-ATTENTION-001": Severity.INFO,
    "MXR-ATTENTION-002": Severity.INFO,
    "MXR-CMAKE-001": Severity.INFO,
    "MXR-CMAKE-002": Severity.WARNING,
    "MXR-ARCH-001": Severity.WARNING,
    "MXR-ARCH-002": Severity.WARNING,
    "MXR-TOOL-001": Severity.WARNING,
    "MXR-COMM-001": Severity.WARNING,
    "MXR-DEPENDENCY-002": Severity.WARNING,
    "MXR-DEPENDENCY-003": Severity.WARNING,
    "MXR-DEPENDENCY-004": Severity.BLOCKER,
    "MXR-HEADER-001": Severity.INFO,
    "MXR-HEADER-002": Severity.INFO,
    "MXR-INTRINSIC-001": Severity.WARNING,
    "MXR-KERNEL-001": Severity.WARNING,
    "MXR-GRAPH-001": Severity.WARNING,
    "MXR-BUILD-001": Severity.WARNING,
    "MXR-PYTORCH-002": Severity.INFO,
    "MXR-DOCKER-001": Severity.WARNING,
    "MXR-MEMORY-001": Severity.INFO,
    "MXR-STREAM-001": Severity.INFO,
    "MXR-DEVICE-001": Severity.INFO,
    "MXR-COMM-002": Severity.WARNING,
    "MXR-DEPENDENCY-005": Severity.WARNING,
    "MXR-LIBRARY-001": Severity.WARNING,
    "MXR-RUNTIME-001": Severity.INFO,
    "MXR-TEST-001": Severity.WARNING,
    "MXR-PYTORCH-003": Severity.INFO,
    "MXR-PTX-001": Severity.BLOCKER,
    "MXR-WARP-001": Severity.BLOCKER,
    "MXR-THRUST-001": Severity.INFO,
    "MXR-CUB-001": Severity.INFO,
    "MXR-LIBRARY-002": Severity.WARNING,
    "MXR-PTX-002": Severity.WARNING,
    "MXR-TOOLCHAIN-002": Severity.INFO,
}
PRIMARY_SOURCE_PREFIXES = {
    "https://gitee.com/metax-maca/cu-bridge",
    # cu-bridge 用户手册（make_maca / cucc / conf.json 三段变换的出处）
    "https://gitee.com/p4ul/cu-bridge",
    "https://gitee.com/metax-maca/mxmaca-performance-tuning-guide",
    "https://docs.pytorch.org/docs/stable/",
    "https://cmake.org/cmake/help/latest/module/FindCUDAToolkit.html",
    "https://docs.nvidia.com/cuda/cuda-programming-guide/",
    "https://docs.nvidia.com/cuda/archive/12.8.2/cuda-c-programming-guide/",
    "https://github.com/NVIDIA/apex/blob/master/apex/optimizers/fused_adam.py",
    "https://github.com/Dao-AILab/flash-attention",
    "https://docs.pytest.org/",
    "https://docs.python.org/3/library/unittest.html",
    # MXMACA 官方开发者文档：mcThrust/mcCUB 兼容声明与 waveSize 描述
    "https://developer.metax-tech.com/",
    # NVIDIA 一手文档：内联 PTX 绑定 NVIDIA 虚拟 ISA
    "https://docs.nvidia.com/cuda/inline-ptx-assembly/index.html",
    "https://docs.nvidia.com/cuda/nvrtc/",
    "https://triton-lang.org/main/python-api/",
}
RULE_CASES = {
    "MXR-TOOLCHAIN-001": (
        "setup.py",
        'import subprocess\nsubprocess.run(["nvcc", "kernel.cu"], check=True)\n',
        (
            'compiler_documentation = "nvcc is described in the build guide"\n'
            "nvcc = _join_rocm_home('bin', 'hipcc')\n"
        ),
    ),
    # 用 Makefile 做正例：它同时验证"索引器收录 Makefile"与"规则作用域覆盖 Makefile"，
    # 这两层任缺一层，NVCC = nvcc 就完全不可见。
    "MXR-TOOLCHAIN-002": (
        "Makefile",
        "all:\n\tmake_maca\n",
        "# 本仓库只构建 NVIDIA 目标\nNVCC = nvcc\n",
    ),
    "MXR-PATH-001": (
        "setup.py",
        'CUDA_HOME = "/usr/local/cuda"\n',
        "CUDA_HOME = discover_toolchain_path()\n",
    ),
    "MXR-PYTORCH-001": (
        "setup.py",
        (
            "from torch.utils.cpp_extension import CUDAExtension\n"
            "extension = CUDAExtension('demo', ['kernel.cu'])\n"
        ),
        'CUDAExtension_name = "documented symbol"\n',
    ),
    "MXR-DEPENDENCY-001": (
        "requirements.txt",
        "flash-attn==2.7.4\n",
        "flash-attention-docs==1.0\n",
    ),
    "MXR-ATTENTION-001": (
        "model.py",
        "from flash_attn import flash_attn_func\nflash_attn_func(q, k, v)\n",
        "from local_attention import flash_attn_func\nflash_attn_func(q, k, v)\n",
    ),
    "MXR-ATTENTION-002": (
        "model.py",
        "import flash_attn\nflash_attn.flash_attn_varlen_func(q, k, v, cu_q, cu_k, max_q, max_k)\n",
        "import flash_attn\nflash_attn.flash_attn_func(q, k, v, window_size=(-1, -1))\n",
    ),
    "MXR-CMAKE-001": (
        "CMakeLists.txt",
        "project(demo LANGUAGES CXX CUDA)\n",
        ("# project(fake LANGUAGES CXX CUDA)\nproject(demo LANGUAGES CXX)\n"),
    ),
    "MXR-CMAKE-002": (
        "CMakeLists.txt",
        "find_package(CUDAToolkit REQUIRED)\n",
        'set(CUDAToolkit_note "resolve the toolkit dynamically")\n',
    ),
    "MXR-ARCH-001": (
        "setup.py",
        'extra_args = ["-gencode=arch=compute_80,code=sm_80"]\n',
        'gencode_help = "select architecture dynamically"\n',
    ),
    "MXR-ARCH-002": (
        "setup.py",
        'target_arch = "sm_80"\n',
        "sm_count = 80\ncompute_units = detect_units()\n",
    ),
    "MXR-TOOL-001": (
        "diagnostics.py",
        'import subprocess\nsubprocess.run(["nvidia-smi"], check=True)\n',
        'diagnostic_documentation = "nvidia-smi is an NVIDIA utility"\n',
    ),
    "MXR-COMM-001": (
        "setup.py",
        'import os\nos.environ["NCCL_DEBUG"] = "INFO"\n',
        'NCCL_option_name = "selected at runtime"\n',
    ),
    "MXR-DEPENDENCY-002": (
        "requirements.txt",
        "bitsandbytes==0.46.0\n",
        "bits-and-bytes-docs==1.0\n",
    ),
    "MXR-DEPENDENCY-003": (
        "requirements.txt",
        "xformers==0.0.30\n",
        "transformers==4.55.0\n",
    ),
    "MXR-DEPENDENCY-004": (
        "setup.py",
        "import tensorrt\n",
        'backend_name = "tensorrt"\n',
    ),
    "MXR-HEADER-001": (
        "kernel.cu",
        "#include <cuda_runtime.h>\n",
        "// The cuda_runtime.h header is mentioned in this comment.\n",
    ),
    "MXR-HEADER-002": (
        "kernel.cu",
        '#include "cuda.h"\n',
        "#include <cuda_runtime.h>\n",
    ),
    "MXR-INTRINSIC-001": (
        "kernel.cu",
        "value = __shfl_sync(0xffffffff, value, 0);\n",
        "value = shfl_sync_helper(value);\n",
    ),
    "MXR-KERNEL-001": (
        "kernel.cu",
        "__global__ __launch_bounds__(256) void kernel() {}\n",
        "int launch_bounds_description = 256;\n",
    ),
    "MXR-GRAPH-001": (
        "kernel.cu",
        "cudaGraphCreate(&graph, 0);\n",
        'const char* graph_api_note = "cudaGraphCreate";\n',
    ),
    "MXR-BUILD-001": (
        "setup.py",
        'import os\nos.environ["TORCH_CUDA_ARCH_LIST"] = "8.0"\n',
        'TORCH_CUDA_ARCH_LIST_HELP = "choose targets dynamically"\n',
    ),
    "MXR-PYTORCH-002": (
        "setup.py",
        (
            "from torch.utils.cpp_extension import load\n"
            "module = load(name='demo', sources=['kernel.cpp'])\n"
        ),
        "from json import load\nmodule = load(open('metadata.json'))\n",
    ),
    "MXR-DOCKER-001": (
        "Dockerfile",
        "FROM nvidia/cuda:12.2.0-devel-ubuntu22.04\n",
        "FROM ubuntu:22.04\n",
    ),
    "MXR-MEMORY-001": (
        "kernel.cu",
        "cudaMalloc(&ptr, size);\n",
        "// cudaMalloc is documented in the porting guide\n",
    ),
    "MXR-STREAM-001": (
        "kernel.cu",
        "cudaStreamCreate(&stream);\n",
        "stream_create_helper();\n",
    ),
    "MXR-DEVICE-001": (
        "kernel.cu",
        "cudaSetDevice(0);\n",
        "device_selection = 0;\n",
    ),
    "MXR-COMM-002": (
        "setup.py",
        (
            "import torch.distributed as dist\n"
            "dist.init_process_group(backend='nccl', init_method='env://')\n"
        ),
        (
            "import torch.distributed as dist\n"
            "dist.init_process_group(backend='gloo', init_method='env://')\n"
        ),
    ),
    "MXR-DEPENDENCY-005": (
        "requirements.txt",
        "apex @ git+https://github.com/NVIDIA/apex\n",
        "nvidia-ml-py==12.0\n",
    ),
    "MXR-LIBRARY-001": (
        "kernel.cu",
        "#include <cublas_v2.h>\n",
        "// cublas_v2.h is mentioned in the porting guide\n",
    ),
    "MXR-RUNTIME-001": (
        "kernel.cu",
        "cudaMemcpy(&out, &in, size, cudaMemcpyDeviceToHost);\n",
        "cudaMalloc(&ptr, size);\n",
    ),
    "MXR-TEST-001": (
        "test_train.py",
        ("@pytest.mark.skipif(not torch.cuda.is_available(), reason='requires cuda')\n"),
        "@pytest.mark.skipif(sys.platform == 'win32', reason='windows only')\n",
    ),
    "MXR-PYTORCH-003": (
        "train.py",
        "scaler = torch.cuda.amp.GradScaler()\n",
        'amp_docs = "autocast is documented"\n',
    ),
    "MXR-PTX-001": (
        "kernel.cu",
        'asm volatile("fma.rn.f32 %0, %1, %2, %3;" : "=f"(out) : "f"(a), "f"(b));\n',
        "// inline asm is intentionally avoided so the kernel stays portable.\n",
    ),
    "MXR-WARP-001": (
        "kernel.cu",
        "int lane = threadIdx.x % 32;\n",
        "int lane = threadIdx.x % warpSize;\n",
    ),
    "MXR-THRUST-001": (
        "kernel.cu",
        "thrust::device_vector<float> buffer(1024);\n",
        "int thrust_debug_level = 1;\n",
    ),
    "MXR-CUB-001": (
        "kernel.cu",
        "cub::DeviceReduce::Sum(temp, bytes, input, output, count);\n",
        "int cub_debug_level = 2;\n",
    ),
    "MXR-LIBRARY-002": (
        "kernel.cxx",
        "#include <nvrtc.h>\nnvrtcCompileProgram(program, 0, nullptr);\n",
        "#include <hip/hiprtc.h>\nhiprtcCompileProgram(program, 0, nullptr);\n",
    ),
    "MXR-PTX-002": (
        "kernel.py",
        'tl.inline_asm_elementwise("mov.u32 $0, $1;", "=r,r", [x], tl.int32, True, 1)\n',
        "tl.inline_asm_elementwise_config(x)\n",
    ),
}


def test_warp_masks_are_scoped_to_lane_arithmetic_or_warp_intrinsics(tmp_path):
    (tmp_path / "lanes.inl").write_text(
        "int warp = threadIdx.x >> 5;\n"
        "int lane = threadIdx.x & 0x1Fu;\n"
        "auto val = __match_any_sync(0xFFFFFFFFu, x);\n"
        "uint32_t crc = 0xffffffff;\n"
        "int other = threadIdx.x >> 6;\n"
        "int wave_lane = threadIdx.x & 0x3f;\n"
        "int fixed = threadIdx.x & 63; // previously threadIdx.x & 31\n",
        encoding="utf-8",
    )
    findings = _evaluate(tmp_path)
    warp_findings = [f for f in findings if f.rule_id == "MXR-WARP-001"]
    assert [(f.line_start, f.severity) for f in warp_findings] == [
        (1, Severity.BLOCKER),
        (2, Severity.BLOCKER),
        (7, Severity.INFO),
    ]
    [(line, severity)] = [
        (f.line_start, f.severity) for f in findings if f.rule_id == "MXR-INTRINSIC-001"
    ]
    assert (line, severity) == (3, Severity.WARNING)


@pytest.mark.parametrize("name", ["meson.build", "BUILD", "BUILD.bazel"])
def test_modern_build_files_are_indexed_and_checked_for_architectures(tmp_path, name):
    (tmp_path / name).write_text(
        'cuda_flags = ["-gencode=arch=compute_80"] # earlier target sm_70\n',
        encoding="utf-8",
    )
    levels = [f.severity for f in _evaluate(tmp_path) if f.rule_id == "MXR-ARCH-002"]
    assert levels == [Severity.WARNING, Severity.INFO]


def test_mvp_rule_pack_has_exact_documented_inventory() -> None:
    catalog = load_rule_catalog(Path("src/mxready/resources/rules/v1"))
    actual = {rule.id: rule.severity for rule in catalog.rules}

    assert actual == EXPECTED_RULES
    assert all(rule.references for rule in catalog.rules)
    assert all(
        any(reference.url.startswith(prefix) for prefix in PRIMARY_SOURCE_PREFIXES)
        for rule in catalog.rules
        for reference in rule.references
    )
    assert all(
        "复核" in rule.recommendation or "验证" in rule.recommendation for rule in catalog.rules
    )
    assert all(
        any(alt.reference.url.startswith(prefix) for prefix in PRIMARY_SOURCE_PREFIXES)
        for rule in catalog.rules
        for alt in rule.compatible_alternatives
        if alt.reference is not None
    )
    curated_ids = {
        "MXR-DEPENDENCY-002",
        "MXR-DEPENDENCY-003",
        "MXR-DEPENDENCY-004",
        "MXR-DEPENDENCY-005",
        "MXR-LIBRARY-001",
        "MXR-WARP-001",
        "MXR-INTRINSIC-001",
        "MXR-PTX-001",
        "MXR-COMM-002",
    }
    by_id = {rule.id: rule for rule in catalog.rules}
    assert all(by_id[rule_id].compatible_alternatives for rule_id in curated_ids)
    revised_versions = {
        "MXR-INTRINSIC-001": 3,
        "MXR-LIBRARY-001": 3,
        "MXR-PTX-001": 4,
        "MXR-WARP-001": 3,
    }
    for rule_id in curated_ids:
        assert by_id[rule_id].version == revised_versions.get(rule_id, 2)
    assert by_id["MXR-ATTENTION-001"].compatible_alternatives
    assert not by_id["MXR-ATTENTION-002"].compatible_alternatives


@pytest.mark.parametrize("rule_id", RULE_CASES)
def test_each_rule_has_a_minimal_positive_case(
    tmp_path: Path,
    rule_id: str,
) -> None:
    filename, positive, _ = RULE_CASES[rule_id]
    (tmp_path / filename).write_text(positive, encoding="utf-8")

    findings = _evaluate(tmp_path)

    assert rule_id in {finding.rule_id for finding in findings}


@pytest.mark.parametrize("rule_id", RULE_CASES)
def test_each_rule_ignores_a_similar_negative_case(
    tmp_path: Path,
    rule_id: str,
) -> None:
    filename, _, negative = RULE_CASES[rule_id]
    (tmp_path / filename).write_text(negative, encoding="utf-8")

    findings = _evaluate(tmp_path)

    assert rule_id not in {finding.rule_id for finding in findings}


def test_combined_fixture_hits_all_rules_without_using_negative_python() -> None:
    root = Path("tests/fixtures/repositories/rule_cases")

    findings = _evaluate(root)

    assert {finding.rule_id for finding in findings} == set(EXPECTED_RULES)
    assert all(finding.relative_path != "negative.py" for finding in findings)


def _evaluate(root: Path):
    index = build_file_index(root)
    facts = extract_project_facts(index)
    return evaluate_rules(load_rule_catalog(Path("src/mxready/resources/rules/v1")), index, facts)
