"""V2 boundaries and evidence provenance; no agent histories or new inference."""

from pathlib import Path

from codex_orchestrator.adaptive_plan import load, policy_path
from codex_orchestrator.run_store import latest_runs


def validate_assignment_plan(state):
    policy = load(Path(state.source_file))
    design = state.revisions[-1].design
    owned = {name for task in design.tasks for name in task.owned_paths}
    if policy.scope.files and not owned <= set(policy.scope.files):
        raise ValueError("Design expands the user-declared file boundary; revise the scope first.")
    if policy.decision.complexity in {"simple", "medium"}:
        if len(design.agents) != 1 or len(design.stages) != 1:
            raise ValueError("Bounded V2 work may not introduce extra agents or stages.")
        if any(not task.owned_paths for task in design.tasks):
            raise ValueError(
                "Use the existing final review, not a separate bounded-project reviewer task."
            )
    if policy.decision.complexity == "simple" and len(design.tasks) != 1:
        raise ValueError("A direct route must contain exactly one assignment.")


def manifest(state):
    """Expose exact task-owned boundaries and handoff references from the current design."""
    return [
        {
            "task": task.id,
            "stage": task.stage_id,
            "agent": task.agent_id,
            "model": state.revisions[-1].model_for_task(task),
            "owned_files": task.owned_paths,
            "dependencies": task.depends_on,
            "context": [item.model_dump() for item in task.context],
            "checks": task.automated_checks,
            "recipients": task.handoff_to,
        }
        for task in state.revisions[-1].design.tasks
    ]


def upstream_observations(state, path, resources):
    """Reuse only verified, declared producer context, never grant downstream network access."""
    from codex_orchestrator.recovery_brief import safe_folder
    from codex_orchestrator.worker_runtime import saved_context

    if not policy_path(Path(state.source_file)).exists():
        return []
    latest = {run.id: run for run in latest_runs(path, len(state.revisions)).values()}
    observations = []
    seen = set()
    for resource in resources:
        if resource.kind != "task_output" or resource.status != "included":
            continue
        run = latest.get(resource.source_run_id)
        if not run or not run.verified or run.id in seen or not run.prompt_digest:
            continue
        seen.add(run.id)
        package = saved_context(run, safe_folder(path, run.id))
        evidence = package.metadata.get("public_source_evidence")
        if evidence:
            observations.append(
                {
                    "producer_task": run.task_id,
                    "producer_run": run.id,
                    "evidence": evidence,
                    "note": "Historical observed evidence; no new fetch.",
                }
            )
    return observations
