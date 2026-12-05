"""Bounded persistent Codex execution, with one writer per project."""

import atexit
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from uuid import uuid4

from codex_orchestrator import project_activity
from codex_orchestrator.codex import CodexError, exec_command, find_codex
from codex_orchestrator.context_builder import build_context
from codex_orchestrator.context_models import ContextLimits
from codex_orchestrator.coordination_store import check_stage_prerequisites, load_coordination
from codex_orchestrator.design import check_source
from codex_orchestrator.design_models import DesignSession
from codex_orchestrator.design_validation import task_graph, validate_design
from codex_orchestrator.recovery_brief import build_recovery_brief
from codex_orchestrator.run_store import Run, latest_runs, read_tail, run_directory, runs
from codex_orchestrator.session_manager import TurnEvents, begin_turn
from codex_orchestrator.stage_review import current_review
from codex_orchestrator.worker_audit import snapshot_workspace
from codex_orchestrator.worker_models import WorkerSpec, artifact_digest
from codex_orchestrator.worker_results import observe_command
from codex_orchestrator.worker_runtime import (
    check_worker_verification,
    compact_worker_prompt,
    finalize_worker,
    prepare_worker,
    prompt_digest,
    saved_context,
    validate_context_inputs,
)
from codex_orchestrator.worker_watchdog import WorkerWatchdog, terminate_group

RUN_TIMEOUT_SECONDS = 30 * 60
RUN_IDLE_TIMEOUT_SECONDS = 5 * 60
RUN_COMMAND_IDLE_TIMEOUT_SECONDS = 10 * 60
TERMINATE_GRACE_SECONDS = 5
CLEANUP_GRACE_SECONDS = 10

_guard = threading.Lock()
_active = {}
_workers = {}


def project_lock(project):
    return project_activity.lock_path(project)


def is_busy(project):
    return project_lock(project).exists()


def worker_active(run_id):
    with _guard:
        return run_id in _active


def worker_limits():
    def seconds(name, default):
        value = os.environ.get(name)
        if value is None:
            return default
        try:
            result = int(value)
        except ValueError as exc:
            raise ValueError(f"{name} must be a positive number of seconds.") from exc
        if result <= 0:
            raise ValueError(f"{name} must be a positive number of seconds.")
        return result

    return (
        seconds("ORCHESTRATOR_WORKER_IDLE_SECONDS", RUN_IDLE_TIMEOUT_SECONDS),
        seconds("ORCHESTRATOR_WORKER_COMMAND_IDLE_SECONDS", RUN_COMMAND_IDLE_TIMEOUT_SECONDS),
        RUN_TIMEOUT_SECONDS,
    )


def _connection_retry_observed(folder):
    try:
        diagnostics = "\n".join(read_tail(folder / "stderr.log", max_bytes=16 * 1024))
    except OSError:
        return False
    return any(
        marker in diagnostics.casefold()
        for marker in (
            "retrying sampling request",
            "stream disconnected",
            "connection reset by peer",
        )
    )


def _record_stop(run, watchdog, observed_events, folder):
    run.status = "stopped"
    run.stop_reason = watchdog.reason
    run.verified = False
    run.error = watchdog.stop_message() or "Worker stopped."
    if observed_events.reconnect_warning or _connection_retry_observed(folder):
        run.error += " Codex connection retries were observed."
    usage = observed_events.usage
    if usage is None or usage.input_tokens is None or usage.output_tokens is None:
        run.error += " Complete token usage was not reported."
    run.error += " Partial files preserved; inspect the output and explicitly retry if needed."


def _group_exited(pid, *, grace=CLEANUP_GRACE_SECONDS):
    # The group may briefly remain visible while the OS reaps killed children.
    # Never signal a group after reaping its leader: its ID may be reused.
    deadline = time.monotonic() + grace
    while project_activity.group_alive(pid):
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.05)
    return True


def prior_thread_context(path, run, package, history):
    """Only use a validated previous attempt in this exact resumed worker thread."""
    if not run.resume_thread_id:
        return None
    from codex_orchestrator.recovery_brief import safe_folder

    for previous in reversed(history):
        if (
            previous.thread_id != run.resume_thread_id
            or previous.revision != run.revision
            or previous.agent_id != run.agent_id
            or previous.model != run.model
            or previous.status != "completed"
            or not previous.session_turn_id
        ):
            continue
        try:
            context = saved_context(previous, safe_folder(path, previous.id))
        except (OSError, ValueError):
            return None
        return context if context.design_fingerprint == package.design_fingerprint else None
    return None


