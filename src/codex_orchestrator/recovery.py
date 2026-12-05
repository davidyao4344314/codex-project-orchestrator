"""Read-only resume guidance and explicit reconciliation of interrupted workers."""

from pathlib import Path
from typing import Literal

from pydantic import Field

from codex_orchestrator import (
    execution,
    git_service,
    project_activity,
    review_store,
    stage_branches,
)
from codex_orchestrator.codex import CodexError
from codex_orchestrator.coordination_store import load_coordination
from codex_orchestrator.coordinator import stage_schedule
from codex_orchestrator.design import check_source
from codex_orchestrator.design_models import DesignSession
from codex_orchestrator.recovery_brief import safe_folder
from codex_orchestrator.run_store import Run, latest_runs, runs
from codex_orchestrator.session import PlanningSession, SessionData
from codex_orchestrator.stage_verification import check_stage_verification


class ResumeSnapshot(SessionData):
    view: Literal["Requirements", "Technical design", "Dashboard", "Agent workspace"] = "Dashboard"
    status: str
    next_action: str
    last_completed: str | None = None
    stage_id: str | None = None
    task_id: str | None = None
    branch: str | None = None
    head: str | None = None
    warnings: list[str] = Field(default_factory=list)


class InterruptedWork(SessionData):
    run_id: str | None = None
    lease_token: str | None = None
    status: Literal["idle", "active", "recoverable", "unknown"]
    reason: str


def activity(project: Path, path: Path) -> InterruptedWork:
    saved = runs(path)
    unfinished = [r for r in saved if r.status in {"starting", "running"}]
    lease = project_activity.load(project)
    locked = execution.project_lock(project).exists()
    if lease and project_activity.owner_alive(lease):
        return InterruptedWork(
            status="active",
            run_id=lease.run_id,
            reason="The owning application process is still alive. Inspect or stop its work first.",
        )
    if locked and lease is None:
        return InterruptedWork(
            status="unknown",
            reason="Legacy or unreadable lock. Inspect processes and the lock in your terminal.",
        )
    if lease and lease.operation == "worker" and not unfinished:
        # Failed cleanup may deliberately retain the matching worker lease.
        # Preserve its terminal receipt, and require the same process checks
        # and explicit recovery before releasing the lock.
        retained = next(
            (
                r
                for r in saved
                if r.id == lease.run_id and r.status in {"failed", "stopped"} and not r.verified
            ),
            None,
        )
        if retained:
            unfinished = [retained]
    for run in unfinished:
        if (
            run.id in execution._active
            or project_activity.alive(run.worker_pid)
            or project_activity.group_alive(run.worker_pid)
        ):
            return InterruptedWork(
                status="active",
                run_id=run.id,
                reason="A worker or its group is still active. Do not start another writer.",
            )
    if lease and (lease.operation != "worker" or lease.run_id not in {r.id for r in unfinished}):
        return InterruptedWork(
            status="unknown",
            reason="Interrupted Git/review: inspect processes before manual lock recovery.",
        )
    if unfinished:
        if len(unfinished) != 1 or not unfinished[0].worker_pid or unfinished[0].worker_pid <= 0:
            return InterruptedWork(
                status="unknown",
                reason="Worker identity is incomplete. Inspect Codex processes manually.",
            )
        return InterruptedWork(
            status="recoverable",
            lease_token=lease.token if lease else None,
            run_id=unfinished[0].id,
            reason=(
                "No owner or worker was found. Inspect edits, then recover explicitly "
                f"with run ID {unfinished[0].id}."
            ),
        )
    if locked:
        return InterruptedWork(
            status="unknown",
            reason="Unmatched project lock. Inspect it manually.",
        )
    return InterruptedWork(status="idle", reason="No unfinished worker is recorded.")


