import fcntl
import os
import signal
import subprocess
import sys
import threading
import time

import pytest

from codex_orchestrator import execution, session_manager
from codex_orchestrator.coordinator import stage_schedule
from codex_orchestrator.design import prepare_design
from codex_orchestrator.design_models import DesignRevision, TechnicalDesign
from codex_orchestrator.models import Workstream
from codex_orchestrator.stage_review import review_stage
from codex_orchestrator.worker_models import WorkerEvidence, WorkerResult, WorkerSpec
from codex_orchestrator.worker_watchdog import progress_summary

FAKE_CODEX = """import json, pathlib, shlex, subprocess, sys, time, uuid
payload = json.loads(sys.stdin.read().split("\\n", 1)[1])
spec = payload["worker_spec"]
mode = MODE
root = pathlib.Path.cwd()
identity = sys.argv[-2] if sys.argv[-3] == "resume" else str(uuid.uuid4())
if mode == "startup_idle":
    time.sleep(60)
if mode in {"timeout", "idle_noise", "periodic", "long_command", "command_stall"}:
    print(json.dumps({"type":"thread.started",
        "thread_id":identity}), flush=True)
if mode == "timeout":
    print("WARN stream disconnected - retrying sampling request", file=sys.stderr, flush=True)
    time.sleep(60)
if mode == "idle_noise":
    progress = {"type":"item.completed", "item":{"id":"one", "type":"agent_message",
        "text":"One completed operation"}}
    print(json.dumps(progress), flush=True)
    for _ in range(24):
        time.sleep(0.1)
        print("not JSON", flush=True)
        print(json.dumps({"type": []}), flush=True)
        print(json.dumps({"type":"error", "message":"Reconnecting... 1/5 (network)"}),
            flush=True)
        print(json.dumps(progress), flush=True)
    time.sleep(60)
if mode == "periodic":
    for i in range(10):
        time.sleep(0.2)
        print(json.dumps({"type":"item.completed", "item":{"id":f"progress-{i}",
            "type":"agent_message","text":f"Completed operation {i}"}}), flush=True)
if mode in {"long_command", "command_stall"}:
    command_item = {"id":"long-check", "type":"command_execution", "command":"local check",
        "status":"in_progress"}
    print(json.dumps({"type":"item.started", "item":command_item}), flush=True)
    if mode == "command_stall":
        time.sleep(60)
    time.sleep(1.4)
    print(json.dumps({"type":"item.completed", "item":dict(command_item, exit_code=0,
        status="completed")}), flush=True)
changes = []
if not spec["read_only"] and mode != "blocked":
    for name in spec["owned_paths"]:
        file = root / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text("print(5)\\n")
        changes.append({"path": name, "description": "Implemented assigned scope"})
if mode == "outside":
    (root / "unowned.py").write_text("out of scope")
check_code = "assert 2 + 2 == 5" if mode == "test_failed" else "assert 2 + 2 == 4"
command = shlex.join([sys.executable, "-c", check_code])
checks = []
print(json.dumps({"type":"thread.started",
    "thread_id":identity}), flush=True)
for i, required in enumerate(spec["checks"]):
    if mode != "blocked":
        result = subprocess.run([sys.executable, "-c", check_code], capture_output=True)
        if mode != "unsupported":
            print(json.dumps({"type":"item.completed","item":{"id":f"check-{i}",
                "type":"command_execution","command":command,"exit_code":result.returncode,
                "aggregated_output":"focused check finished"}}), flush=True)
    checks.append({"check_id":required["id"],"command":None if mode == "blocked" else command,
        "outcome":"not_run" if mode == "blocked" else
            ("failed" if mode == "test_failed" else "passed"),
        "detail":"runtime unavailable" if mode == "blocked" else "focused assertion passed"})
report = {"task_id":spec["task_id"],"agent_id":spec["agent_id"],"profile":spec["profile"],
    "context_digest":spec["context_digest"],
    "outcome":"blocked" if mode == "blocked" else
        ("failed" if mode == "test_failed" else "completed"),
    "summary":"Worker finished assigned scope","changes":changes,"checks":checks,
    "blockers":["Missing runtime"] if mode == "blocked" else [],"human_checks":[],
    "handoff":"Review changes and manual checks"}
raw = "{bad JSON" if mode == "malformed" else json.dumps(report)
output = pathlib.Path(sys.argv[sys.argv.index("--output-last-message") + 1])
output.write_text(raw)
print(json.dumps({"type":"item.completed","item":{"type":"agent_message","text":raw}}), flush=True)
print(json.dumps({"type":"turn.completed","usage":{
    "input_tokens":100,"cached_input_tokens":80,"output_tokens":20}}), flush=True)
"""


