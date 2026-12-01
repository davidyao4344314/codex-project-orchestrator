import asyncio

from prompt_toolkit import PromptSession
from prompt_toolkit.input import create_pipe_input
from prompt_toolkit.output import DummyOutput

from codex_orchestrator import terminal_input
from codex_orchestrator.run_store import Run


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
