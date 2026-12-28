from __future__ import annotations

import importlib.util
import json
import math
import subprocess
import sys
import weakref
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest

EXAMPLE = (
    Path(__file__).resolve().parents[2] / "examples/verification/flash-attention-sdpa/check.py"
)


@pytest.fixture
def check():
    spec = importlib.util.spec_from_file_location("sdpa_example", EXAMPLE)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_reference_cli_uses_no_site_packages_and_has_independent_anchors(tmp_path):
    run = subprocess.run(
        [sys.executable, "-I", "-S", str(EXAMPLE), "reference"],
        cwd=tmp_path,
        capture_output=True,
        check=False,
        text=True,
        timeout=20,
    )
    assert run.returncode == 0, run.stderr
    result = json.loads(run.stdout)
    assert result["mode"] == "reference-only"
    assert result["execution_status"] == "not-run"
    assert result["executed_device"] is None
    assert result["comparison"]["status"] == "not-run"
    assert result["case"]["shape_bhld"] == [1, 2, 3, 64]
    assert len(result["fixture_sha256"]) == len(result["script_sha256"]) == 64
    values = result["reference_output_bhld"]
    assert len(values) == 1
    assert len(values[0]) == 2
    assert all(len(row) == 64 for head in values[0] for row in head)
    # Causal position zero has a single visible key, so it gives V[0] exactly.
    assert values[0][0][0] == [1.0, -1.0, 0.5, 2.0] * 16
    assert values[0][1][0] == [-1.0, 2.0, 1.0, 0.5] * 16
    # Head 0, position 1 sees logits (1, -1), but never the third value.
    assert values[0][0][1][0] == pytest.approx((math.e**2 + 3) / (math.e**2 + 1))
    # Head 0, position 2 sees logits (0, 1, -1), which also checks the final causal row.
    assert values[0][0][2][0] == pytest.approx(
        (1 + 3 * math.e - 2 / math.e) / (1 + math.e + 1 / math.e)
    )


def test_sdpa_requires_explicit_device(check):
    with pytest.raises(SystemExit) as raised:
        check.main(["sdpa"])
    assert raised.value.code == 2


def test_missing_pytorch_keeps_execution_unclaimed(check, monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "torch", None)
    assert check.main(["sdpa", "--device", "cpu"]) == 3
    result = json.loads(capsys.readouterr().out)
    assert result["mode"] == "cpu-sdpa"
    assert result["execution_status"] == "not-run"
    assert result["executed_device"] is None
    assert result["reason"] == "pytorch-unavailable"
    assert result["comparison"]["status"] == "not-run"


def fake_torch(monkeypatch, check, *, device="cpu", available=True, change=None):
    calls = []
    output = check.reference_output()
    if change is not None:
        output[0][0][0][0] = change

    def tensor(values, *, dtype, device):
        calls.append(("tensor", values, dtype, device))
        return SimpleNamespace(device=device, dtype=dtype)

    def sdpa(q, k, v, **options):
        calls.append(("sdpa", (q, k, v), options))
        return SimpleNamespace(
            device=device, dtype="float16", shape=(1, 2, 3, 64), cpu=lambda: output_tensor
        )

    output_tensor = SimpleNamespace(tolist=lambda: output)
    torch = SimpleNamespace(
        __version__="mock-only",
        version=SimpleNamespace(cuda=None, hip=None),
        cuda=SimpleNamespace(
            is_available=lambda: available,
            device_count=lambda: 1,
            get_device_name=lambda _: "Synthetic device",
        ),
        device=lambda selected: selected,
        float16="float16",
        tensor=tensor,
        nn=SimpleNamespace(functional=SimpleNamespace(scaled_dot_product_attention=sdpa)),
        inference_mode=nullcontext,
    )
    monkeypatch.setitem(sys.modules, "torch", torch)
    return calls


@pytest.mark.parametrize(
    ("change", "code", "status"),
    [(None, 0, "passed"), (1.5, 1, "failed"), (float("nan"), 1, "failed")],
)
def test_sdpa_exit_codes_and_mismatch_measurement(check, monkeypatch, capsys, change, code, status):
    calls = fake_torch(monkeypatch, check, change=change)
    assert check.main(["sdpa", "--device", "cpu"]) == code
    result = json.loads(capsys.readouterr().out)
    assert result["mode"] == "cpu-sdpa"
    assert result["execution_status"] == "completed"
    assert result["executed_device"] == "cpu"
    comparison = result["comparison"]
    assert comparison["status"] == status
    assert comparison["mismatched_values"] == (0 if change is None else 1)
    if change == 1.5:
        assert comparison["max_absolute_error"] == pytest.approx(0.5)
        assert comparison["max_relative_error"] == pytest.approx(0.5)
    if change is not None and math.isnan(change):
        assert comparison["nonfinite_values"] == 1
        assert comparison["max_absolute_error"] is None
    assert [call[2:] for call in calls[:3]] == [("float16", "cpu")] * 3
    assert calls[3][2] == {"attn_mask": None, "dropout_p": 0.0, "is_causal": True, "scale": 0.125}