def launch(
    approved_session,
    technical_payload,
    monkeypatch,
    area,
    mode="completed",
    policy=None,
    allow_cleanup=False,
):
    source, _ = approved_session
    if policy:
        from codex_orchestrator.session import PlanningSession

        session = PlanningSession.load(source)
        session.model_policy = policy
        session.save(source)
    state, path = prepare_design(source, None, architect_model=None, agent_model=None)
    design = TechnicalDesign.model_validate(technical_payload)
    task = design.tasks[0]
    if area == "verification":
        task.owned_paths = []
    else:
        task.workstream = "general" if area == "general" else Workstream(area)
    from codex_orchestrator.model_allocation import revision_models

    choices = (
        revision_models(state, design)
        if policy
        else {"agent_models": {"developer": "worker-model"}}
    )
    state.revisions.append(DesignRevision(design=design, elapsed_seconds=0, **choices))
    state.phase, state.approved_revision = "approved", 1
    state.save(path)
    review_stage(state, path, "core", "", approved=True)
    subprocess.run(["git", "init", "-q", str(path.parent)], check=True)
    if allow_cleanup:
        # Production cycle checkpoints live outside the target project (or are ignored).
        (path.parent / ".git/info/exclude").write_text(
            "*.codex-sessions.json\n*.codex-sessions.lock\n*.codex-turns/\n"
        )
    script = path.parent / "fake_worker.py"
    script.write_text(FAKE_CODEX.replace("mode = MODE", f"mode = {mode!r}"))
    real_popen = execution.subprocess.Popen
    commands = []

    def spawn(command, **kwargs):
        if command[0] == "fake-codex":
            commands.append(command)
            return real_popen([sys.executable, str(script), *command[1:]], **kwargs)
        return real_popen(command, **kwargs)

    monkeypatch.setattr(execution, "find_codex", lambda: "fake-codex")
    monkeypatch.setattr(execution.subprocess, "Popen", spawn)
    run = execution.start_run(state, path, task)
    folder = execution.run_directory(path) / run.id
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        current = execution.Run.load(folder / "run.json")
        if current.status not in {"starting", "running"} and (
            not execution.is_busy(state.project)
            or (allow_cleanup and not execution.worker_active(run.id))
        ):
            return state, path, current, folder, commands
        time.sleep(0.02)
    execution.stop_run(run)
    pytest.fail("Fake worker did not finish")


def test_cleanup_grace_waits_for_delayed_group_exit(monkeypatch):
    from codex_orchestrator import project_activity

    checks = iter([True, True, False])
    sleeps = []
    monkeypatch.setattr(project_activity, "group_alive", lambda _: next(checks))
    monkeypatch.setattr(execution.time, "sleep", sleeps.append)
    assert execution._group_exited(123, grace=1)
    assert len(sleeps) == 2


def test_cleanup_grace_does_not_accept_unconfirmed_exit(monkeypatch):
    from codex_orchestrator import project_activity

    monkeypatch.setattr(project_activity, "group_alive", lambda _: True)
    assert not execution._group_exited(123, grace=0)


@pytest.mark.parametrize("changed", [False, True])
def test_cleanup_pending_recovery_without_new_model(
    approved_session, technical_payload, monkeypatch, changed
):
    from codex_orchestrator import project_activity, recovery

    monkeypatch.setattr(execution, "_group_exited", lambda pid: False)
    state, path, run, folder, commands = launch(
        approved_session, technical_payload, monkeypatch, "general", allow_cleanup=True
    )
    assert run.cleanup_pending and run.worker_exit_code == 0 and run.cleanup_receipt_digest
    assert execution.is_busy(state.project)
    assert len(commands) == 1
    monkeypatch.setattr(project_activity, "owner_alive", lambda lease: False)
    if not changed:
        from codex_orchestrator import cleanup_recovery

        original = cleanup_recovery.recover_completion

        def explain_failure(*args):
            try:
                return original(*args)
            except (OSError, ValueError) as exc:
                pytest.fail(str(exc))

        monkeypatch.setattr(cleanup_recovery, "recover_completion", explain_failure)
    if changed:
        owned = state.revisions[-1].design.tasks[0].owned_paths[0]
        (path.parent / owned).write_text("changed after completion\n")
    recovery.recover_interrupted(path, run.id, confirmed=True)
    saved = execution.Run.load(folder / "run.json")
    assert saved.status == ("failed" if changed else "completed")
    assert not saved.cleanup_pending and not saved.verified
    assert not execution.is_busy(state.project)
    assert len(commands) == 1