def start_run(state, path, task, context=None):
    from codex_orchestrator.cycle_manager import require_active

    require_active(Path(state.source_file))
    limits = worker_limits()
    check_source(state)
    state.require_current(path)
    validate_design(state.revisions[-1].design, state.source.brief, Path(state.project))
    if state.phase != "approved":
        raise ValueError("Approve the current technical design before starting implementation.")
    if load_coordination(state, path).paused:
        raise ValueError("Resume the paused execution coordinator before starting a task.")
    check_stage_prerequisites(state, path, task.stage_id)
    review = current_review(state, task.stage_id)
    if not review or not review.approved:
        raise ValueError("Approve this stage's plan before starting implementation.")
    from codex_orchestrator.cycle_feedback import needs_retry
    from codex_orchestrator.stage_branches import require_branch, valid_runs

    previous = {
        task_id
        for task_id, run in valid_runs(state, path, latest_runs(path, len(state.revisions))).items()
        if run.verified and run.status == "completed" and not needs_retry(state, path, task_id, run)
    }
    dependencies = task_graph(state.revisions[-1].design)[task.id]
    if not set(dependencies) <= previous:
        raise ValueError("Verify prerequisite tasks and stages before starting this task.")
    require_branch(state, path, task.stage_id)
    if any(r.status in {"starting", "running"} for r in runs(path)):
        raise ValueError("An active or unfinished run exists. Inspect or recover it first.")
    executable = find_codex()
    if not executable:
        raise CodexError("Run orchestrator setup to install and sign in to Codex.")
    run = Run(
        id=uuid4().hex,
        task_id=task.id,
        agent_id=task.agent_id,
        revision=len(state.revisions),
        prompt="",
        model=state.revisions[-1].model_for_task(task),
    )
    from codex_orchestrator.reasoning_policy import effort_for

    run.requested_effort = effort_for(
        "implementation", run.model, complex_task=task.difficulty != "routine"
    )
    folder = run_directory(path) / run.id
    lock = project_lock(state.project)
    turn = None
    with _guard:
        try:
            lease = project_activity.create(state.project, "worker", run.id)
        except FileExistsError as exc:
            raise ValueError(
                "A project run is active. Stop it before starting or reassigning work."
            ) from exc
        try:
            # Caller manifests are previews; dispatch rebuilds under the writer lock.
            check_source(state)
            state.require_current(path)
            require_active(Path(state.source_file))
            if any(r.status in {"starting", "running"} for r in runs(path)):
                raise ValueError("An active or unfinished run exists. Inspect or recover it first.")
            require_branch(state, path, task.stage_id)
            from codex_orchestrator.cycle_feedback import pending, task_feedback

            outstanding = pending(state, path)
            if outstanding and task.id not in outstanding:
                raise ValueError("Run the selected feedback task before deploying other agents.")
            feedback = task_feedback(state, path, task.id)
            if feedback and (
                task.agent_id != feedback.agent_id
                or str(task.workstream) != feedback.workstream
                or task.owned_paths != feedback.owned_paths
            ):
                raise ValueError("The feedback assignment changed; approve a new scope first.")
            from codex_orchestrator.stage_branches import load as load_branches

            if load_branches(path) is not None:
                from codex_orchestrator.git_service import git

                run.branch = git(Path(state.project), "symbolic-ref", "--short", "HEAD")
            package = build_context(state, task, path)
            if feedback:
                run.feedback_id = feedback.id
            package.require_ready()
            from codex_orchestrator.token_budget import require_available

            require_available(path, warn=False)
            run.context_digest = package.digest()
            folder.mkdir(parents=True)
            spec = prepare_worker(package, Path(state.project), folder)
            if run.branch and task.id not in latest_runs(path, run.revision):
                from codex_orchestrator import agent_worktrees
                from codex_orchestrator.branch_allocation import isolated_tasks

                if task.id in isolated_tasks(
                    state.revisions[-1].design, task.stage_id
                ) and agent_worktrees.compatible_inputs(state.project, spec, package):
                    agent_worktrees.prepare(state.project, run)
            run.worker_contract_version = 1
            run.worker_profile = spec.profile
            run.worker_spec_digest = artifact_digest(spec)
            mode = "verify" if spec.read_only else "write"
            role = f"worker:{task.agent_id}:{task.workstream}:{mode}"
            turn = begin_turn(
                path,
                Path(state.project),
                role,
                run.model,
                {
                    "design_revision": package.design_revision,
                    "design_fingerprint": package.design_fingerprint,
                    "profile": spec.profile,
                    "sandbox": "read-only" if spec.read_only else "workspace-write",
                    **({"agent_branch": run.agent_branch} if run.agent_branch else {}),
                },
                task_id=task.id,
                stage_id=task.stage_id,
                run_id=run.id,
            )
            run.session_turn_id, run.resume_thread_id = turn.record.id, turn.resume_id
            history = runs(path)
            previous_runs = [
                r.model_dump(include={"id", "status", "model", "revision", "thread_id"})
                for r in history
                if r.task_id == task.id and r.revision == run.revision
            ][-3:]
            recovery = build_recovery_brief(state, task, path, package)
            if recovery:
                run.recovery_from = recovery["previous_run_id"]
            # Do not repeat old command output/summary when the same successful attempt is
            # already in the resumed chat. Current input hashes and test requirements stay.
            if (
                turn.resume_id
                and recovery
                and previous_runs
                and (
                    previous_runs[-1]["thread_id"] == turn.resume_id
                    and previous_runs[-1]["status"] == "completed"
                )
            ):
                recovery.pop("earlier_summary", None)
                recovery.pop("commands_observed", None)
            prior_context = prior_thread_context(path, run, package, history)
            run.prompt, run.full_prompt_bytes, run.reused_context_files = compact_worker_prompt(
                spec,
                package,
                previous_runs,
                recovery,
                run.agent_branch or run.branch,
                previous=prior_context,
            )
            run.context_bytes = package.size_bytes()
            run.prompt_digest = prompt_digest(run.prompt)
            turn.record.full_prompt_bytes = run.full_prompt_bytes
            turn.record.context_bytes = run.context_bytes
            turn.record.reused_context_files = run.reused_context_files
            turn.prepare(run.prompt)
            package.save(folder / "context.json")
            run.save(folder / "run.json")
            stop = threading.Event()
            _active[run.id] = stop
            worker = threading.Thread(
                target=_worker,
                args=(executable, state.project, folder, lock, stop, turn, lease, limits),
                daemon=True,
            )
            _workers[run.id] = worker
            worker.start()
        except BaseException:
            try:
                if run.agent_worktree:
                    run.status = "failed"
                    run.error = "Dispatch interrupted; isolated worktree preserved."
                    run.save(folder / "run.json")
                if turn:
                    turn.finish("failed")
            finally:
                project_activity.release(state.project, lease)
                _active.pop(run.id, None)
            raise
    return run


