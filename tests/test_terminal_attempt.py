import json
from subprocess import CalledProcessError

import pytest

from codex_orchestrator import execution
from codex_orchestrator.run_store import Run, run_directory
from codex_orchestrator.terminal_attempt import select_attempt, show_attempt, task_attempts
from codex_orchestrator.worker_models import ObservedChange, WorkerEvidence
from codex_orchestrator.worker_runtime import prompt_digest


def save_attempt(path, attempt_id, prompt, thread_id=None, **overrides):
    data = dict(
        id=attempt_id,
        task_id="T1",
        agent_id="backend",
        revision=1,
        prompt=prompt,
        prompt_digest=prompt_digest(prompt),
        thread_id=thread_id,
    )
    run = Run(**(data | overrides))
    run.save(run_directory(path) / run.id / "run.json")
    return run


def test_open_and_context_use_exact_historical_attempt(tmp_path, monkeypatch, capsys):
    path = tmp_path / "design.json"
    old = save_attempt(
        path,
        "old-run",
        "old context",
        "12345678-1234-1234-1234-123456789abc",
        created_at=1,
        status="failed",
    )
    current = save_attempt(
        path,
        "current-run",
        "new context",
        "12345678-1234-1234-1234-123456789def",
        created_at=2,
        revision=2,
    )
    assert [run.id for run in task_attempts(path, "T1")] == [current.id, old.id]
    selected = select_attempt(path, "T1", old.id)
    opened = []
    monkeypatch.setattr(execution, "open_chat", opened.append)
    show_attempt(path, selected, "chat")
    assert opened == [old.thread_id]
    show_attempt(path, selected, "context")
    output = capsys.readouterr().out
    assert "revision 1" in output and "old context" in output
    assert "new context" not in output
    show_attempt(path, select_attempt(path, "T1", current.id), "context")
    assert "new context" in capsys.readouterr().out
    with pytest.raises(ValueError, match="exact saved run ID"):
        select_attempt(path, "T1", "old")
    with pytest.raises(ValueError, match="exact saved run ID"):
        select_attempt(path, "T2", old.id)


def test_missing_and_failed_chat_open_keep_local_actions(tmp_path, monkeypatch, capsys):
    path = tmp_path / "design.json"
    run = save_attempt(path, "waiting", "prompt")
    calls = []

    def fail(thread_id):
        calls.append(thread_id)
        raise CalledProcessError(1, "open")

    monkeypatch.setattr(execution, "open_chat", fail)
    show_attempt(path, run, "chat")
    assert "has not reported a thread ID" in capsys.readouterr().out
    assert not calls
    run.thread_id = "12345678-1234-1234-1234-123456789abc"
    show_attempt(path, run, "chat")
    output = capsys.readouterr().out
    assert calls == [run.thread_id]
    assert run.thread_id in output
    assert "Use context or output" in output


def test_preview_escapes_untrusted_terminal_controls_and_redacts_sensitive_values(tmp_path, capsys):
    path = tmp_path / "design.json"
    secret = "x" * 24
    prompt = "Write notes\napi_key=" + secret + "\n\x1b[2J\u202eInjected"
    run = save_attempt(path, "task-run", prompt)
    show_attempt(path, run, "context")
    output = capsys.readouterr().out
    assert "Write notes" in output and "Injected" in output
    assert "Possible sensitive content omitted" in output
    assert secret not in output and "\x1b" not in output and "\u202e" not in output


def test_output_uses_bounded_matching_attempt_artifacts(tmp_path, capsys):
    path = tmp_path / "design.json"
    run = save_attempt(path, "old-run", "context")
    folder = run_directory(path) / run.id
    message = {
        "type": "item.completed",
        "item": {"type": "agent_message", "text": "Saved worker message"},
    }
    (folder / "events.jsonl").write_text("old" * 100_000 + "\n" + json.dumps(message) + "\n{")
    WorkerEvidence(
        changes=[
            ObservedChange(path="notes.py", before_sha256=None, after_sha256=None, diff="+note")
        ],
        check_matches={"pytest": "event-1"},
    ).save(folder / "worker_evidence.json")
    newer = save_attempt(path, "new-run", "new context")
    (run_directory(path) / newer.id / "events.jsonl").write_text(
        json.dumps(message | {"item": {"type": "agent_message", "text": "other run"}})
    )
    show_attempt(path, run, "output")
    output = capsys.readouterr().out
    assert "Saved worker message" in output
    assert "Observed change · notes.py" in output and "+note" in output
    assert "Observed check · pytest · event-1" in output
    assert "other run" not in output and "oldold" not in output
    assert str(folder) in output


def test_symlink_artifact_is_not_read(tmp_path, capsys):
    path = tmp_path / "design.json"
    run = save_attempt(path, "run", "context")
    folder = run_directory(path) / run.id
    external = tmp_path / "other.jsonl"
    external.write_text(
        json.dumps(
            {"type": "item.completed", "item": {"type": "agent_message", "text": "external"}}
        )
    )
    (folder / "events.jsonl").symlink_to(external)
    show_attempt(path, run, "output")
    assert "external" not in capsys.readouterr().out


def test_non_native_launcher_reports_browser_rejection(monkeypatch):
    import webbrowser

    monkeypatch.setattr(execution.sys, "platform", "linux")
    monkeypatch.setattr(webbrowser, "open", lambda url: False)
    with pytest.raises(OSError, match="No browser accepted"):
        execution.open_chat("12345678-1234-1234-1234-123456789abc")