@pytest.mark.parametrize("changed", [False, True])
def test_reconcile_legacy_wrapper_block(approved_session, technical_payload, monkeypatch, changed):
    from codex_orchestrator import worker_results
    from codex_orchestrator.evidence_recovery import reconcile_blocked_run

    monkeypatch.setitem(
        globals(),
        "FAKE_CODEX",
        FAKE_CODEX.replace(
            '"command_execution","command":command,',
            '"command_execution","command":"/bin/zsh -lc "+shlex.quote(command),',
        ),
    )
    with monkeypatch.context() as legacy:
        legacy.setattr(
            worker_results, "commands_match", lambda reported, actual: reported == actual
        )
        state, path, run, folder, commands = launch(
            approved_session, technical_payload, legacy, "general"
        )
    assert run.status == "blocked"
    if changed:
        owned = state.revisions[-1].design.tasks[0].owned_paths[0]
        (path.parent / owned).write_text("changed after test\n")
        with pytest.raises(ValueError, match="changed after execution"):
            reconcile_blocked_run(path, run.id)
        assert execution.Run.load(folder / "run.json").status == "blocked"
    else:
        recovered = reconcile_blocked_run(path, run.id)
        assert recovered.status == "completed" and not recovered.verified
        assert recovered.token_usage == run.token_usage
        assert (folder / "evidence_reconciliation.json").exists()
        assert not WorkerEvidence.load(folder / "worker_evidence.json").violations
    assert len(commands) == 1


@pytest.mark.parametrize("legacy_blocked", [False, True])
def test_retry_reuses_existing_audited_files(
    approved_session, technical_payload, monkeypatch, legacy_blocked
):
    from test_persistent_workers import wait

    from codex_orchestrator import worker_runtime
    from codex_orchestrator.evidence_recovery import can_reconcile, reconcile_blocked_run
    from codex_orchestrator.worker_results import reconcile_result

    state, path, first, _, commands = launch(
        approved_session, technical_payload, monkeypatch, "general"
    )
    assert first.status == "completed"
    task = state.revisions[-1].design.tasks[0]
    with monkeypatch.context() as patch:
        if legacy_blocked:
            patch.setattr(
                worker_runtime,
                "reconcile_result",
                lambda spec, report, evidence, **kwargs: reconcile_result(spec, report, evidence),
            )
        retry = wait(path, state.project, execution.start_run(state, path, task))
    assert retry.recovery_from == first.id
    folder = execution.run_directory(path) / retry.id
    if legacy_blocked:
        assert retry.status == "blocked" and can_reconcile(path, retry)
        recovered = reconcile_blocked_run(path, retry.id)
        assert recovered.status == "completed" and not recovered.verified
        assert (folder / "evidence_reconciliation.json").exists()
    else:
        assert retry.status == "completed", retry.error
    assert WorkerResult.load(folder / "worker_result.json").changes == []
    assert WorkerResult.load(folder / "result.raw.json").changes
    assert not WorkerEvidence.load(folder / "worker_evidence.json").violations
    execution.verify_run(path, retry.id, automated=True)
    assert execution.Run.load(folder / "run.json").verified
    assert len(commands) == 2


