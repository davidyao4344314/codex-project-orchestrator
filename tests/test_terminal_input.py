import asyncio
import os
import subprocess
import sys
import threading
from queue import Queue

import typer
from prompt_toolkit import PromptSession
from prompt_toolkit.input import create_pipe_input
from prompt_toolkit.output import DummyOutput

from codex_orchestrator import execution, project_activity, terminal_input
from codex_orchestrator.run_store import Run


def test_silent_open_pipe_yields_on_worker_completion(tmp_path, monkeypatch):
    read_fd, write_fd = os.pipe()
    with os.fdopen(read_fd, encoding="utf-8") as reader:
        monkeypatch.setattr(sys, "stdin", reader)
        busy = threading.Event()
        busy.set()
        waiting = threading.Event()
        select = terminal_input.select.select

        def observe_select(*args):
            waiting.set()
            return select(*args)

        monkeypatch.setattr(terminal_input, "is_busy", lambda _: busy.is_set())
        monkeypatch.setattr(terminal_input.select, "select", observe_select)
        result = Queue()
        with terminal_input.pipe_stdin():
            thread = threading.Thread(
                target=lambda: result.put(terminal_input.active_input(tmp_path, None)),
                daemon=True,
            )
            try:
                thread.start()
                assert waiting.wait(timeout=1)
                busy.clear()
                assert result.get(timeout=2) is None
            finally:
                os.close(write_fd)
                thread.join(timeout=2)


def test_pipe_preserves_commands_across_nested_prompts(tmp_path, monkeypatch):
    read_fd, write_fd = os.pipe()
    with os.fdopen(read_fd, encoding="utf-8") as reader:
        monkeypatch.setattr(sys, "stdin", reader)
        monkeypatch.setattr(terminal_input, "is_busy", lambda _: True)
        try:
            os.write(write_fd, b"goal\n\nboard\nstatus\naccepted\n")
            with terminal_input.pipe_stdin():
                assert typer.prompt("Goal") == "goal"
                assert terminal_input.active_input(tmp_path, None) == "board"
                assert terminal_input.active_input(tmp_path, None) == "status"
                assert typer.prompt("Acceptance") == "accepted"
        finally:
            os.close(write_fd)


def test_pipe_preserves_partial_utf8_line_and_eof(tmp_path, monkeypatch):
    read_fd, write_fd = os.pipe()
    with os.fdopen(read_fd, encoding="utf-8") as reader:
        monkeypatch.setattr(sys, "stdin", reader)
        monkeypatch.setattr(terminal_input, "is_busy", lambda _: False)
        try:
            os.write(write_fd, b"caf\xc3")
            with terminal_input.pipe_stdin():
                assert sys.stdin.readline_if_ready(0) is None
                os.write(write_fd, b"\xa9\n")
                assert terminal_input.active_input(tmp_path, None) == "café"
        finally:
            os.close(write_fd)
        with terminal_input.pipe_stdin():
            assert terminal_input.active_input(tmp_path, None) == ":save"


def test_watchdog_stop_returns_control_even_with_silent_open_pipe(tmp_path, monkeypatch):
    project = tmp_path / "project"
    project.mkdir()
    folder = tmp_path / "run"
    folder.mkdir()
    run = Run(id="stalled", task_id="notes", agent_id="backend", revision=1, prompt="test")
    run.save(folder / "run.json")
    script = tmp_path / "fake_worker.py"
    script.write_text(
        "import sys,time\nsys.stdin.read()\n"
        'print(\'{"type":"thread.started","thread_id":'
        '"12345678-1234-1234-1234-123456789abc"}\', flush=True)\n'
        "time.sleep(60)\n"
    )
    popen = subprocess.Popen

    def spawn(command, **kwargs):
        if command[0] == "fake-codex":
            command = [sys.executable, str(script)]
        return popen(command, **kwargs)

    monkeypatch.setattr(execution.subprocess, "Popen", spawn)
    monkeypatch.setattr(execution, "RUN_IDLE_TIMEOUT_SECONDS", 0.8)
    monkeypatch.setattr(execution, "RUN_TIMEOUT_SECONDS", 5)
    lease = project_activity.create(project, "worker", run.id)
    stop = threading.Event()
    worker = threading.Thread(
        target=execution._worker,
        args=(
            "fake-codex",
            str(project),
            folder,
            execution.project_lock(project),
            stop,
            None,
            lease,
        ),
        daemon=True,
    )
    read_fd, write_fd = os.pipe()
    with os.fdopen(read_fd, encoding="utf-8") as reader:
        monkeypatch.setattr(sys, "stdin", reader)
        with terminal_input.pipe_stdin():
            result = Queue()
            waiting = threading.Thread(
                target=lambda: result.put(terminal_input.active_input(project, None)),
                daemon=True,
            )
            try:
                worker.start()
                waiting.start()
                assert result.get(timeout=5) is None
                finished = Run.load(folder / "run.json")
                assert finished.status == "stopped" and finished.stop_reason == "inactivity"
                assert not execution.is_busy(project)
            finally:
                os.close(write_fd)
                stop.set()
                worker.join(timeout=3)
                waiting.join(timeout=2)


def test_worker_completion_redraw_preserves_partially_typed_command(tmp_path, monkeypatch):
    file = tmp_path / "run.json"
    run = Run(id="example", task_id="notes", agent_id="backend", revision=1, prompt="hello")
    run.status = "running"
    run.save(file)
    busy = True
    monkeypatch.setattr(terminal_input, "is_busy", lambda _: busy)

    async def exercise():
        updated = asyncio.Event()
        messages = []

        def echo(message):
            messages.append(message)
            updated.set()

        monkeypatch.setattr(terminal_input.typer, "echo", echo)
        with create_pipe_input() as pipe:
            prompt = PromptSession(input=pipe, output=DummyOutput())
            reading = asyncio.create_task(
                prompt.prompt_async(
                    "You: ",
                    pre_run=lambda: prompt.app.create_background_task(
                        terminal_input.watch_worker(prompt, tmp_path, file)
                    ),
                )
            )
            pipe.send_text("boa")
            while prompt.default_buffer.text != "boa":
                await asyncio.sleep(0.01)
            nonlocal busy
            run.status = "completed"
            run.save(file)
            busy = False
            await updated.wait()
            assert not reading.done()
            assert prompt.default_buffer.text == "boa"
            pipe.send_text("rd\n")
            assert await reading == "board"
        assert messages == ["Organizer: notes — completed"]

    asyncio.run(asyncio.wait_for(exercise(), timeout=5))
