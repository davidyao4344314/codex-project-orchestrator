from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pytest

from codex_orchestrator import chat, execution, stage_branches, terminal_attempt
from codex_orchestrator.design import prepare_design
from codex_orchestrator.design_models import DesignRevision, TechnicalDesign
from codex_orchestrator.run_store import Run, run_directory
from codex_orchestrator.terminal_board import load_board


@pytest.fixture
def approved_board(approved_session, technical_payload):
    source, _ = approved_session
    payload = deepcopy(technical_payload)
    reviewer = deepcopy(payload["agents"][0])
    reviewer.update(id="tester", role="Test engineer")
    payload["agents"].append(reviewer)
    second = deepcopy(payload["tasks"][0])
    second.update(
        id="verify",
        title="Verify counter",
        agent_id="tester",
        depends_on=["implement"],
        owned_paths=[],
    )
    payload["tasks"].append(second)
    design = TechnicalDesign.model_validate(payload)
    state, path = prepare_design(source, None, architect_model=None, agent_model=None)
    state.revisions = [
        DesignRevision(
            design=design,
            agent_models={"developer": "old-model", "tester": None},
            elapsed_seconds=0,
        ),
        DesignRevision(
            design=design,
            agent_models={"developer": "standard-model", "tester": "small-model"},
            task_models={"implement": "assigned-model", "verify": "verification-model"},
            elapsed_seconds=0,
        ),
    ]
    state.phase, state.approved_revision = "approved", 2
    state.save(path)
    return state, path


def save_run(path, run):
    folder = run_directory(path) / run.id
    run.save(folder / "run.json")
    return folder


def test_board_reflects_active_attempt_and_ignores_older_verified_attempts(
    approved_board, monkeypatch
):
    _, path = approved_board
    config = path.parent / ".codex"
    config.mkdir()
    (config / "config.toml").write_text('model = "local-default"\nmodel_reasoning_effort = "high"')
    monkeypatch.setenv("CODEX_HOME", str(config))

    def unexpected_execution(*args, **kwargs):
        pytest.fail("The board started a worker")

    monkeypatch.setattr(execution, "start_run", unexpected_execution)
    old = Run(
        id="old-attempt",
        created_at=1,
        task_id="implement",
        agent_id="developer",
        revision=2,
        status="completed",
        verified=True,
        model="prior-model",
        prompt="past context",
    )
    save_run(path, old)
    save_run(path, old.model_copy(update={"id": "older-revision", "revision": 1, "created_at": 3}))
    active = old.model_copy(
        update={
            "id": "current",
            "created_at": 2,
            "status": "running",
            "verified": False,
            "model": "requested-model",
            "thread_id": "f2987064-83bb-4c88-bf8b-0d602c8b4062",
        },
    )
    folder = save_run(path, active)
    (folder / "stderr.log").write_text("model: actual-model\nreasoning effort: medium\n")

    board = load_board(path)
    assert board.revision == 2
    current, waiting = board.rows
    assert (current.task_id, current.agent_name, current.stage_title) == (
        "implement",
        "Python developer",
        "Counter",
    )
    assert current.status == "running" and current.run_id == active.id
    assert current.thread_id == active.thread_id
    assert (current.requested_model, current.reported_model, current.reported_effort) == (
        "requested-model",
        "actual-model",
        "medium",
    )
    assert current.requested_effort is None
    assert (waiting.task_id, waiting.agent_id, waiting.status, waiting.dependencies) == (
        "verify",
        "tester",
        "queued",
        ("implement",),
    )
    assert waiting.requested_model == "verification-model"
    assert waiting.reported_model is None and waiting.reported_effort is None
    assert waiting.run_id is None and waiting.thread_id is None

    active.status = "completed"
    save_run(path, active)
    assert [row.status for row in load_board(path).rows] == ["awaiting_verification", "queued"]
    active.verified = True
    save_run(path, active)
    assert [row.status for row in load_board(path).rows] == ["verified", "ready"]


def test_board_requires_current_design_approval(approved_board):
    state, path = approved_board
    assert load_board(path.with_name("missing.json")) is None
    state.phase, state.approved_revision = "review", None
    state.save(path)
    assert load_board(path) is None


def test_board_shows_approved_assignments_before_revision_branch_setup(approved_board):
    _, path = approved_board
    stage_branches.StageBranches(base="main").save(stage_branches.settings_path(path))
    board = load_board(path)
    assert [row.status for row in board.rows] == ["ready", "queued"]
    assert all(row.run_id is None for row in board.rows)


def test_terminal_views_explain_inactivity_and_retry(approved_board, monkeypatch, capsys):
    state, path = approved_board
    source = Path(state.source_file)
    run = Run(
        id="attempt",
        task_id="implement",
        agent_id="developer",
        revision=2,
        status="running",
        prompt="current context",
    )
    folder = save_run(path, run)
    calls = []

    def summary(attempt_folder, *, live=False):
        assert attempt_folder == folder
        calls.append(live)
        return "last meaningful progress"

    monkeypatch.setattr(terminal_attempt, "progress_summary", summary)
    chat.show_board(source)
    assert "last meaningful progress" in capsys.readouterr().out
    assert calls == [True]

    secret = "x" * 24
    run.status = "stopped"
    run.stop_reason = "inactivity"
    run.error = "Worker inactivity timeout\x1b[2J\napi_key=" + secret
    save_run(path, run)
    chat.show_board(source)
    output = capsys.readouterr().out
    assert "Stop reason · inactivity limit" in output
    assert "Worker inactivity timeout" in output and "Token usage unknown" in output
    assert secret not in output and "\x1b" not in output

    monkeypatch.setattr(
        chat.recovery,
        "inspect_project",
        lambda _: SimpleNamespace(
            status="retry_pending", next_action="Inspect", task_id=run.task_id
        ),
    )
    chat.show_progress(source)
    output = capsys.readouterr().out
    assert "Worker inactivity timeout" in output and "type retry" in output
    assert secret not in output and "\x1b" not in output

    terminal_attempt.show_attempt(path, run, "output")
    output = capsys.readouterr().out
    assert "last meaningful progress" in output and "Stop reason · inactivity limit" in output
    assert calls == [True, False]
