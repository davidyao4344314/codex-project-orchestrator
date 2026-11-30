"""Conversational terminal over existing cycle checkpoints."""

from pathlib import Path

import typer

from codex_orchestrator import cycle_manager, recovery, token_budget, usage_report
from codex_orchestrator.cycle_store import find_history, histories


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


def run(project: Path, directory: Path, *, timeout: int = 300) -> None:
    from codex_orchestrator import cycle_cli

    source = open_project(project, directory)
    _, history = find_history(source)
    typer.echo(f"Organizer: Goal — {history.cycles[-1].goal}")
    typer.echo("Ask for progress, token usage, or say continue. Type :save to exit.")
    while True:
        message = typer.prompt("You").strip().casefold()
        if message in {":save", "exit", "quit"}:
            return
        if message in {"status", "progress", "show progress", "what are you doing?"}:
            show_progress(source)
        elif message in {"usage", "tokens", "show token usage"}:
            typer.echo("\n".join(usage_report.summary_lines(usage_report.usage_report(source))))
            typer.echo(token_budget.describe(token_budget.status(source)))
        elif message in {"continue", "plan", "start"}:
            cycle_cli.combined_plan(source, timeout=timeout)
        else:
            typer.echo("Organizer: Say what you want to do: continue, progress, usage, or :save.")
