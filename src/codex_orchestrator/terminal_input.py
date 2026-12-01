"""Keep a single editable input line while a worker updates its saved state."""

import asyncio
import select
import sys
from functools import partial
from pathlib import Path

import typer
from prompt_toolkit import PromptSession
from prompt_toolkit.application import run_in_terminal
from prompt_toolkit.output import create_output

from codex_orchestrator.execution import is_busy
from codex_orchestrator.run_store import Run
from codex_orchestrator.terminal_recording import TerminalOutput


async def watch_worker(prompt, project: Path, run_file: Path | None) -> None:
    stamp = None
    previous = None
    while True:
        if run_file is not None:
            try:
                stat = run_file.stat()
                changed = (stat.st_mtime_ns, stat.st_size)
                if changed != stamp:
                    run = Run.load(run_file)
                    stamp = changed
                    snapshot = (run.status, run.thread_id)
                    if previous is not None and snapshot != previous:
                        detail = " · Codex chat available" if run.thread_id else ""
                        message = f"Organizer: {run.task_id} — {run.status}{detail}"
                        await run_in_terminal(partial(typer.echo, message))
                    previous = snapshot
            except (OSError, ValueError):
                # An unavailable snapshot should not take away the input line.
                pass
        if not is_busy(project) and not prompt.default_buffer.text:
            if not prompt.app.is_done:
                prompt.app.exit(result=None)
            return
        await asyncio.sleep(0.25)


def active_input(project: Path, run_file: Path | None) -> str | None:
    if not sys.stdin.isatty():
        return typer.prompt("You")
    if not sys.stdout.isatty():
        if select.select([sys.stdin], [], [], 0.5)[0]:
            line = sys.stdin.readline()
            return line.strip() if line else ":save"
        return None
    # The prompt renderer redraws the user's draft. Record only meaningful output,
    # such as the state updates printed above the prompt via Typer.
    stream = sys.stdout.stream if isinstance(sys.stdout, TerminalOutput) else sys.stdout
    prompt = PromptSession(output=create_output(stdout=stream))
    try:
        return prompt.prompt(
            "You: ",
            pre_run=lambda: prompt.app.create_background_task(
                watch_worker(prompt, project, run_file)
            ),
        )
    except EOFError:
        return ":save"
