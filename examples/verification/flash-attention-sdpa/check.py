"""Compare one fixed causal SDPA case with an independent standard-library reference."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import platform
import re
from collections.abc import Sequence
from pathlib import Path
from statistics import median
from time import perf_counter_ns

FIXTURE_ID = "dense-causal-b1-h2-l3-d64-fp16-v1"
SHAPE = (1, 2, 3, 64)
SCALE = 0.125
ATOL = 0.002
RTOL = 0.002
UNAVAILABLE_OR_FAILED = 3
BENCHMARK_WARMUP = 5
BENCHMARK_REPEATS = 20
METRIC_ERRORS = (AttributeError, OSError, RuntimeError, TypeError, ValueError)

# The values are exactly representable in FP16. The unused Q/K dimensions are zero.
Q = tuple(
    tuple(pair + (0.0,) * 62 for pair in head)
    for head in (((1.0, 0.0), (4.0, 0.0), (0.0, 4.0)), ((0.0, 1.0), (0.0, 4.0), (4.0, 0.0)))
)
K = tuple(
    tuple(pair + (0.0,) * 62 for pair in head)
    for head in (((2.0, 0.0), (-2.0, 2.0), (0.0, -2.0)), ((0.0, -2.0), (2.0, 2.0), (-2.0, 0.0)))
)
V = tuple(
    tuple(pattern * 16 for pattern in head)
    for head in (
        ((1.0, -1.0, 0.5, 2.0), (3.0, 0.5, -2.0, -1.0), (-2.0, 1.5, 1.0, 0.0)),
        ((-1.0, 2.0, 1.0, 0.5), (2.0, -0.5, 0.0, 1.0), (0.0, 1.0, -2.0, -1.5)),
    )
)
CASE = {
    "shape_bhld": SHAPE,
    "input_and_sdpa_output_dtype": "float16",
    "reference_precision": "Python float (binary64)",
    "causal": True,
    "attn_mask": None,
    "dropout_p": 0.0,
    "gqa": False,
    "scale": SCALE,
    "atol": ATOL,
    "rtol": RTOL,
}


def reference_output() -> list[list[list[list[float]]]]:
    """Compute causal dot products, stable softmax and weighted values in binary64."""
    heads = []
    for queries, keys, values in zip(Q, K, V, strict=True):
        rows = []
        for index, query in enumerate(queries):
            visible_keys, visible_values = keys[: index + 1], values[: index + 1]
            logits = [
                SCALE * math.fsum(q * k for q, k in zip(query, key, strict=True))
                for key in visible_keys
            ]
            maximum = max(logits)
            weights = [math.exp(score - maximum) for score in logits]
            normalizer = math.fsum(weights)
            rows.append(
                [
                    math.fsum(w * v for w, v in zip(weights, column, strict=True)) / normalizer
                    for column in zip(*visible_values, strict=True)
                ]
            )
        heads.append(rows)
    return [heads]


def _flatten(values: list[list[list[list[float]]]]) -> list[float]:
    return [value for batch in values for head in batch for row in head for value in row]


def _compare(
    actual: list[list[list[list[float]]]], expected: list[list[list[list[float]]]]
) -> dict:
    absolute = []
    relative = []
    nonfinite = mismatched = 0
    for got, want in zip(_flatten(actual), _flatten(expected), strict=True):
        if not math.isfinite(got):
            nonfinite += 1
            mismatched += 1
            continue
        error = abs(got - want)
        absolute.append(error)
        if want:
            relative.append(error / abs(want))
        mismatched += error > ATOL + RTOL * abs(want)
    return {
        "status": "failed" if mismatched else "passed",
        "mismatched_values": mismatched,
        "nonfinite_values": nonfinite,
        "max_absolute_error": None if nonfinite else max(absolute, default=None),
        "max_relative_error": None if nonfinite else max(relative, default=None),
    }


def _matches_output(output, device, dtype) -> bool:
    return output.device == device and output.dtype == dtype and tuple(output.shape) == SHAPE


def _metric_error(step: str, error: Exception) -> dict:
    return {
        "status": "unsupported" if isinstance(error, NotImplementedError) else "failed",
        "step": step,
        "error_type": type(error).__name__,
    }


def _benchmark(result: dict, torch, device, forward) -> None:
    benchmark = result["benchmark"]
    sync = getattr(torch.cuda, "synchronize", None)
    if not callable(sync):
        unavailable = {"status": "unsupported", "step": "synchronize", "reason": "api-unavailable"}
        benchmark.update(latency=unavailable, memory=unavailable)
        return

    def require_output(output) -> None:
        if not _matches_output(output, device, torch.float16):
            raise ValueError("Unexpected benchmark output device, dtype, or shape")

    try:
        sync(device)
        for _ in range(BENCHMARK_WARMUP):
            require_output(forward())
        sync(device)
    except METRIC_ERRORS as error:
        failure = _metric_error("warmup", error)
        benchmark.update(latency=failure, memory=failure)
        return

    try:
        samples_ns = []
        for _ in range(BENCHMARK_REPEATS):
            start = perf_counter_ns()
            output = forward()
            try:
                sync(device)
                elapsed = perf_counter_ns() - start
                require_output(output)
            finally:
                del output
            if elapsed <= 0:
                raise ValueError("Host clock did not advance")
            samples_ns.append(elapsed)
        result["timing_ms"] = {
            "min": min(samples_ns) / 1e6,
            "median": median(samples_ns) / 1e6,
            "max": max(samples_ns) / 1e6,
        }
        benchmark["latency"] = {"status": "measured"}
    except METRIC_ERRORS as error:
        benchmark["latency"] = _metric_error("timed-sample", error)

    memory_allocated = getattr(torch.cuda, "memory_allocated", None)
    reset_peak = getattr(torch.cuda, "reset_peak_memory_stats", None)
    max_allocated = getattr(torch.cuda, "max_memory_allocated", None)
    if not all(callable(api) for api in (memory_allocated, reset_peak, max_allocated)):
        benchmark["memory"] = {
            "status": "unsupported",
            "step": "allocator-api",
            "reason": "api-unavailable",
        }
        return

    # A separate forward keeps allocator calls out of the latency samples.
    step = "pre-memory-sync"
    try:
        sync(device)
        step = "read-baseline"
        baseline = memory_allocated(device)
        if type(baseline) is not int or baseline < 0:
            raise ValueError("Invalid allocated-memory baseline")
        if baseline == 0:
            benchmark["memory"] = {
                "status": "unsupported",
                "step": step,
                "reason": "live-inputs-not-counted",
            }
            return
        step = "reset-peak"
        reset_peak(device)
        if max_allocated(device) != baseline:
            raise ValueError("Allocated-memory peak did not reset to baseline")
        step = "memory-forward"
        output = forward()
        sync(device)
        require_output(output)
        step = "read-peak"
        peak = max_allocated(device)
        if type(peak) is not int or peak < baseline:
            raise ValueError("Invalid allocated-memory peak")
        result["peak_memory_bytes"] = peak
        benchmark["memory"] = {
            "status": "measured",
            "baseline_allocated_bytes": baseline,
            "peak_delta_bytes": peak - baseline,
        }
    except METRIC_ERRORS as error:
        benchmark["memory"] = _metric_error(step, error)


def _run_sdpa(result: dict, requested: str, expected_device_name: str | None) -> int:
    try:
        import torch
    except (ImportError, OSError, RuntimeError):
        result["reason"] = "pytorch-unavailable"
        return UNAVAILABLE_OR_FAILED

    result["environment"].update(
        torch=str(torch.__version__),
        torch_cuda=getattr(torch.version, "cuda", None),
        torch_hip=getattr(torch.version, "hip", None),
    )
    maca_version = getattr(torch.version, "maca", None)
    if isinstance(maca_version, str) and re.fullmatch(r"[0-9][A-Za-z0-9.+_-]{0,63}", maca_version):
        result["environment"]["torch_maca"] = maca_version
    operator = getattr(torch.nn.functional, "scaled_dot_product_attention", None)
    if not callable(operator):
        result["reason"] = "sdpa-unavailable"
        return UNAVAILABLE_OR_FAILED

    try:
        device = torch.device(requested)
        if requested != "cpu":
            index = int(requested.removeprefix("cuda:"))
            if not torch.cuda.is_available() or index >= torch.cuda.device_count():
                result["reason"] = "device-unavailable"
                return UNAVAILABLE_OR_FAILED
            name = torch.cuda.get_device_name(index)
            result["environment"]["reported_device_name"] = name
            if expected_device_name and expected_device_name.casefold() not in name.casefold():
                result["reason"] = "device-name-mismatch"
                return UNAVAILABLE_OR_FAILED

        with torch.inference_mode():
            q, k, v = (
                torch.tensor([data], dtype=torch.float16, device=device) for data in (Q, K, V)
            )

            def forward():
                return operator(q, k, v, attn_mask=None, dropout_p=0.0, is_causal=True, scale=SCALE)

            output = forward()
            if not _matches_output(output, device, torch.float16):
                result.update(execution_status="failed", reason="unexpected-output")
                return UNAVAILABLE_OR_FAILED
            # The host copy waits for the result and is used only for comparison.
            actual = output.cpu().tolist()
    except (RuntimeError, OSError, TypeError, ValueError) as error:
        result.update(
            execution_status="failed", reason="sdpa-error", error_type=type(error).__name__
        )
        return UNAVAILABLE_OR_FAILED

    result.update(
        execution_status="completed",
        executed_device=str(output.device),
        comparison=_compare(actual, reference_output()),
    )
    if "benchmark" in result:
        del output
        try:
            with torch.inference_mode():
                _benchmark(result, torch, device, forward)
        except METRIC_ERRORS as error:
            failure = _metric_error("benchmark-context", error)
            result["benchmark"].update(latency=failure, memory=failure)
            result.update(timing_ms=None, peak_memory_bytes=None)
    return int(result["comparison"]["status"] == "failed")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="action", required=True)
    modes.add_parser("reference", help="Emit the standard-library reference, without running SDPA")
    sdpa = modes.add_parser("sdpa", help="Compare PyTorch SDPA on an explicitly selected device")
    sdpa.add_argument(
        "--device", required=True, help="cpu or an explicit cuda index such as cuda:0"
    )
    sdpa.add_argument("--expect-device-name", help="Required substring of the CUDA device name")
    sdpa.add_argument("--benchmark", action="store_true", help="Measure latency and memory on CUDA")
    args = parser.parse_args(argv)
    device = args.device if args.action == "sdpa" else None
    if device is not None:
        if re.fullmatch(r"cpu|cuda:(0|[1-9][0-9]*)", device) is None:
            parser.error("--device must be cpu or cuda:<index>")
        if args.expect_device_name is not None and (
            device == "cpu" or not args.expect_device_name.strip()
        ):
            parser.error("--expect-device-name must be nonblank and used with cuda:<index>")
        if device == "cpu" and args.benchmark:
            parser.error("--benchmark requires cuda:<index>")

    fixture = json.dumps(
        {"case": CASE, "q": Q, "k": K, "v": V}, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    result = {
        "kind": "mxready-sdpa-example",
        "fixture_id": FIXTURE_ID,
        "fixture_sha256": hashlib.sha256(fixture).hexdigest(),
        "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "case": CASE,
        "environment": {
            "python": platform.python_version(),
            "system": platform.system(),
            "architecture": platform.machine(),
        },
        "mode": {None: "reference-only", "cpu": "cpu-sdpa"}.get(device, "device-sdpa"),
        "requested_device": device,
        "executed_device": None,
        "execution_status": "not-run",
        "comparison": {"status": "not-run"},
        "timing_ms": None,
        "peak_memory_bytes": None,
    }
    if device is None:
        result["reference_output_bhld"] = reference_output()
        status = 0
    else:
        if args.benchmark:
            result["benchmark"] = {
                "scope": "sdpa-forward-with-resident-inputs",
                "warmup_runs": BENCHMARK_WARMUP,
                "timed_runs": BENCHMARK_REPEATS,
                "latency": {"status": "not-run", "reason": "numerical-execution-incomplete"},
                "memory": {"status": "not-run", "reason": "numerical-execution-incomplete"},
            }
        status = _run_sdpa(result, device, args.expect_device_name)
    print(json.dumps(result, ensure_ascii=False, allow_nan=False))
    return status


if __name__ == "__main__":
    raise SystemExit(main())
