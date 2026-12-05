import pytest
from test_execution import design as design
from typer.testing import CliRunner

from codex_orchestrator import network_access
from codex_orchestrator.cli import app
from codex_orchestrator.context_builder import build_context
from codex_orchestrator.coordination_store import design_fingerprint
from codex_orchestrator.network_probe import SourceObservation

URL = "https://careers.example.com/jobs/"


def test_approval_is_explicit_and_revision_bound(design):
    state, path = design
    state.phase, state.approved_revision = "approved", 1
    state.save(path)
    revision = design_fingerprint(state)
    with pytest.raises(ValueError, match="Explicit approval"):
        network_access.approve(path, "implement", [URL])
    saved = network_access.approve(
        path, "implement", [URL], confirmed=True, expected_revision=revision
    )
    assert network_access.approval_for(state, path, "implement") == saved
    state.revisions[-1].design.overview += " Changed"
    assert network_access.approval_for(state, path, "implement") is None


def test_cli_rejection_saves_nothing(design):
    state, path = design
    state.phase, state.approved_revision = "approved", 1
    state.save(path)
    result = CliRunner().invoke(
        app, ["network", "approve", state.source_file, "implement", "--url", URL], input="n\n"
    )
    assert result.exit_code == 0, result.output
    assert not network_access.settings_path(path).exists()


def test_connectivity_failure_blocks_context_then_retry_supplies_observation(design, monkeypatch):
    from time import time

    state, path = design
    state.phase, state.approved_revision = "approved", 1
    state.save(path)
    task = state.revisions[-1].design.tasks[0]
    network_access.approve(
        path, task.id, [URL], confirmed=True, expected_revision=design_fingerprint(state)
    )
    with pytest.raises(ValueError, match="network check"):
        build_context(state, task, path).require_ready()
    monkeypatch.setattr(
        network_access,
        "observe",
        lambda url, **kw: SourceObservation(
            url=url, observed_at=time(), status="blocked", note="DNS resolution failed."
        ),
    )
    network_access.check(path, task.id)
    with pytest.raises(ValueError, match="DNS resolution failed"):
        build_context(state, task, path).require_ready()
    monkeypatch.setattr(
        network_access,
        "observe",
        lambda url, **kw: SourceObservation(
            url=url,
            observed_at=time(),
            status="observed",
            note="Observed public data",
            sha256="a" * 64,
            bytes_read=32,
            excerpt="Current public internship listing.",
        ),
    )
    network_access.check(path, task.id)
    package = build_context(state, task, path)
    package.require_ready()
    assert package.metadata["public_source_evidence"]["observations"][0]["excerpt"].startswith(
        "Current"
    )
    # Other tasks and ordinary runs do not receive any network authority.
    assert network_access.load_evidence(path).receipts.keys() == {task.id}


def test_declared_source_blocks_actual_dispatch_before_model_call(design, monkeypatch):
    from codex_orchestrator import execution
    from codex_orchestrator.design_models import ContextReference
    from codex_orchestrator.stage_review import review_stage

    state, path = design
    task = state.revisions[-1].design.tasks[0]
    task.context.append(
        ContextReference(
            kind="public_source",
            reference=URL,
            reason="Verify listing",
            required=True,
            missing_action="Approve and check source.",
        )
    )
    state.phase, state.approved_revision = "approved", 1
    state.save(path)
    review_stage(state, path, task.stage_id, "", approved=True)
    monkeypatch.setattr(execution, "find_codex", lambda: "fake-codex")
    monkeypatch.setattr(execution, "begin_turn", lambda *a, **kw: pytest.fail("Unexpected turn"))
    with pytest.raises(ValueError, match="needs source approval"):
        execution.start_run(state, path, task)
    assert not execution.project_lock(state.project).exists()