@pytest.mark.parametrize(
    "area", ["frontend", "backend", "database", "integration", "general", "verification"]
)
def test_all_workers_run_with_selected_model_context_and_evidence(
    approved_session, technical_payload, monkeypatch, area
):
    state, path, run, folder, commands = launch(
        approved_session, technical_payload, monkeypatch, area
    )
    assert run.status == "completed", run.error
    assert run.worker_profile == area and not run.verified
    assert run.worker_spec_digest and run.workspace_after_digest
    spec = WorkerSpec.load(folder / "worker_spec.json")
    result = WorkerResult.load(folder / "worker_result.json")
    evidence = WorkerEvidence.load(folder / "worker_evidence.json")
    assert result.profile == area and spec.context_digest == run.context_digest
    assert result.human_checks == state.revisions[-1].design.tasks[0].human_checks
    assert evidence.check_matches and not evidence.violations
    assert commands[0][commands[0].index("--model") + 1] == "worker-model"
    assert commands[0][commands[0].index("--sandbox") + 1] == (
        "read-only" if area == "verification" else "workspace-write"
    )
    assert len(evidence.changes) == (0 if area == "verification" else 1)
    if area != "verification":
        assert "print(5)" in evidence.changes[0].diff
    execution.verify_run(path, run.id)
    assert execution.Run.load(folder / "run.json").verified


@pytest.mark.parametrize(
    "mode, status",
    [
        ("blocked", "blocked"),
        ("unsupported", "blocked"),
        ("outside", "blocked"),
        ("malformed", "failed"),
        ("test_failed", "failed"),
    ],
)
def test_invalid_or_blocked_work_cannot_advance_stage(
    approved_session, technical_payload, monkeypatch, mode, status
):
    state, path, run, folder, _ = launch(
        approved_session, technical_payload, monkeypatch, "backend", mode
    )
    assert run.status == status, run.error
    assert not run.verified and run.error
    assert stage_schedule(path, "core").status == "blocked"
    with pytest.raises(ValueError, match="completed"):
        execution.verify_run(path, run.id)
    assert not execution.is_busy(state.project)
    if mode == "outside":
        evidence = WorkerEvidence.load(folder / "worker_evidence.json")
        assert any("unowned.py" in error for error in evidence.violations)


def test_verification_rejects_code_modified_after_worker(
    approved_session, technical_payload, monkeypatch
):
    state, path, run, folder, _ = launch(
        approved_session, technical_payload, monkeypatch, "general"
    )
    assert run.status == "completed", run.error
    (path.parent / "counter.py").write_text("print('modified after worker')")
    with pytest.raises(ValueError, match="changed after execution"):
        execution.verify_run(path, run.id)


def test_readonly_worker_verification_binds_declared_input_files(
    approved_session, technical_payload, monkeypatch
):
    source, _ = approved_session
    (source.parent / "upstream.py").write_text("value = 5")
    technical_payload["tasks"][0]["context"].append(
        dict(
            kind="project_file",
            reference="upstream.py",
            required=True,
            reason="Verify input",
            missing_action="Restore implementation",
        )
    )
    state, path, run, folder, _ = launch(
        approved_session, technical_payload, monkeypatch, "verification"
    )
    assert run.status == "completed", run.error
    (path.parent / "upstream.py").write_text("value = 6")
    with pytest.raises(ValueError, match="changed after execution"):
        execution.verify_run(path, run.id)


def test_worker_timeout_stops_and_releases_project(
    approved_session, technical_payload, monkeypatch
):
    monkeypatch.setattr(execution, "RUN_TIMEOUT_SECONDS", 0.1)
    state, path, run, folder, _ = launch(
        approved_session, technical_payload, monkeypatch, "backend", "timeout"
    )
    assert run.status == "stopped" and "time limit" in run.error
    assert run.stop_reason == "time_limit"
    assert not execution.is_busy(state.project)


@pytest.mark.parametrize("mode", ["startup_idle", "timeout", "idle_noise", "command_stall"])
def test_worker_inactivity_stops_and_releases_project(
    approved_session, technical_payload, monkeypatch, mode
):
    monkeypatch.setattr(execution, "RUN_IDLE_TIMEOUT_SECONDS", 0.8)
    monkeypatch.setattr(execution, "RUN_COMMAND_IDLE_TIMEOUT_SECONDS", 1.4)
    monkeypatch.setattr(execution, "RUN_TIMEOUT_SECONDS", 8)
    state, path, run, folder, commands = launch(
        approved_session, technical_payload, monkeypatch, "backend", mode
    )
    assert run.status == "stopped" and not run.verified
    assert run.stop_reason == "inactivity"
    assert run.error and "inactivity" in run.error.lower()
    assert run.token_usage is None
    (turn,) = session_manager.read_turns(path)
    assert turn.status == "stopped" and turn.usage is None and not turn.session_reusable
    assert not execution.is_busy(state.project)
    assert stage_schedule(path, "core").status == "blocked"
    assert len(commands) == 1
    assert (folder / "workspace_after.json").exists()
    assert "Last progress:" in progress_summary(folder)
    assert bool(run.thread_id) == (mode != "startup_idle")
    if mode in {"timeout", "idle_noise"}:
        assert "connection retries were observed" in run.error
    if mode == "idle_noise":
        log = (folder / "events.jsonl").read_text()
        assert "Reconnecting" in log and "not JSON" in log
        # Duplicate progress and retry messages cannot indefinitely extend a run.
        assert 1 < log.count("One completed operation") < 24


