import os
import subprocess

import apex
import flash_attn
import pytest
import tensorrt
import torch
import torch.distributed as dist
from torch.utils.cpp_extension import CUDAExtension, load

TENSORRT_MODULE = tensorrt
APEX_MODULE = apex
CUDA_HOME = "/usr/local/cuda"
ARCH_FLAGS = ["-gencode=arch=compute_80,code=sm_80"]

subprocess.run(["nvcc", "kernel.cu"], check=True)
subprocess.run(["nvidia-smi"], check=True)
os.environ["NCCL_DEBUG"] = "INFO"
os.environ["TORCH_CUDA_ARCH_LIST"] = "8.0"

extension = CUDAExtension("demo", ["kernel.cu"])
jit_extension = load(name="jit_demo", sources=["kernel.cpp"])

dist.init_process_group(backend="nccl", init_method="env://")

scaler = torch.cuda.amp.GradScaler()


def triton_inline_asm(tl, x):
    return tl.inline_asm_elementwise("mov.u32 $0, $1;", "=r,r", [x], tl.int32, True, 1)


def attention_calls(q, k, v, cu_q, cu_k, max_q, max_k):
    flash_attn.flash_attn_func(q, k, v)
    flash_attn.flash_attn_varlen_func(q, k, v, cu_q, cu_k, max_q, max_k)


@pytest.mark.skipif(not torch.cuda.is_available(), reason="requires cuda")
def skipped_test():
    pass
