import json

from typer.testing import CliRunner

from codex_orchestrator.cli import app
from codex_orchestrator.context_metrics import measure_prompt
from codex_orchestrator.run_store import Run, run_directory
from codex_orchestrator.worker_runtime import prompt_digest


def example_prompt():
    repeated = "Keep the approved boundary; café data must remain private."
    payload = {
        "worker_spec": {"criteria": [repeated]},
        "assignment_context": {"metadata": {"requirements": {"R1": repeated}}, "resources": []},
    }
    return "Instructions\n" + json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def test_measurement_is_exact_and_does_not_expose_values():
    prompt = example_prompt()
    report = measure_prompt(prompt)
    assert sum(report["category_bytes"].values()) == len(prompt.encode("utf-8"))
    assert report["prompt_bytes"] == len(prompt.encode("utf-8"))
    assert report["exact_duplicate_value_bytes"] > 32
    assert len(report["exact_duplicate_groups"]) == 1
    assert "café" not in json.dumps(report, ensure_ascii=False)
    assert report["category_bytes"]["context.requirements"] > 0


def test_context_audit_reads_attempts_without_mutating_checkpoints(approved_session):
    source, _ = approved_session
    prompt = example_prompt()
    directory = run_directory(source.with_suffix(".design.json"))
    saved = directory / "attempt" / "run.json"
    run = Run(
        id="attempt",
        task_id="T1",
        agent_id="worker",
        revision=1,
        prompt=prompt,
        prompt_digest=prompt_digest(prompt),
    )
    run.save(saved)
    before = saved.read_bytes()
    result = CliRunner().invoke(app, ["cycle", "context-audit", str(source), "--task", "T1"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.output)["attempts"][0]["prompt_bytes"] == len(prompt.encode())
    assert saved.read_bytes() == before
    run.prompt += " "
    run.save(saved)
    result = CliRunner().invoke(app, ["cycle", "context-audit", str(source)])
    assert "digest does not match" in result.output