@pytest.mark.parametrize("mode", ["periodic", "long_command"])
def test_worker_progress_extends_idle_window(
    approved_session, technical_payload, monkeypatch, mode
):
    monkeypatch.setattr(execution, "RUN_IDLE_TIMEOUT_SECONDS", 0.8)
    monkeypatch.setattr(execution, "RUN_COMMAND_IDLE_TIMEOUT_SECONDS", 2.5)
    monkeypatch.setattr(execution, "RUN_TIMEOUT_SECONDS", 8)
    state, path, run, folder, _ = launch(
        approved_session, technical_payload, monkeypatch, "backend", mode
    )
    assert run.status == "completed", run.error
    assert not run.verified
    assert run.token_usage.input_tokens == 100
    assert not execution.is_busy(state.project)
    assert WorkerResult.load(folder / "worker_result.json").outcome == "completed"
    assert "turn.completed" in progress_summary(folder)


def test_worker_progress_cannot_extend_hard_timeout(
    approved_session, technical_payload, monkeypatch
):
    monkeypatch.setattr(execution, "RUN_IDLE_TIMEOUT_SECONDS", 0.8)
    monkeypatch.setattr(execution, "RUN_TIMEOUT_SECONDS", 1.4)
    state, path, run, folder, _ = launch(
        approved_session, technical_payload, monkeypatch, "backend", "periodic"
    )
    assert run.status == "stopped" and "time limit" in run.error
    assert run.stop_reason == "time_limit"
    assert (folder / "events.jsonl").read_text().count("Completed operation") >= 2
    assert not execution.is_busy(state.project)


def test_inactivity_retry_uses_saved_plan_and_fresh_thread(
    approved_session, technical_payload, monkeypatch
):
    from test_persistent_workers import wait

    from codex_orchestrator import coordinator

    monkeypatch.setattr(execution, "RUN_IDLE_TIMEOUT_SECONDS", 0.8)
    state, path, first, folder, commands = launch(
        approved_session, technical_payload, monkeypatch, "backend", "timeout"
    )
    assert first.status == "stopped" and first.stop_reason == "inactivity"
    assert stage_schedule(path, "core").status == "blocked"
    old_receipt = (folder / "run.json").read_bytes()
    approved_design = path.read_bytes()
    script = path.parent / "fake_worker.py"
    script.write_text(FAKE_CODEX.replace("mode = MODE", "mode = 'completed'"))
    monkeypatch.setattr(execution, "RUN_IDLE_TIMEOUT_SECONDS", 5)
    second = wait(path, state.project, coordinator.run_next(path, "core", retry=True))
    assert second.status == "completed" and not second.verified
    assert second.recovery_from == first.id
    assert second.thread_id != first.thread_id and second.resume_thread_id is None
    assert path.read_bytes() == approved_design
    assert (folder / "run.json").read_bytes() == old_receipt
    assert len(commands) == 2
    assert stage_schedule(path, "core").status == "awaiting_verification"


def test_worker_idle_limits_are_configurable(monkeypatch):
    monkeypatch.setenv("ORCHESTRATOR_WORKER_IDLE_SECONDS", "150")
    monkeypatch.setenv("ORCHESTRATOR_WORKER_COMMAND_IDLE_SECONDS", "900")
    assert execution.worker_limits() == (150, 900, execution.RUN_TIMEOUT_SECONDS)
    monkeypatch.setenv("ORCHESTRATOR_WORKER_IDLE_SECONDS", "0")
    with pytest.raises(ValueError, match="positive number of seconds"):
        execution.worker_limits()


