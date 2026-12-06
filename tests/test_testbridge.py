import json
from pathlib import Path

import pytest

from testbridge.cli import main
from testbridge.contracts import Observations
from testbridge.diagnose import diagnose

FIXTURES = Path(__file__).resolve().parents[1] / "examples" / "testbridge"


def load(name):
    return Observations.model_validate_json((FIXTURES / f"{name}.json").read_bytes())


def test_passing_fixture():
    report = diagnose(load("passing"))
    assert report.status == "passed"
    assert report.findings == []
    assert report.observations.source == "fixture"


def test_broken_reload_preserves_evidence_and_matches_rule():
    observations = load("broken_reload")
    report = diagnose(observations)
    assert report.status == "failed"
    assert report.observations == observations
    finding = report.findings[0]
    assert finding.failed_check_ids == ["reload_returns_note"]
    assert finding.related_passed_check_ids == ["save_creates_file", "file_contains_note"]
    assert finding.rule_id == "notes.reload_after_verified_write"
    assert "NotesStore.load" in finding.investigation_target
    assert "resolved paths" in finding.recommended_next_check
    assert report == diagnose(observations)


@pytest.mark.parametrize("outcome", ["skipped", "error", "not_run", "failed", None])
def test_rule_does_not_infer_when_prerequisite_missing(outcome):
    observations = load("broken_reload").model_dump()
    if outcome is None:
        observations["checks"].pop(1)
    else:
        observations["checks"][1]["outcome"] = outcome
    report = diagnose(Observations.model_validate(observations))
    assert not report.findings
    assert "reload_returns_note" in report.undiagnosed_failed_check_ids
    assert report.status != "passed"


def test_empty_run_is_incomplete():
    data = load("passing").model_dump()
    data["checks"] = []
    assert diagnose(Observations.model_validate(data)).status == "incomplete"
    data["expected_check_ids"] = []
    assert diagnose(Observations.model_validate(data)).status == "incomplete"


def test_internship_diagnosis_requires_related_passing_checks():
    ids = [
        "internship.current_nz_only",
        "internship.original_link_and_employer",
        "internship.requirements_from_description",
    ]
    data = {
        "source": "fixture",
        "run_id": "internship",
        "snapshot_digest": "fixture",
        "expected_check_ids": ids,
        "checks": [
            {"id": name, "outcome": "passed" if i < 2 else "failed"} for i, name in enumerate(ids)
        ],
    }
    report = diagnose(Observations.model_validate(data))
    assert report.status == "failed"
    assert report.findings[0].rule_id == "internship.description_requirements"
    assert report.findings[0].related_passed_check_ids == ids[:2]
    data["checks"][0]["outcome"] = "not_run"
    assert not diagnose(Observations.model_validate(data)).findings


def test_cli_outputs_reproducible_json(capsys, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    for _ in range(2):
        assert main(["diagnose", str(FIXTURES / "broken_reload.json")]) == 0
        output = capsys.readouterr().out
        assert json.loads(output)["status"] == "failed"
        if _ == 0:
            first = output
        else:
            assert output == first


def test_duplicate_ids_are_rejected(tmp_path, capsys):
    data = load("passing").model_dump()
    data["checks"].append(data["checks"][0])
    path = tmp_path / "bad.json"
    path.write_text(json.dumps(data))
    assert main(["diagnose", str(path)]) == 2
    assert "unique" in capsys.readouterr().err