def recover_interrupted(path: Path, run_id: str, *, confirmed=False) -> None:
    if not confirmed:
        raise ValueError(
            "Confirm you inspected partial edits and stopped external writers before recovery."
        )
    state = DesignSession.load(path)
    project = Path(state.project).resolve()
    with execution._guard:
        observed = activity(project, path)
        if observed.status != "recoverable" or observed.run_id != run_id:
            raise ValueError(observed.reason)
        lease = project_activity.load(project)
        if (lease.token if lease else None) != observed.lease_token:
            raise ValueError("The project lease changed. Check saved progress again.")
        if lease and (lease.run_id != run_id or project_activity.owner_alive(lease)):
            raise ValueError("The project lock belongs to a different run.")
        # If the old lock is gone, exclusively acquire the same lock before reconciliation.
        acquired = None
        if lease is None:
            acquired = project_activity.create(project, "recovery", run_id)
        try:
            folder = safe_folder(path, run_id)
            run = Run.load(folder / "run.json")
            retained = (
                lease is not None
                and lease.operation == "worker"
                and run.status in {"failed", "stopped"}
                and not run.verified
            )
            if (
                (run.status not in {"starting", "running"} and not retained)
                or project_activity.alive(run.worker_pid)
                or project_activity.group_alive(run.worker_pid)
            ):
                raise ValueError("The run or worker changed. Check saved progress again.")
            if not retained:
                run.status, run.verified = "stopped", False
                run.error = "Recovered worker. Partial files preserved; retry and rerun all checks."
                run.save(folder / "run.json")
            elif run.cleanup_pending:
                from codex_orchestrator.cleanup_recovery import recover_completion

                try:
                    recover_completion(state, path, run, folder)
                except (OSError, ValueError, CodexError, StopIteration):
                    # Never turn incomplete or changed evidence into a passed task.
                    run = Run.load(folder / "run.json")
                    run.cleanup_pending = False
                    run.status, run.verified = "failed", False
                    run.error = (
                        "Cleanup resolved; saved completion could not be audited. Retry explicitly."
                    )
                    run.save(folder / "run.json")
        finally:
            if acquired:
                project_activity.release(project, acquired)
        if lease:
            project_activity.release(project, lease)


