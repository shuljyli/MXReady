from pathlib import Path
from runpy import run_path


def test_reviewed_source_excerpts_have_no_labeled_regressions():
    namespace = run_path(str(Path("scripts/evaluate_rule_corpus.py")))
    result = namespace["evaluate"](Path("tests/fixtures/corpus/reviewed.json"))
    assert result["upstream_cases"] >= 30
    assert result["upstream_projects"] >= 5
    assert result["cases"] > result["upstream_cases"]
    for field in namespace["_FAILURE_FIELDS"]:
        assert result[field] == []
