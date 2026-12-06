import json

import pytest

from codex_orchestrator.adaptive_benchmark import reported_baseline


def test_reported_phases_are_validated_and_separate(tmp_path):
    path = tmp_path / "direct.json"
    path.write_text(
        json.dumps(
            {
                "build_and_test": {
                    "cached_input": 915712,
                    "uncached_input": 41490,
                    "output": 13113,
                    "total": 970315,
                },
                "packaging": {
                    "cached_input": 84992,
                    "uncached_input": 54949,
                    "output": 352,
                    "total": 140293,
                },
            }
        )
    )
    report = reported_baseline(path)
    assert report["total_tokens"] == 1110608
    assert report["build_and_test_tokens"] == 970315
    assert "User-reported" in report["provenance"]


def test_reported_summary_rejects_inconsistent_counters(tmp_path):
    path = tmp_path / "direct.json"
    path.write_text(
        json.dumps(
            {
                "build_and_test": {
                    "cached_input": 100,
                    "uncached_input": 20,
                    "output": 5,
                    "total": 100,
                }
            }
        )
    )
    with pytest.raises(ValueError, match="Reported total"):
        reported_baseline(path)