def inspect_project(source: Path, design_path: Path | None = None) -> ResumeSnapshot:
    session = PlanningSession.load(source)
    path = design_path or source.with_name(source.stem + ".design.json")
    if session.phase != "approved":
        if path.exists() and DesignSession.load(path).combined_approval:
            return ResumeSnapshot(
                view="Technical design",
                status=DesignSession.load(path).phase,
                next_action=f"orchestrator cycle plan '{source}'",
            )
        return ResumeSnapshot(
            view="Requirements",
            status=session.phase,
            next_action=f"orchestrator cycle plan '{source}'",
        )
    if not path.exists():
        return ResumeSnapshot(
            view="Technical design",
            status="design_needed",
            next_action="Create the technical design from your approved requirements.",
        )
    state = DesignSession.load(path)
    try:
        check_source(state)
    except (ValueError, CodexError) as exc:
        return ResumeSnapshot(view="Technical design", status="stale_design", next_action=str(exc))
    if not state.revisions or state.phase != "approved":
        return ResumeSnapshot(
            view="Technical design",
            status=state.phase,
            next_action="Continue the saved architect question or review and approve the design.",
        )
    project = Path(state.project).resolve()
    snapshot = ResumeSnapshot(
        status="ready",
        last_completed=f"Technical design revision {len(state.revisions)} approved",
        next_action="Select an approved stage and explicitly dispatch its next task.",
    )
    completed = [
        r for r in latest_runs(path, len(state.revisions)).values() if r.status == "completed"
    ]
    if completed:
        last = max(completed, key=lambda r: r.created_at)
        snapshot.last_completed = f"Task {last.task_id}: completed" + (
            " and verification accepted" if last.verified else "; verification pending"
        )
    observed = activity(project, path)
    if observed.status != "idle":
        snapshot.status, snapshot.next_action = observed.status, observed.reason
        snapshot.warnings.append(
            "Opening or refreshing this project never restarts a worker or releases a lock."
        )
        return snapshot
    if git_service.repository(project):
        snapshot.branch = (
            git_service.git(project, "symbolic-ref", "--short", "HEAD", optional=True)
            or "Detached HEAD"
        )
        snapshot.head = (
            git_service.git(project, "rev-parse", "--verify", "HEAD", optional=True) or None
        )
    receipt_path = git_service.publication_path(path)
    if receipt_path.exists():
        receipt = git_service.GitPublication.load(receipt_path)
        if (
            receipt.remote
            and not receipt.pushed
            and receipt.design_fingerprint == stage_branches.design_fingerprint(state)
        ):
            snapshot.stage_id, snapshot.status = receipt.stage_id, "push_permission_pending"
            snapshot.last_completed = f"Local commit {receipt.commit[:12]} prepared"
            snapshot.next_action = (
                "Inspect the existing commit and give fresh push permission in Git connection."
            )
            try:
                git_service.validate_publication(path, receipt)
            except (OSError, ValueError, CodexError) as exc:
                snapshot.status = "publication_needs_review"
                snapshot.warnings.append(str(exc))
                snapshot.next_action = "Resolve stale publication inputs before pushing."
            return snapshot
    if load_coordination(state, path).paused:
        snapshot.status, snapshot.next_action = (
            "paused",
            "Resume the coordinator explicitly; resuming does not dispatch a task.",
        )
        return snapshot
    try:
        stage_branches.current(state, path)
        stage_branches.require_setup(state, path)
    except (ValueError, CodexError) as exc:
        snapshot.status, snapshot.next_action = "branch_setup_needed", str(exc)
        return snapshot
    latest = stage_branches.valid_runs(state, path, latest_runs(path, len(state.revisions)))
    next_id, _ = stage_branches.next_stage(state, path)
    for stage in state.revisions[-1].design.stages:
        if stage.id != next_id:
            continue
        schedule = stage_schedule(path, stage.id)
        snapshot.stage_id = stage.id
        try:
            check_stage_verification(state, path, stage.id, partial=True)
        except (OSError, ValueError, CodexError) as exc:
            snapshot.view = "Agent workspace"
            snapshot.task_id = getattr(exc, "task_id", None)
            snapshot.status = "stale_output"
            snapshot.next_action = (
                "Source changed. Inspect differences and rerun the affected task."
            )
            snapshot.warnings.append(str(exc))
            return snapshot
        for task in schedule.tasks:
            run = latest.get(task.id)
            if run and run.branch and snapshot.branch and run.branch != snapshot.branch:
                snapshot.warnings.append(
                    f"Task {task.id} ran on {run.branch}; current branch is {snapshot.branch}."
                )
            if run and (run.status != "completed" or not run.verified):
                snapshot.view, snapshot.task_id = "Agent workspace", task.id
                snapshot.status = (
                    "retry_pending" if run.status != "completed" else "verification_pending"
                )
                snapshot.next_action = (
                    "Inspect partial files and diagnostics, then explicitly start a new attempt."
                    if run.status != "completed"
                    else "Review evidence and perform required tests before accepting verification."
                )
                if run.usage_limit_interrupted:
                    snapshot.next_action = (
                        "Codex usage limit reached. Work is saved. When usage is available again, "
                        "type resume in the organizer or explicitly retry this assignment."
                    )
                elif (
                    run.status != "completed"
                    and run.error
                    and (
                        "dns resolution" in run.error.casefold()
                        or "network access" in run.error.casefold()
                    )
                ):
                    snapshot.next_action = (
                        "Public source retrieval may need a local preflight. Use orchestrator "
                        "network approve and network check for this task, then resume. "
                        "Inspect the saved failure before retrying."
                    )
                return snapshot
        if schedule.status == "accepted":
            snapshot.status, snapshot.next_action = (
                "ai_review_pending",
                "Open Git connection and run the independent AI review of a fresh preview.",
            )
            if receipt_path.exists():
                receipt = git_service.GitPublication.load(receipt_path)
                if (
                    (receipt.pushed or not receipt.remote)
                    and receipt.stage_id == stage.id
                    and receipt.design_fingerprint == stage_branches.design_fingerprint(state)
                ):
                    snapshot.last_completed = (
                        f"Stage commit {receipt.commit[:12]} published locally"
                    )
                    snapshot.status, snapshot.next_action = (
                        "merge_pending",
                        "Merge the reviewed stage into the local base and record its merge.",
                    )
                    if receipt.remote:
                        from codex_orchestrator.github_pr import repository_for

                        if repository_for(receipt.remote):
                            snapshot.next_action = (
                                "Inspect or create the GitHub PR and explicitly authorize merge."
                            )
                    return snapshot
            try:
                preview = git_service.preview(path, stage.id)
                review_store.require_reviewer(path, stage.id, preview.fingerprint)
                snapshot.status, snapshot.next_action = (
                    "commit_pending",
                    "AI review approved. Prepare a local commit; push needs your permission.",
                )
            except (OSError, ValueError, CodexError) as exc:
                snapshot.warnings.append(str(exc))
            return snapshot
        snapshot.status, snapshot.next_action = (
            schedule.status,
            schedule.reason or snapshot.next_action,
        )
        review = next(
            (
                r
                for r in reversed(review_store.load_reviews(path).records)
                if r.stage_id == stage.id and r.source == "reviewer"
            ),
            None,
        )
        if review:
            snapshot.warnings.append(
                f"Last AI review: {review.result.decision}. Recheck against a current preview."
            )
        return snapshot
    snapshot.status, snapshot.next_action = (
        "complete",
        "All managed stages are merged. Perform final acceptance.",
    )
    return snapshot
