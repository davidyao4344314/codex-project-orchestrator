"""Preserve a completed turn pending process cleanup; recover only intact evidence."""

import hashlib
import os
import stat
from pathlib import Path

from codex_orchestrator.run_store import latest_runs
from codex_orchestrator.session import SessionData
from codex_orchestrator.worker_audit import WorkspaceSnapshot, snapshot_workspace
from codex_orchestrator.worker_models import WorkerSpec, artifact_digest


class CleanupReceipt(SessionData):
    run_id: str
    result_digest: str
    events_digest: str
    candidate_digest: str


def _digest(path: Path, limit=16 * 1024 * 1024):
    descriptor = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    with os.fdopen(descriptor, "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError("Cleanup recovery needs regular evidence files.")
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Cleanup recovery evidence exceeds its local size limit.")
    return hashlib.sha256(data).hexdigest()


def capture_completion(run, spec, before, project, folder):
    """Never certify while children may still be alive; retain a tentative snapshot."""
    if run.worker_exit_code != 0 or run.agent_worktree:
        return
    candidate = snapshot_workspace(project, spec.audit_paths, folder, previous=before)
    candidate.save(folder / "cleanup_candidate.json")
    receipt = CleanupReceipt(
        run_id=run.id,
        result_digest=_digest(folder / "result.raw.json"),
        events_digest=_digest(folder / "events.jsonl"),
        candidate_digest=artifact_digest(candidate),
    )
    receipt.save(folder / "cleanup_receipt.json")
    run.cleanup_receipt_digest = artifact_digest(receipt)


def recover_completion(state, path, run, folder):
    """Called exclusively under a retained project lease after process checks."""
    from codex_orchestrator import (
        cycle_feedback,
        git_service,
        project_activity,
        stage_branches,
        worker_runtime,
    )
    from codex_orchestrator.cycle_manager import require_active
    from codex_orchestrator.design import check_source
    from codex_orchestrator.evidence_recovery import recorded_commands

    if not run.cleanup_pending or run.worker_exit_code != 0 or not run.cleanup_receipt_digest:
        raise ValueError("No intact successful-exit receipt exists; inspect and retry explicitly.")
    if (
        run.agent_worktree
        or run.verified
        or latest_runs(path, len(state.revisions)).get(run.task_id) != run
    ):
        raise ValueError("Only the current unverified shared-workspace attempt can be recovered.")
    check_source(state)
    require_active(Path(state.source_file))
    state.require_current(path)
    if cycle_feedback.needs_retry(state, path, run.task_id, run):
        raise ValueError("New task feedback requires a fresh attempt.")
    task = next(t for t in state.revisions[-1].design.tasks if t.id == run.task_id)
    stage_branches.require_branch(state, path, task.stage_id)
    receipt = CleanupReceipt.load(folder / "cleanup_receipt.json")
    before = WorkspaceSnapshot.load(folder / "workspace_before.json")
    candidate = WorkspaceSnapshot.load(folder / "cleanup_candidate.json")
    spec = WorkerSpec.load(folder / "worker_spec.json")
    if (
        receipt.run_id != run.id
        or artifact_digest(receipt) != run.cleanup_receipt_digest
        or artifact_digest(before) != run.workspace_before_digest
        or artifact_digest(candidate) != receipt.candidate_digest
        or artifact_digest(spec) != run.worker_spec_digest
        or spec.context_digest != run.context_digest
        or _digest(folder / "events.jsonl") != receipt.events_digest
        or _digest(folder / "result.raw.json") != receipt.result_digest
    ):
        raise ValueError("Saved cleanup evidence changed; do not recover this attempt.")
    worker_runtime.saved_context(run, folder)
    project = Path(state.project)
    if run.branch and git_service.git(project, "symbolic-ref", "--short", "HEAD") != run.branch:
        raise ValueError("Worker branch changed; inspect before recovery.")
    current = snapshot_workspace(project, spec.audit_paths, folder, previous=before)
    if current != candidate or any(
        current.files[name].marker for name in spec.audit_paths if name in current.files
    ):
        raise ValueError("Workspace changed or cannot be audited; inspect before retrying.")
    if project_activity.alive(run.worker_pid) or project_activity.group_alive(run.worker_pid):
        raise ValueError("Worker process or group is still active.")
    commands = recorded_commands(folder, run)
    run.status, run.error = "completed", None
    worker_runtime.finalize_worker(run, spec, before, project, folder, commands)
    if run.workspace_after_digest != receipt.candidate_digest:
        raise ValueError("Workspace changed during recovery.")
    run.cleanup_pending = False
    run.save(folder / "run.json")
