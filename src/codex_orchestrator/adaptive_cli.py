"""Opt-in adaptive workflow; reuse the established worker and publication services."""

import json
from pathlib import Path
from typing import Annotated, Literal

import typer

from codex_orchestrator import adaptive_plan, recovery, stage_branches
from codex_orchestrator.adaptive_handoff import manifest
from codex_orchestrator.adaptive_router import Complexity, RoutedScope
from codex_orchestrator.codex import CodexError
from codex_orchestrator.design_models import DesignSession

app = typer.Typer(no_args_is_help=True, add_completion=False)


def fail(exc):
    typer.echo(str(exc), err=True)
    raise typer.Exit(1) from exc


@app.command()
def new(
    project: Path,
    goal: str = typer.Option(...),
    directory: Path = Path("plans"),
    requirement: Annotated[list[str] | None, typer.Option("--requirement")] = None,
    file: Annotated[list[str] | None, typer.Option("--file")] = None,
    check: Annotated[list[str] | None, typer.Option("--check")] = None,
    complexity: Complexity | None = None,
    testing: Literal["testbridge", "worker-evidence"] = "testbridge",
):
    """Record a supplied goal and route it locally without invoking AI."""
    try:
        scope = RoutedScope(
            goal=goal,
            requirements=requirement or [],
            files=file or [],
            checks=check or [],
            requested=complexity,
            testing=testing,
        )
        source = adaptive_plan.create(project, directory, scope)
        policy = adaptive_plan.load(source)
        typer.echo(f"Adaptive route: {policy.decision.complexity}")
        typer.echo(f"Testing policy: {policy.scope.testing}")
        typer.echo("\n".join(policy.decision.reasons))
        typer.echo(f"Session: {source}\nNext: orchestrator v2 plan '{source}'")
    except (OSError, ValueError, CodexError) as exc:
        fail(exc)


@app.command("next")
def next_cycle(
    source: Path,
    goal: str = typer.Option(...),
    requirement: Annotated[list[str] | None, typer.Option("--requirement")] = None,
    file: Annotated[list[str] | None, typer.Option("--file")] = None,
    check: Annotated[list[str] | None, typer.Option("--check")] = None,
    complexity: Complexity | None = None,
    testing: Literal["testbridge", "worker-evidence"] = "testbridge",
):
    """Route the next goal after a completed cycle without repeating the old plan."""
    try:
        source = source.resolve()
        adaptive_plan.load(source)
        new_source = adaptive_plan.start_next(
            source,
            RoutedScope(
                goal=goal,
                requirements=requirement or [],
                files=file or [],
                checks=check or [],
                requested=complexity,
                testing=testing,
            ),
        )
        typer.echo(f"Adaptive route: {adaptive_plan.load(new_source).decision.complexity}")
        typer.echo(f"Session: {new_source}\nNext: orchestrator v2 plan '{new_source}'")
    except (OSError, ValueError, CodexError) as exc:
        fail(exc)


def plan_source(source: Path, timeout: int = 300):
    from codex_orchestrator.design import approve_design, run_design
    from codex_orchestrator.design_display import show_design

    state, path = adaptive_plan.prepare(source, timeout)
    if state is None or state.phase == "approved":
        return
    if adaptive_plan.load(source.resolve()).decision.complexity == "simple":
        show_design(state)
        if typer.confirm("Approve this exact bounded assignment?"):
            approve_design(state, path)
    else:
        run_design(state, path, timeout)
    if DesignSession.load(path).phase == "approved":
        typer.echo(f"Next: orchestrator v2 deliver '{source.resolve()}'")


@app.command()
def plan(source: Path, timeout: int = 300):
    """Generate only the appropriate plan, then request one design approval."""
    try:
        plan_source(source, timeout)
    except (OSError, ValueError, CodexError) as exc:
        fail(exc)


@app.command()
def status(source: Path):
    """Inspect the route, next checkpoint and exact task handoffs (no AI)."""
    try:
        source = source.resolve()
        policy = adaptive_plan.load(source)
        path = source.with_suffix(".design.json")
        result = {
            "route": policy.decision.model_dump(),
            "testing_policy": policy.scope.testing,
            "checkpoint": recovery.inspect_project(source).model_dump(),
        }
        if path.exists():
            state = DesignSession.load(path)
            if state.revisions:
                result["handoffs"] = manifest(state)
        typer.echo(json.dumps(result, indent=2))
    except (OSError, ValueError, CodexError) as exc:
        fail(exc)


@app.command()
def deliver(source: Path, retry: bool = False, retry_review: bool = False):
    """Continue the next approved feature, preserving all existing writer and Git gates."""
    from codex_orchestrator import cycle_manager
    from codex_orchestrator.cycle_navigation import merge_stage
    from codex_orchestrator.feature_delivery import deliver_feature

    try:
        source = source.resolve()
        adaptive_plan.load(source)
        cycle_manager.require_active(source)
        path = source.with_suffix(".design.json")
        state = DesignSession.load(path)
        if state.phase != "approved":
            raise ValueError("Approve the V2 plan first.")
        snapshot = recovery.inspect_project(source)
        if snapshot.status in {"active", "recoverable", "unknown"}:
            raise ValueError(snapshot.next_action)
        stage, base = stage_branches.next_stage(state, path)
        if stage is None:
            if snapshot.status == "complete":
                from codex_orchestrator.cycle_cli import finish

                finish(source, changes=None, feedback=None)
            else:
                typer.echo(snapshot.next_action)
            return
        if snapshot.status == "merge_pending":
            merge_stage(source, state, stage)
        else:
            deliver_feature(source, stage, base, retry=retry, retry_review=retry_review)
    except (OSError, ValueError, CodexError) as exc:
        fail(exc)


@app.command("benchmark")
def compare(
    source: Path,
    v1_source: Path | None = None,
    direct_log: Path | None = None,
    direct_summary: Path | None = None,
    same_workload: bool = False,
    acceptance_file: Path | None = None,
):
    """Compare saved V2, optional V1 and ordinary Codex observations without inference."""
    from codex_orchestrator.adaptive_benchmark import benchmark

    try:
        typer.echo(
            json.dumps(
                benchmark(
                    source,
                    v1_source=v1_source,
                    direct_log=direct_log,
                    direct_summary=direct_summary,
                    same_workload=same_workload,
                    acceptance_file=acceptance_file,
                ),
                indent=2,
            )
        )
    except (OSError, ValueError, CodexError) as exc:
        fail(exc)
