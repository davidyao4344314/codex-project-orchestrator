"""Conversational terminal over existing cycle checkpoints."""

import select
import sys
from pathlib import Path

import typer

from codex_orchestrator import (
    coordinator,
    cycle_manager,
    execution,
    recovery,
    stage_branches,
    token_budget,
    usage_report,
)
from codex_orchestrator.codex import CodexError, worker_model_summary
from codex_orchestrator.cycle_store import find_history, histories
from codex_orchestrator.design_models import DesignSession
from codex_orchestrator.feature_delivery import deliver_feature
from codex_orchestrator.run_store import latest_runs, run_directory


def open_project(project: Path, directory: Path) -> Path:
    project = project.resolve()
    directory = directory.resolve()
    for file, history in histories(directory):
        if Path(history.project).resolve() == project:
            return file.parent / history.cycles[-1].session_name
    goal = typer.prompt("Organizer: What would you like to build?")
    return cycle_manager.create_project(project, goal, directory)


def show_progress(source: Path) -> None:
    state = recovery.inspect_project(source)
    typer.echo(f"Organizer: {state.status}. {state.next_action}")
    if state.task_id:
        typer.echo(f"Task: {state.task_id}")


def advance_one(path, stage_id, project, *, retry=False):
    while True:
        schedule = coordinator.stage_schedule(path, stage_id)
        if schedule.status in {"accepted", "awaiting_stage_acceptance"}:
            return schedule
        if schedule.status == "awaiting_verification":
            task = next(t for t in schedule.tasks if t.status == "awaiting_verification")
            execution.verify_run(path, task.run_id, automated=True)
        elif schedule.status == "ready" or (schedule.status == "blocked" and retry):
            run = coordinator.run_next(path, stage_id, retry=retry)
            typer.echo(f"Organizer: {run.task_id} is working (agent {run.agent_id}).")
            typer.echo("You can ask for progress, usage, or pause after this task.")
            return None
        else:
            raise ValueError(schedule.reason or f"Stage is {schedule.status}.")


def active_input():
    """Poll terminal input while a worker runs. All prompts have one reader."""
    if not sys.stdin.isatty():
        return typer.prompt("You")
    if select.select([sys.stdin], [], [], 0.5)[0]:
        line = sys.stdin.readline()
        return line.strip() if line else ":save"
    return None


def continue_cycle(source, timeout, *, retry=False):
    from codex_orchestrator import cycle_cli
    from codex_orchestrator.cycle_navigation import merge_stage

    snapshot = recovery.inspect_project(source)
    path = source.with_suffix(".design.json")
    if snapshot.view in {"Requirements", "Technical design"}:
        cycle_cli.combined_plan(source, timeout=timeout)
        snapshot = recovery.inspect_project(source)
        if snapshot.view in {"Requirements", "Technical design"}:
            return False
    if snapshot.status == "complete":
        cycle_cli.finish(source, changes=None, feedback=None)
        return False
    state = DesignSession.load(path)
    stage, base = stage_branches.next_stage(state, path)
    if not stage:
        show_progress(source)
        return False
    if snapshot.status == "merge_pending":
        merge_stage(source, state, stage)
        return False
    deliver_feature(source, stage, base, retry=retry, advance=advance_one)
    return execution.is_busy(Path(state.project))


def run(project: Path, directory: Path, *, timeout: int = 300) -> None:
    source = open_project(project, directory)
    _, history = find_history(source)
    typer.echo(f"Organizer: Goal — {history.cycles[-1].goal}")
    typer.echo("Ask for progress, token usage, or say continue. Type :save to exit.")
    advancing = False
    while True:
        busy = execution.is_busy(project)
        if advancing and not busy:
            advancing = False
            try:
                path = source.with_suffix(".design.json")
                state = DesignSession.load(path)
                finished = max(
                    latest_runs(path, len(state.revisions)).values(),
                    key=lambda run: run.created_at,
                    default=None,
                )
                if finished:
                    typer.echo(f"Organizer: {finished.task_id} — {finished.status}")
                    typer.echo(
                        worker_model_summary(finished.model, run_directory(path) / finished.id)
                    )
                advancing = continue_cycle(source, timeout)
            except (OSError, ValueError, CodexError, typer.Exit) as exc:
                typer.echo(f"Organizer: {exc}. Progress saved.")
            continue
        raw = active_input() if busy else typer.prompt("You")
        if raw is None:
            continue
        message = raw.strip().casefold()
        if message in {":save", "exit", "quit"}:
            return
        if message in {"status", "progress", "show progress", "what are you doing?"}:
            show_progress(source)
        elif message in {"usage", "tokens", "show token usage"}:
            typer.echo("\n".join(usage_report.summary_lines(usage_report.usage_report(source))))
            typer.echo(token_budget.describe(token_budget.status(source)))
        elif message in {"pause", "pause after this task"}:
            advancing = False
            typer.echo("Organizer: Future dispatch paused.")
        elif message in {"continue", "plan", "start", "retry", "resume"}:
            if busy:
                advancing = True
                typer.echo("Organizer: Current worker is still running.")
                continue
            try:
                advancing = continue_cycle(source, timeout, retry=message == "retry")
            except (OSError, ValueError, CodexError, typer.Exit) as exc:
                typer.echo(f"Organizer: {exc}. Progress saved.")
        else:
            typer.echo("Organizer: Say what you want to do: continue, progress, usage, or :save.")
