from __future__ import annotations

from pathlib import Path

import pytest

from mxready.errors import MxReadyError
from mxready.models import Severity
from mxready.scanning.rule_loader import load_rule_catalog


def test_rule_catalog_is_versioned_strict_and_unique() -> None:
    catalog = load_rule_catalog(Path("src/mxready/resources/rules/v1"))

    # 改规则必须同步升 ruleset_version：digest 会随内容变化，旧报告靠版本号区分口径。
    assert catalog.version == "8"
    # 规则条目的黄金副本在 test_core_rules.py::EXPECTED_RULES，这里不再重复钉数量，
    # 否则每加一条规则都要改两处，两处必然漂移。
    assert catalog.rules
    assert len({rule.id for rule in catalog.rules}) == len(catalog.rules)
    assert [rule.id for rule in catalog.rules[:4]] == [
        "MXR-TOOLCHAIN-001",
        "MXR-TOOLCHAIN-002",
        "MXR-PATH-001",
        "MXR-PYTORCH-001",
    ]
    assert catalog.rules[0].severity is Severity.BLOCKER
    assert all(rule.recommendation for rule in catalog.rules)
    assert all(
        reference.url.startswith("https://")
        for rule in catalog.rules
        for reference in rule.references
    )


def test_invalid_rule_set_fails_with_stable_error() -> None:
    with pytest.raises(MxReadyError) as error:
        load_rule_catalog(Path("tests/fixtures/rules"))

    assert error.value.code == "RULESET_INVALID"


@pytest.mark.parametrize(
    "rule_document",
    [
        """
- id: MXR-TEST-001
  version: 1
  title: Invalid regex
  category: test
  severity: warning
  file_globs: ["**/*.py"]
  patterns:
    - type: regex
      expression: "["
  message: Invalid
  recommendation: Review it.
  references:
    - title: Primary
      url: https://example.com/docs
""",
        """
- id: MXR-TEST-001
  version: 1
  title: Insecure reference
  category: test
  severity: warning
  file_globs: ["**/*.py"]
  patterns:
    - type: fact
      name: uses_test
      equals: true
  message: Invalid
  recommendation: Review it.
  references:
    - title: Primary
      url: http://example.com/docs
""",
        """
- id: MXR-TEST-001
  version: 1
  title: Unknown field
  category: test
  severity: warning
  file_globs: ["**/*.py"]
  patterns:
    - type: dependency
      name: torch
  message: Invalid
  recommendation: Review it.
  references:
    - title: Primary
      url: https://example.com/docs
  unexpected_field: true
""",
    ],
)
def test_invalid_regex_reference_or_unknown_field_is_rejected(
    tmp_path: Path,
    rule_document: str,
) -> None:
    _write_catalog(tmp_path, rule_document)

    with pytest.raises(MxReadyError) as error:
        load_rule_catalog(tmp_path)

    assert error.value.code == "RULESET_INVALID"


def test_duplicate_rule_ids_are_rejected(tmp_path: Path) -> None:
    rule = """
- id: MXR-TEST-001
  version: 1
  title: Duplicate
  category: test
  severity: info
  file_globs: ["**/*.py"]
  patterns:
    - type: dependency
      name: torch
  message: Duplicate
  recommendation: Review it.
  references:
    - title: Primary
      url: https://example.com/docs
"""
    _write_catalog(tmp_path, rule + rule)

    with pytest.raises(MxReadyError) as error:
        load_rule_catalog(tmp_path)

    assert error.value.code == "RULESET_INVALID"


def test_rule_definition_accepts_updated_and_confidence(tmp_path: Path) -> None:
    _write_catalog(
        tmp_path,
        """
- id: MXR-TEST-001
  version: 1
  title: Versioned
  category: test
  severity: info
  file_globs: ["**/*.py"]
  patterns:
    - type: dependency
      name: torch
  message: Versioned
  recommendation: Review it.
  references:
    - title: Primary
      url: https://example.com/docs
  updated: "2026-08-01"
  confidence: needs-review
""",
    )

    catalog = load_rule_catalog(tmp_path)

    assert catalog.rules[0].updated == "2026-08-01"
    assert catalog.rules[0].confidence == "needs-review"


def test_rule_definition_rejects_invalid_updated_date(tmp_path: Path) -> None:
    _write_catalog(
        tmp_path,
        """
- id: MXR-TEST-001
  version: 1
  title: Versioned
  category: test
  severity: info
  file_globs: ["**/*.py"]
  patterns:
    - type: dependency
      name: torch
  message: Versioned
  recommendation: Review it.
  references:
    - title: Primary
      url: https://example.com/docs
  updated: "2026/08/01"
""",
    )

    with pytest.raises(MxReadyError) as error:
        load_rule_catalog(tmp_path)

    assert error.value.code == "RULESET_INVALID"