def test_progress_preview_ignores_special_files(tmp_path):
    os.mkfifo(tmp_path / "progress.json")
    assert progress_summary(tmp_path, live=True) is None


def test_worker_idle_timeout_terminates_child_inheriting_stdout(tmp_path, monkeypatch):
    # The leader exits on SIGTERM, but its child deliberately holds stdout and
    # ignores SIGTERM. The monitor must finish terminating the process group.
    child_lock = tmp_path / "child.lock"
    child_ready = tmp_path / "child.ready"
    child_code = (
        "import fcntl, pathlib, signal, sys, time\n"
        "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
        "with open(sys.argv[1], 'w') as stream:\n"
        "    fcntl.flock(stream, fcntl.LOCK_EX)\n"
        "    pathlib.Path(sys.argv[2]).touch()\n"
        "    time.sleep(60)\n"
    )
    script = tmp_path / "child_worker.py"
    script.write_text(
        "import pathlib, subprocess, sys, time\n"
        "sys.stdin.read()\n"
        f"subprocess.Popen([sys.executable, '-c', {child_code!r}, "
        f"{str(child_lock)!r}, {str(child_ready)!r}])\n"
        f"while not pathlib.Path({str(child_ready)!r}).exists():\n"
        "    time.sleep(0.01)\n"
        'print(\'{"type":"thread.started", "thread_id":'
        '"12345678-1234-1234-1234-123456789abc"}\', flush=True)\n'
        "time.sleep(60)\n"
    )
    real_popen = execution.subprocess.Popen
    processes = []

    def spawn(command, **kwargs):
        if command[0] == "fake-codex":
            process = real_popen([sys.executable, str(script)], **kwargs)
            processes.append(process)
            return process
        return real_popen(command, **kwargs)

    monkeypatch.setattr(execution.subprocess, "Popen", spawn)
    monkeypatch.setattr(execution, "RUN_IDLE_TIMEOUT_SECONDS", 1)
    monkeypatch.setattr(execution, "RUN_TIMEOUT_SECONDS", 8)
    monkeypatch.setattr(execution, "TERMINATE_GRACE_SECONDS", 0.2)
    folder = tmp_path / "run"
    folder.mkdir()
    execution.Run(id="child", task_id="t", agent_id="a", revision=1, prompt="test").save(
        folder / "run.json"
    )
    lock = tmp_path / "project.lock"
    lock.touch()
    stop = threading.Event()
    worker = threading.Thread(
        target=execution._worker,
        args=("fake-codex", str(tmp_path), folder, lock, stop),
        daemon=True,
    )
    child_released = False
    worker.start()
    try:
        worker.join(timeout=5)
        assert child_ready.exists()
        assert not worker.is_alive(), "Worker did not terminate its child process group"
        result = execution.Run.load(folder / "run.json")
        assert result.status == "stopped" and "inactivity" in result.error.lower()
        assert not lock.exists()
        with child_lock.open() as stream:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        child_released = True
    finally:
        # Cleanup targets only the process group started by this test.
        if not child_released and processes:
            stop.set()
            try:
                os.killpg(processes[0].pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            worker.join(timeout=2)


def test_worker_report_ui_exposes_evidence_and_manual_acceptance(
    approved_session, technical_payload, monkeypatch
):
    pytest.importorskip("streamlit")
    from streamlit.testing.v1 import AppTest

    from codex_orchestrator import web

    state, path, run, folder, _ = launch(
        approved_session, technical_payload, monkeypatch, "backend"
    )
    assert run.status == "completed", run.error
    monkeypatch.setenv("ORCHESTRATOR_PLANS", str(path.parent))
    app = AppTest.from_file(web.__file__, default_timeout=10).run()
    next(b for b in app.button if b.label == "Open dashboard").click().run()
    next(b for b in app.button if b.label == "Open agent workspace").click().run()
    assert not app.exception
    assert any("Worker report" in m.value for m in app.markdown)
    next(b for b in app.button if b.label == "Load worker evidence").click().run()
    assert not app.exception
    assert any("print(5)" in c.value for c in app.code)
    next(c for c in app.checkbox if c.label.startswith("I reviewed the output")).check().run()
    next(b for b in app.button if b.label == "Accept verification").click().run()
    assert not app.exception
    assert execution.Run.load(folder / "run.json").verified
