"""Keep a single editable input line while a worker updates its saved state."""

import asyncio
import os
import select
import stat
import sys
from contextlib import contextmanager
from functools import partial
from pathlib import Path

import typer
from prompt_toolkit import PromptSession
from prompt_toolkit.application import run_in_terminal
from prompt_toolkit.output import create_output

from codex_orchestrator.execution import is_busy
from codex_orchestrator.run_store import Run
from codex_orchestrator.terminal_recording import TerminalOutput


class PipeInput:
    """One line buffer shared by the ordinary prompts and worker polling."""

    def __init__(self, stream):
        self.stream = stream
        self.encoding = stream.encoding or "utf-8"
        self.errors = stream.errors or "strict"
        self.pending = bytearray()
        self.eof = False

    def fileno(self):
        return self.stream.fileno()

    def isatty(self):
        return False

    def readline_if_ready(self, timeout):
        if b"\n" not in self.pending and not self.eof:
            if not select.select([self.fileno()], [], [], timeout)[0]:
                return None
            chunk = os.read(self.fileno(), 4096)
            self.pending.extend(chunk)
            self.eof = not chunk
        end = self.pending.find(b"\n")
        if end < 0 and not self.eof:
            return None
        length = end + 1 if end >= 0 else len(self.pending)
        line = bytes(self.pending[:length])
        del self.pending[:length]
        return line.decode(self.encoding, self.errors).replace("\r\n", "\n")

    def readline(self):
        while (line := self.readline_if_ready(None)) is None:
            pass
        return line


@contextmanager
def pipe_stdin():
    """Install the shared buffer before the first chat prompt reads from stdin."""
    original = sys.stdin
    try:
        pipe = stat.S_ISFIFO(os.fstat(original.fileno()).st_mode)
    except (AttributeError, OSError, ValueError):
        pipe = False
    if not pipe:
        yield
        return
    sys.stdin = PipeInput(original)
    try:
        yield
    finally:
        sys.stdin = original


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
    if isinstance(sys.stdin, PipeInput):
        typer.echo("You: ", nl=False)
        while True:
            line = sys.stdin.readline_if_ready(0.25)
            if line is not None:
                if not line:
                    return ":save"
                if command := line.strip():
                    return command
                typer.echo("You: ", nl=False)
            if not is_busy(project) and not sys.stdin.pending:
                typer.echo()
                return None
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