def test_extra_directory_merges_new_rules(tmp_path: Path) -> None:
    base = tmp_path / "base"
    extra = tmp_path / "extra"
    _write_catalog(
        base,
        _rule_document("MXR-TEST-001", "Base rule"),
    )
    _write_catalog(
        extra,
        _rule_document("MXR-TEST-002", "Extra rule"),
    )

    catalog = load_rule_catalog(base, extra_directory=extra)

    assert {rule.id for rule in catalog.rules} == {"MXR-TEST-001", "MXR-TEST-002"}
    assert catalog.extra_version == "test"
    assert catalog.digest != load_rule_catalog(base).digest
    assert catalog.digest == load_rule_catalog(base, extra_directory=extra).digest


def test_extra_directory_identical_rule_is_allowed(tmp_path: Path) -> None:
    base = tmp_path / "base"
    extra = tmp_path / "extra"
    document = _rule_document("MXR-TEST-001", "Shared rule")
    _write_catalog(base, document)
    _write_catalog(extra, document)

    catalog = load_rule_catalog(base, extra_directory=extra)

    assert len(catalog.rules) == 1
    assert catalog.rules[0].id == "MXR-TEST-001"


def test_extra_directory_conflicting_rule_is_rejected(tmp_path: Path) -> None:
    base = tmp_path / "base"
    extra = tmp_path / "extra"
    _write_catalog(base, _rule_document("MXR-TEST-001", "Base title"))
    _write_catalog(extra, _rule_document("MXR-TEST-001", "Conflicting title"))

    with pytest.raises(MxReadyError) as error:
        load_rule_catalog(base, extra_directory=extra)

    assert error.value.code == "RULESET_INVALID"


@pytest.mark.parametrize(
    "invalid_url",
    [
        "http://docs.pytorch.org",
        "https://docs.pytorch.org:443",
        "https://docs.pytorch.org:",
        "https:///docs.pytorch.org",
        "https://docs.pytorch.org/invalid path",
    ],
)
def test_compatible_alternatives_load_and_reject_insecure_references(
    tmp_path: Path, invalid_url: str
) -> None:
    valid_rule = """
- id: MXR-TEST-001
  version: 1
  title: Compatible alt
  category: dependency
  severity: warning
  file_globs: ["**/*.py"]
  patterns:
    - type: dependency
      name: flash-attn
  message: Check dependency.
  recommendation: Review it.
  references:
    - title: Primary
      url: https://example.com/docs
  compatible_alternatives:
    - operator: torch.nn.functional.scaled_dot_product_attention
      summary: Standard PyTorch attention operator.
      applies_when: Standard attention without custom packing.
      caveat: Verify numeric parity on target hardware.
      reference:
        title: PyTorch SDPA
        url: "https://docs.pytorch.org/docs/stable/generated/torch.nn.functional.scaled_dot_product_attention.html"
"""
    _write_catalog(tmp_path, valid_rule)
    catalog = load_rule_catalog(tmp_path)
    assert len(catalog.rules[0].compatible_alternatives) == 1
    assert (
        catalog.rules[0].compatible_alternatives[0].operator
        == "torch.nn.functional.scaled_dot_product_attention"
    )

    insecure_rule = valid_rule.replace(
        "https://docs.pytorch.org/docs/stable/generated/torch.nn.functional.scaled_dot_product_attention.html",
        invalid_url,
    )
    _write_catalog(tmp_path, insecure_rule)
    with pytest.raises(MxReadyError) as error:
        load_rule_catalog(tmp_path)
    assert error.value.code == "RULESET_INVALID"


def _rule_document(rule_id: str, title: str) -> str:
    return f"""
- id: {rule_id}
  version: 1
  title: {title}
  category: test
  severity: info
  file_globs: ["**/*.py"]
  patterns:
    - type: dependency
      name: torch
  message: {title}
  recommendation: Review it.
  references:
    - title: Primary
      url: https://example.com/docs
"""


def _write_catalog(directory: Path, rule_document: str) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "manifest.yml").write_text(
        "\n".join(
            [
                'schema_version: "1.0"',
                'ruleset_version: "test"',
                "rule_files: [core.yml]",
            ]
        ),
        encoding="utf-8",
    )
    (directory / "core.yml").write_text(rule_document, encoding="utf-8")
