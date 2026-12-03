"""Read-only task board derived from the approved design and eligible attempts."""

from dataclasses import dataclass
from pathlib import Path

from codex_orchestrator import coordinator, stage_branches
from codex_orchestrator.codex import worker_reported_settings
from codex_orchestrator.design import check_source
from codex_orchestrator.design_models import DesignSession
from codex_orchestrator.reasoning_policy import effort_for
from codex_orchestrator.recovery_brief import safe_folder
from codex_orchestrator.run_store import latest_runs
from codex_orchestrator.terminal_attempt import attempt_status_lines


@dataclass(frozen=True)
class BoardRow:
    task_id: str
    title: str
    agent_id: str
    agent_name: str
    stage_id: str
    stage_title: str
    status: str
    dependencies: tuple[str, ...]
    run_id: str | None
    thread_id: str | None
    requested_model: str | None
    reported_model: str | None
    reported_effort: str | None
    requested_effort: str | None = None
    diagnostics: tuple[str, ...] = ()


@dataclass(frozen=True)
class Board:
    revision: int
    rows: tuple[BoardRow, ...]


def load_board(path: Path) -> Board | None:
    """Return the current approved assignments, without running readiness gates."""
    try:
        state = DesignSession.load(path)
    except FileNotFoundError:
        return None
    revision = state.approved_revision
    if revision is None:
        return None
    check_source(state)
    approved = state.revisions[revision - 1]
    design = approved.design
    agents = {agent.id: agent for agent in design.agents}
    stages = {stage.id: stage for stage in design.stages}
    assignments = {task.id: task for task in design.tasks}
    settings = stage_branches.load(path)
    if settings is not None and stage_branches.revision_key(state) not in settings.revisions:
        # The board is available as soon as the plan is approved. An existing
        # branch registry may still refer only to a previous design revision.
        latest = {}
    else:
        latest = stage_branches.valid_runs(state, path, latest_runs(path, revision))
    rows = []
    for task in coordinator.scheduled_tasks(state, path, latest):
        assignment = assignments[task.id]
        stage = stages[assignment.stage_id]
        run = latest.get(task.id)
        folder = safe_folder(path, run.id) if run else None
        model, effort = worker_reported_settings(folder) if folder else (None, None)
        rows.append(
            BoardRow(
                task_id=task.id,
                title=task.title,
                agent_id=task.agent_id,
                agent_name=agents[task.agent_id].role,
                stage_id=stage.id,
                stage_title=stage.title,
                status=task.status,
                dependencies=tuple(task.dependencies),
                run_id=task.run_id,
                thread_id=run.thread_id if run else None,
                requested_model=run.model if run else approved.model_for_task(assignment),
                requested_effort=(
                    run.requested_effort
                    if run
                    else effort_for(
                        "implementation",
                        approved.model_for_task(assignment),
                        complex_task=assignment.difficulty != "routine",
                    )
                ),
                reported_model=model,
                reported_effort=effort,
                diagnostics=attempt_status_lines(folder, run) if folder else (),
            )
        )
    return Board(revision=revision, rows=tuple(rows))