@pytest.mark.parametrize(
    ("device", "available", "extra", "expected"),
    [
        ("cuda:0", False, [], "device-unavailable"),
        ("cuda:1", True, [], "device-unavailable"),
        ("cuda:0", True, ["--expect-device-name", "C500"], "device-name-mismatch"),
    ],
)
def test_unavailable_or_wrong_device_never_calls_torch(
    check, monkeypatch, capsys, device, available, extra, expected
):
    calls = fake_torch(monkeypatch, check, available=available)
    assert check.main(["sdpa", "--device", device, *extra]) == 3
    result = json.loads(capsys.readouterr().out)
    assert result["mode"] == "device-sdpa"
    assert result["requested_device"] == device
    assert result["executed_device"] is None
    assert result["execution_status"] == "not-run"
    assert result["comparison"]["status"] == "not-run"
    assert result["reason"] == expected
    assert not calls


def test_unexpected_cpu_output_does_not_claim_device_execution(check, monkeypatch, capsys):
    fake_torch(monkeypatch, check, device="cpu")
    assert check.main(["sdpa", "--device", "cuda:0"]) == 3
    result = json.loads(capsys.readouterr().out)
    assert result["execution_status"] == "failed"
    assert result["reason"] == "unexpected-output"
    assert result["executed_device"] is None
    assert result["comparison"]["status"] == "not-run"