def _worker(executable, project, folder, lock, stop, turn=None, lease=None, limits=None):
    run = Run.load(folder / "run.json")
    stage_project = project
    project = run.agent_worktree or project
    execution_branch = run.agent_branch or run.branch
    process = None
    watchdog = None
    finalized = False
    mismatched = False
    group_exited = None
    capture_pending = False
    spec, before, commands = None, None, []
    observed_events = turn.events if turn else TurnEvents()
    folder = folder.resolve()
    try:
        idle, command_idle, hard = limits or worker_limits()
        if execution_branch:
            from codex_orchestrator.git_service import git

            if git(Path(project), "symbolic-ref", "--short", "HEAD") != execution_branch:
                raise ValueError("Stage branch changed before worker execution.")
        if run.worker_contract_version == 1:
            spec = WorkerSpec.load(folder / "worker_spec.json")
            if spec.context_digest != run.context_digest or (
                run.worker_spec_digest is not None
                and artifact_digest(spec) != run.worker_spec_digest
            ):
                raise ValueError(
                    "Worker spec differs from its recorded contract or context digest."
                )
            before = snapshot_workspace(project, spec.audit_paths, folder)
            validate_context_inputs(run, spec, project, folder, before)
            before.save(folder / "workspace_before.json")
            run.workspace_before_digest = artifact_digest(before)
        command = exec_command(
            executable,
            Path(project),
            sandbox="read-only" if spec and spec.read_only else "workspace-write",
            json_events=True,
            no_daemon=True,
            model=run.model,
            effort=run.requested_effort,
            resume_id=run.resume_thread_id,
            schema=folder / "result_schema.json" if spec else None,
            response=folder / "result.raw.json" if spec else None,
        )
        with (folder / "stderr.log").open("w") as errors:
            process = subprocess.Popen(
                command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=errors,
                text=True,
                encoding="utf-8",
                errors="replace",
                cwd=project,
                start_new_session=True,
            )

            run.worker_pid = process.pid
            run.worker_started = project_activity.process_started(process.pid)
            run.save(folder / "run.json")
            watchdog = WorkerWatchdog(
                process,
                folder,
                stop,
                idle=idle,
                command_idle=command_idle,
                hard=hard,
                grace=TERMINATE_GRACE_SECONDS,
            )
            process.stdin.write(run.prompt)
            process.stdin.close()
            run.status = "running"
            run.save(folder / "run.json")
            with (folder / "events.jsonl").open("w") as events:
                for line in process.stdout:
                    events.write(line)
                    events.flush()
                    try:
                        event = json.loads(line)
                    except ValueError:
                        continue
                    if not isinstance(event, dict) or not isinstance(event.get("type"), str):
                        continue
                    watchdog.observe(event)
                    observed_events.observe(event)
                    if spec and (observed := observe_command(event)):
                        commands.append(observed)
                        commands[:] = commands[-200:]
                    if event.get("type") == "thread.started":
                        run.thread_id = observed_events.thread
                        run.save(folder / "run.json")
                        if not observed_events.matches(run.resume_thread_id):
                            mismatched = True
                            run.error = "Codex returned a mismatched session. Retry fresh."
                            stop.set()
                            break
                    item = event.get("item", {})
                    if (
                        event.get("type") == "item.completed"
                        and isinstance(item, dict)
                        and item.get("type") == "agent_message"
                        and isinstance(item.get("text"), str)
                    ):
                        raw = item["text"].encode("utf-8")
                        limit = ContextLimits().max_handoff_bytes
                        run.handoff_summary = raw[:limit].decode("utf-8", errors="ignore")
                        run.handoff_truncated = len(raw) > limit
                    if observed_events.reconnect_warning:
                        run.session_warning = observed_events.reconnect_warning
                    if event.get("type") in {"turn.failed", "error"} and observed_events.failed:
                        run.error = str(event.get("error", event.get("message", "Codex failed")))
            code = watchdog.wait()
            run.worker_exit_code = code
            if watchdog.reason and not mismatched and not observed_events.invalid_thread:
                _record_stop(run, watchdog, observed_events, folder)
            elif not observed_events.matches(run.resume_thread_id):
                run.status = "failed"
                run.error = "Codex did not confirm the exact requested session. Retry fresh."
            else:
                run.status = (
                    "completed"
                    if code == 0 and observed_events.completed and not run.error
                    else "failed"
                )
            if run.status == "failed" and not run.error:
                run.error = observed_events.reconnect_warning or (
                    f"Codex exited with code {code}; see diagnostics."
                )
            # The leader has exited. If another process in its group still
            # exists, retain the lease rather than certify or integrate edits.
            run.token_usage = observed_events.usage
            group_exited = _group_exited(process.pid)
            if not group_exited:
                run.cleanup_pending = True
                capture_pending = run.status == "completed" and bool(spec and before)
                raise ValueError("Cleanup pending: worker process group remains active.")
            if (
                execution_branch
                and git(Path(project), "symbolic-ref", "--short", "HEAD") != execution_branch
            ):
                raise ValueError("Worker changed the stage branch; inspect the repository.")
            if spec and before:
                finalize_worker(run, spec, before, project, folder, commands)
                finalized = True
                if run.agent_worktree and run.status == "completed":
                    from codex_orchestrator import agent_worktrees

                    agent_worktrees.integrate(stage_project, project, run, spec, folder, before)
    except Exception as exc:
        if watchdog and watchdog.reason and not watchdog.reaped.is_set():
            _record_stop(run, watchdog, observed_events, folder)
        else:
            run.status, run.error = "failed", str(exc)[:4000]
    finally:
        try:
            if process and process.returncode is None:
                if watchdog:
                    stop.set()
                    watchdog.wait(stdout_closed=False)
                else:
                    # The process was launched but the monitor could not start.
                    terminate_group(process, TERMINATE_GRACE_SECONDS, threading.Event())
                    process.wait(timeout=TERMINATE_GRACE_SECONDS)
        except (OSError, subprocess.TimeoutExpired):
            run.status = "failed"
            run.verified = False
        finally:
            try:
                if group_exited is None:
                    group_exited = process is None or (
                        process.returncode is not None and _group_exited(process.pid)
                    )
                if not group_exited:
                    run.status = "failed"
                    run.verified = False
                    run.cleanup_pending = True
                    run.error = (
                        "Cleanup pending: worker process group remains active; "
                        "inspect before retrying."
                    )
                    if watchdog and watchdog.signal_denied:
                        run.error += " The OS refused a process-group termination signal."
                elif spec and before and not finalized and run.status == "stopped":
                    try:
                        finalize_worker(run, spec, before, project, folder, commands)
                    except (OSError, ValueError):
                        run.session_warning = "Could not save the interrupted worker audit."
                run.token_usage = observed_events.usage
                run.save(folder / "run.json")
                if turn:
                    try:
                        turn.finish(run.status)
                    except (OSError, ValueError):
                        run.session_warning = (
                            "Could not save session metadata; inspect local history."
                        )
                        run.save(folder / "run.json")
                if capture_pending:
                    from codex_orchestrator.cleanup_recovery import capture_completion

                    try:
                        capture_completion(run, spec, before, project, folder)
                    except (OSError, ValueError):
                        run.session_warning = "Could not preserve a complete cleanup receipt."
                    run.save(folder / "run.json")
            finally:
                stop.set()
                # Release only after the owned process group is gone. Production
                # workers use the exact lease, even if final checkpointing failed.
                if group_exited:
                    if lease:
                        project_activity.release(stage_project, lease)
                    else:
                        lock.unlink(missing_ok=True)
                with _guard:
                    _active.pop(run.id, None)
                    _workers.pop(run.id, None)


