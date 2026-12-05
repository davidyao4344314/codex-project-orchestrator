"""Explicit user authorization of one assignment's public-source evidence."""

from pathlib import Path
from typing import Annotated

import typer

from codex_orchestrator import network_access
from codex_orchestrator.coordination_store import design_fingerprint
from codex_orchestrator.design_models import DesignSession

app = typer.Typer(no_args_is_help=True)


def design_path(source):
    return source.resolve().with_suffix(".design.json")


@app.command()
def approve(
    source: Path, task: str, url: Annotated[list[str] | None, typer.Option("--url")] = None
):
    """Approve exact public HTTPS pages exclusively for the selected task."""
    try:
        path = design_path(source)
        state = DesignSession.load(path)
        urls = network_access.sources_for(state, task, url or ())
        revision = design_fingerprint(state)
        typer.echo(f"Task: {task} · design revision {len(state.revisions)}")
        for item in urls:
            typer.echo(f"  GET {item}")
        typer.echo(
            "Only these public pages and their robots.txt may be retrieved; "
            "no credentials or forms."
        )
        if not typer.confirm("Approve these sources?"):
            return
        network_access.approve(path, task, urls, confirmed=True, expected_revision=revision)
        typer.echo("Sources approved. No network request or model call was made.")
    except (OSError, ValueError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from exc


@app.command()
def status(source: Path, task: str):
    """Show the current task's source approval without contacting the internet."""
    try:
        path = design_path(source)
        state = DesignSession.load(path)
        approval = network_access.approval_for(state, path, task)
        typer.echo(
            approval.model_dump_json(indent=2) if approval else "No current source approval."
        )
        if approval:
            try:
                receipt = network_access.evidence_for(
                    state, path, network_access.task_for(state, task)
                )
                typer.echo(f"Ready: {len(receipt.observations)} current source observations.")
            except ValueError as exc:
                typer.echo(str(exc))
    except (OSError, ValueError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from exc


@app.command("check")
def check_sources(source: Path, task: str):
    """Run bounded HTTPS checks for explicitly approved sources (zero AI usage)."""
    try:
        receipt = network_access.check(design_path(source), task)
        for observed in receipt.observations:
            typer.echo(f"{observed.status}: {observed.url} — {observed.note}")
        if any(item.status != "observed" for item in receipt.observations):
            raise typer.Exit(1)
        typer.echo("Source evidence saved. Retry or resume the assignment when ready.")
    except (OSError, ValueError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from exc
