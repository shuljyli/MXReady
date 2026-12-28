import json

from mxready.cli.scan_repository import main

_REPO_URL = "https://github.com/example/migration-fixture"
_WARP_RULE = "MXR-WARP-001"
_TOOLCHAIN_RULE = "MXR-TOOLCHAIN-001"


def _scan_args(source, output):
    return [
        str(source),
        "--repo-url",
        _REPO_URL,
        "--commit",
        "a" * 40,
        "--output",
        str(output),
    ]


def _report(output):
    return json.loads(next(output.glob("*.json")).read_text(encoding="utf-8"))


def test_source_blocker_and_flash_attention_keep_operator_guidance(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    (source / "kernel.cu").write_text("int lane = threadIdx.x & 0x1f;\n", encoding="utf-8")
    (source / "requirements.txt").write_text("flash-attn==2.7.4\n", encoding="utf-8")
    (source / "attention.py").write_text(
        "from flash_attn import flash_attn_func, flash_attn_varlen_func\n"
        "out = flash_attn_func(q, k, v)\n"
        "packed = flash_attn_varlen_func(q, k, v, cu_seqlens)\n",
        encoding="utf-8",
    )
    output = tmp_path / "report"

    assert main(_scan_args(source, output)) == 2

    report = _report(output)
    assert report["static_status"] == "blocked"
    assert report["verification_status"] == "not-run"
    findings = {finding["rule_id"]: finding for finding in report["findings"]}
    warp = findings[_WARP_RULE]
    assert warp["severity"] == "blocker"
    assert warp["count"] == 1
    assert warp["evidence"] == "int lane = threadIdx.x & 0x1f;"
    assert any(
        "warpSize" in candidate["applies_when"] for candidate in warp["compatible_alternatives"]
    )
    assert not findings["MXR-DEPENDENCY-001"]["compatible_alternatives"]
    (sdpa,) = [
        candidate
        for candidate in findings["MXR-ATTENTION-001"]["compatible_alternatives"]
        if candidate["operator"] == "torch.nn.functional.scaled_dot_product_attention"
    ]
    assert "掩码语义" in sdpa["applies_when"]
    for qualification in ("dropout_p=0", "因果掩码的对齐方向"):
        assert qualification in sdpa["caveat"]
    review = findings["MXR-ATTENTION-002"]
    assert not review["compatible_alternatives"]
    assert "cu_seqlens" in review["recommendation"]


def test_comments_and_docstrings_only_are_non_blocking(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    (source / "kernel.cu").write_text("// int lane = threadIdx.x & 31;\n", encoding="utf-8")
    (source / "notes.py").write_text(
        '"""Example: subprocess.run(["nvcc", "kernel.cu"])"""\n', encoding="utf-8"
    )
    output = tmp_path / "report"

    assert main(_scan_args(source, output)) == 0

    report = _report(output)
    assert report["summary"]["blocker_count"] == 0
    by_rule = {finding["rule_id"]: finding for finding in report["findings"]}
    assert by_rule[_WARP_RULE]["severity"] == by_rule[_TOOLCHAIN_RULE]["severity"] == "info"
    assert "注释" in by_rule[_WARP_RULE]["message"]
    assert "文档字符串" in by_rule[_TOOLCHAIN_RULE]["message"]
    assert any(item["code"] == "COMMENT_DEMOTION" for item in report["analysis_warnings"])


def test_mixed_code_and_comment_occurrences_keep_separate_counts_and_evidence(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    lines = [
        "// int old_lane = threadIdx.x & 31;",
        "int lane_a = threadIdx.x & 0x1f;",
        "/* #define WARP_SIZE 32 */",
        "int lane_b = threadIdx.x % 32;",
    ]
    (source / "kernel.cu").write_text("\n".join(lines) + "\n", encoding="utf-8")
    output = tmp_path / "report"

    assert main(_scan_args(source, output)) == 2

    report = _report(output)
    assert report["summary"]["blocker_count"] == 1
    groups = {f["severity"]: f for f in report["findings"] if f["rule_id"] == _WARP_RULE}
    assert set(groups) == {"blocker", "info"}
    for severity, offsets in [("info", [0, 2]), ("blocker", [1, 3])]:
        assert groups[severity]["count"] == 2
        assert [
            (item["line_start"], item["line_end"], item["evidence"])
            for item in groups[severity]["occurrences"]
        ] == [(index + 1, index + 1, lines[index]) for index in offsets]
    assert groups["blocker"]["compatible_alternatives"]


def test_strict_baseline_rejects_an_old_ruleset_version_with_same_tool_and_digest(tmp_path, capsys):
    source = tmp_path / "source"
    source.mkdir()
    (source / "kernel.cu").write_text("int lane = threadIdx.x % 32;\n", encoding="utf-8")
    before = tmp_path / "before"
    assert main(_scan_args(source, before)) == 2
    current_baseline = next(before.glob("*.json"))
    report = _report(before)
    assert report["ruleset_digest"].startswith("sha256:")

    def compare(output, baseline):
        return main(
            [*_scan_args(source, output), "--fail-on", "new-blockers", "--baseline", str(baseline)]
        )

    after = tmp_path / "after"
    assert compare(after, current_baseline) == 0
    assert _report(after)["summary"]["blocker_count"] == 1
    assert "New or increased blocker groups: 0" in capsys.readouterr().out

    # Hold the engine version and digest fixed to exercise the ruleset-version check itself.
    report["ruleset_version"] = "6"
    older = tmp_path / "older.json"
    older.write_text(json.dumps(report), encoding="utf-8")
    rejected = tmp_path / "rejected"
    assert compare(rejected, older) == 1
    assert "Baseline analysis conditions differ" in capsys.readouterr().err
    assert not rejected.exists()