def stop_run(run):
    with _guard:
        stop = _active.get(run.id)
        if stop is None:
            raise ValueError(
                "This server does not own the run. Check its Codex chat before proceeding."
            )
        stop.set()


def verify_run(path, run_id, *, automated=False):
    folder = run_directory(path) / run_id
    run = Run.load(folder / "run.json")
    if run.status != "completed":
        raise ValueError("Only completed runs can be accepted after verification.")
    if run.agent_branch and not run.agent_commit:
        raise ValueError("The isolated agent work has not been integrated into the stage.")
    state = DesignSession.load(path)
    from codex_orchestrator.cycle_feedback import needs_retry

    if needs_retry(state, path, run.task_id, run):
        raise ValueError("Run the targeted correction before accepting verification.")
    check_source(state)
    if (
        run.revision != len(state.revisions)
        or latest_runs(path, run.revision).get(run.task_id).id != run.id
    ):
        raise ValueError("Only the latest run of the current design revision can be verified.")
    if is_busy(state.project):
        raise ValueError("Wait for the active project run to stop before accepting verification.")
    if run.worker_contract_version == 1:
        check_worker_verification(run, Path(state.project), folder)
    if automated:
        from codex_orchestrator.git_service import review_evidence
        from codex_orchestrator.worker_models import WorkerResult, WorkerSpec
        from codex_orchestrator.worker_results import reconcile_result

        if run.worker_contract_version != 1:
            raise ValueError("A legacy run requires manual verification.")
        spec = WorkerSpec.load(folder / "worker_spec.json")
        report = WorkerResult.load(folder / "worker_result.json")
        evidence = review_evidence(folder)
        # Read-only tasks can represent an external prerequisite requiring real human input.
        if spec.read_only and (spec.human_checks or report.human_checks):
            raise ValueError("This read-only prerequisite needs its required human checks.")
        matches = dict(evidence.check_matches)
        if (
            reconcile_result(spec, report, evidence) != "completed"
            or matches != evidence.check_matches
        ):
            raise ValueError("Worker evidence does not establish all required checks.")
    run.verified = True
    run.verification_source = "automated" if automated else "human"
    run.save(folder / "run.json")


def open_chat(thread_id):
    # Validate rather than interpolate arbitrary URLs into an OS launcher.
    from uuid import UUID

    UUID(thread_id)
    url = f"codex://threads/{thread_id}"
    if sys.platform == "darwin":
        subprocess.run(["open", url], check=True)
    else:
        import webbrowser

        if not webbrowser.open(url):
            raise OSError("No browser accepted the Codex chat link.")


@atexit.register
def _shutdown():
    for stop in list(_active.values()):
        stop.set()
    workers = list(_workers.values())
    for worker in workers:
        if worker.ident is not None:
            worker.join(timeout=8)