def test_explicit_device_is_forwarded_and_reported(check, monkeypatch, capsys):
    calls = fake_torch(monkeypatch, check, device="cuda:0")
    assert check.main(["sdpa", "--device", "cuda:0", "--expect-device-name", "synthetic"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["mode"] == "device-sdpa"
    assert result["execution_status"] == "completed"
    assert result["executed_device"] == "cuda:0"
    assert result["environment"]["reported_device_name"] == "Synthetic device"
    assert [call[2:] for call in calls[:3]] == [("float16", "cuda:0")] * 3
    assert "benchmark" not in result
    assert result["timing_ms"] is result["peak_memory_bytes"] is None


def test_operator_error_keeps_execution_unclaimed(check, monkeypatch, capsys):
    fake_torch(monkeypatch, check)

    def unsupported(*_args, **_kwargs):
        raise NotImplementedError

    sys.modules["torch"].nn.functional.scaled_dot_product_attention = unsupported
    assert check.main(["sdpa", "--device", "cpu"]) == 3
    result = json.loads(capsys.readouterr().out)
    assert result["reason"] == "sdpa-error"
    assert result["error_type"] == "NotImplementedError"
    assert result["execution_status"] == "failed"
    assert result["executed_device"] is None
    assert result["comparison"]["status"] == "not-run"


def fake_benchmark(check, monkeypatch, *, change=None):
    calls = fake_torch(monkeypatch, check, device="cuda:1", change=change)
    torch = sys.modules["torch"]
    torch.cuda.device_count = lambda: 2

    def observe(operation, value=None):
        def call(device):
            calls.append((operation, device))
            return value

        return call

    torch.cuda.synchronize = observe("sync")
    torch.cuda.memory_allocated = observe("baseline", 1024)
    torch.cuda.reset_peak_memory_stats = observe("reset")
    peaks = iter((1024, 1536))

    def peak(device):
        calls.append(("peak", device))
        return next(peaks)

    torch.cuda.max_memory_allocated = peak
    clock = iter(
        value
        for index in range(1, check.BENCHMARK_REPEATS + 1)
        for value in (index * 1_000_000, index * 1_001_000)
    )

    def tick():
        calls.append(("clock",))
        return next(clock)

    monkeypatch.setattr(check, "perf_counter_ns", tick)
    return calls, torch.cuda


def test_cuda_benchmark_boundaries_and_statistics(check, monkeypatch, capsys):
    calls, _ = fake_benchmark(check, monkeypatch)
    sys.modules["torch"].version.maca = "3.3.1"
    assert check.main(["sdpa", "--device", "cuda:1", "--benchmark"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["comparison"]["status"] == "passed"
    assert result["benchmark"]["latency"]["status"] == "measured"
    assert result["benchmark"]["memory"] == {
        "status": "measured",
        "baseline_allocated_bytes": 1024,
        "peak_delta_bytes": 512,
    }
    assert result["timing_ms"] == pytest.approx({"min": 0.001, "median": 0.0105, "max": 0.02})
    assert result["peak_memory_bytes"] == 1536
    assert result["environment"]["torch_maca"] == "3.3.1"
    assert result["benchmark"]["warmup_runs"] == 5
    assert result["benchmark"]["timed_runs"] == 20

    names = [event[0] for event in calls]
    assert names == (
        ["tensor"] * 3
        + ["sdpa", "sync"]
        + ["sdpa"] * 5
        + ["sync"]
        + ["clock", "sdpa", "sync", "clock"] * 20
        + ["sync", "baseline", "reset", "peak", "sdpa", "sync", "peak"]
    )
    assert all(
        event[1] == "cuda:1" for event in calls if event[0] in {"sync", "baseline", "reset", "peak"}
    )


@pytest.mark.parametrize(
    ("operation", "fault", "metric", "state", "step"),
    [
        ("synchronize", "missing", "latency", "unsupported", "synchronize"),
        ("reset_peak_memory_stats", "unsupported", "memory", "unsupported", "reset-peak"),
        ("max_memory_allocated", "error", "memory", "failed", "read-peak"),
        ("max_memory_allocated", "stale", "memory", "failed", "reset-peak"),
        ("memory_allocated", "empty", "memory", "unsupported", "read-baseline"),
    ],
)
def test_optional_metric_failure_preserves_numerical_result(
    check, monkeypatch, capsys, operation, fault, metric, state, step
):
    _, cuda = fake_benchmark(check, monkeypatch)
    attempts = 0

    def fail(_device):
        nonlocal attempts
        attempts += 1
        if fault == "empty":
            return 0
        if fault == "stale":
            return 2048
        if fault == "unsupported":
            raise NotImplementedError
        if operation == "max_memory_allocated" and attempts == 1:
            return 1024
        raise RuntimeError("metrics not available")

    setattr(cuda, operation, None if fault == "missing" else fail)
    assert check.main(["sdpa", "--device", "cuda:1", "--benchmark"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["comparison"]["status"] == "passed"
    assert result["execution_status"] == "completed"
    assert result["benchmark"][metric]["status"] == state
    assert result["benchmark"][metric]["step"] == step
    assert result["peak_memory_bytes"] is None
    if operation == "synchronize":
        assert result["benchmark"]["memory"]["status"] == "unsupported"
        assert result["timing_ms"] is None
    else:
        assert result["benchmark"]["latency"]["status"] == "measured"


def test_failed_latency_still_measures_memory_with_tolerance_failure(check, monkeypatch, capsys):
    calls, cuda = fake_benchmark(check, monkeypatch, change=1.5)
    synchronize = cuda.synchronize
    memory_allocated = cuda.memory_allocated
    functional = sys.modules["torch"].nn.functional
    sdpa = functional.scaled_dot_product_attention
    outputs = []

    class TrackedOutput:
        pass

    def tracked_sdpa(*args, **kwargs):
        output = TrackedOutput()
        vars(output).update(vars(sdpa(*args, **kwargs)))
        outputs.append(weakref.ref(output))
        return output

    def baseline(device):
        assert all(output() is None for output in outputs)
        return memory_allocated(device)

    def sync(device):
        synchronize(device)
        if [event[0] for event in calls].count("sync") == 3:
            raise RuntimeError("timed synchronization failed")

    cuda.synchronize = sync
    cuda.memory_allocated = baseline
    functional.scaled_dot_product_attention = tracked_sdpa
    assert check.main(["sdpa", "--device", "cuda:1", "--benchmark"]) == 1
    result = json.loads(capsys.readouterr().out)
    assert result["comparison"]["status"] == "failed"
    assert result["benchmark"]["latency"]["status"] == "failed"
    assert result["benchmark"]["memory"]["status"] == "measured"
    assert result["timing_ms"] is None
    assert result["peak_memory_bytes"] == 1536


def test_benchmark_does_not_run_without_available_cuda(check, monkeypatch, capsys):
    calls = fake_torch(monkeypatch, check, available=False)
    assert check.main(["sdpa", "--device", "cuda:0", "--benchmark"]) == 3
    result = json.loads(capsys.readouterr().out)
    assert result["executed_device"] is None
    assert result["benchmark"]["latency"]["status"] == "not-run"
    assert result["benchmark"]["memory"]["status"] == "not-run"
    assert not calls


def test_benchmark_is_a_cuda_opt_in(check, monkeypatch, capsys):
    calls = fake_torch(monkeypatch, check)
    with pytest.raises(SystemExit) as raised:
        check.main(["sdpa", "--device", "cpu", "--benchmark"])
    assert raised.value.code == 2
    assert not calls
    assert check.main(["sdpa", "--device", "cpu"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert "benchmark" not in result
    assert result["timing_ms"] is result["peak_memory_bytes"] is None
