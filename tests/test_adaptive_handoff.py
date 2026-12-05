from types import SimpleNamespace

from codex_orchestrator import adaptive_handoff, worker_runtime
from codex_orchestrator.adaptive_plan import policy_path


def test_only_declared_verified_producer_evidence_is_shared(tmp_path, monkeypatch):
    source = tmp_path / "source.json"
    policy_path(source).touch()
    state = SimpleNamespace(source_file=str(source), revisions=[object()])
    verified = SimpleNamespace(id="good", task_id="T1", verified=True, prompt_digest="hash")
    unrelated = SimpleNamespace(id="other", task_id="T3", verified=True, prompt_digest="hash")
    monkeypatch.setattr(
        adaptive_handoff, "latest_runs", lambda *a: {"T1": verified, "T3": unrelated}
    )
    import codex_orchestrator.recovery_brief as recovery_brief

    monkeypatch.setattr(recovery_brief, "safe_folder", lambda path, run_id: tmp_path / run_id)
    monkeypatch.setattr(
        worker_runtime,
        "saved_context",
        lambda run, folder: SimpleNamespace(
            metadata={"public_source_evidence": {"source": run.id}}
        ),
    )
    a = SimpleNamespace(kind="task_output", status="included", source_run_id="good")
    b = SimpleNamespace(kind="task_output", status="excluded", source_run_id="other")
    result = adaptive_handoff.upstream_observations(state, source, [a, a, b])
    assert len(result) == 1 and result[0]["producer_run"] == "good"
