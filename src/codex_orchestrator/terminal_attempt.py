"""Read-only terminal actions for one saved worker attempt."""

import json
import unicodedata
from pathlib import Path
from subprocess import SubprocessError
from typing import Literal

import typer

from codex_orchestrator import execution
from codex_orchestrator.recovery_brief import safe_folder
from codex_orchestrator.run_store import Run, read_tail, runs
from codex_orchestrator.sensitive_data import check_text
from codex_orchestrator.worker_models import WorkerEvidence, artifact_digest
from codex_orchestrator.worker_results import load_result
from codex_orchestrator.worker_runtime import MAX_WORKER_PROMPT_BYTES, prompt_digest
from codex_orchestrator.worker_watchdog import progress_summary

AttemptAction = Literal["chat", "context", "output"]
_OUTPUT_BYTES = 8 * 1024
_EVIDENCE_BYTES = 2 * 1024 * 1024


def task_attempts(path: Path, task_id: str) -> list[Run]:
    return [run for run in reversed(runs(path)) if run.task_id == task_id]


def select_attempt(path: Path, task_id: str, run_id: str) -> Run:
    matches = [run for run in task_attempts(path, task_id) if run.id == run_id]
    if len(matches) != 1:
        raise ValueError("An exact saved run ID for this task is required.")
    return matches[0]


def _preview(text: str, limit: int = _OUTPUT_BYTES) -> str:
    # Escape terminal controls before printing worker-controlled data. Scan before
    # clipping so a credential crossing the preview boundary is still redacted.
    safe_lines = []
    for line in text.split("\n"):
        line = "".join(
            char
            if char == "\t" or unicodedata.category(char) not in {"Cc", "Cf"}
            else f"\\u{ord(char):04x}"
            for char in line
        )
        try:
            check_text(line, "terminal preview")
        except ValueError:
            line = "[Possible sensitive content omitted]"
        safe_lines.append(line)
    raw = "\n".join(safe_lines).encode("utf-8")
    if len(raw) <= limit:
        return raw.decode("utf-8")
    return raw[:limit].decode("utf-8", errors="ignore") + "\n[Preview truncated]"


def attempt_status_lines(
    folder: Path, run: Run, *, include_saved_progress=False
) -> tuple[str, ...]:
    """Bounded, safe diagnostics for live and stopped attempts."""
    lines = []
    live = run.status in {"starting", "running"}
    if (live or include_saved_progress) and not folder.is_symlink():
        if summary := progress_summary(folder, live=live):
            lines.append(f"Worker progress · {summary}")
    if run.stop_reason:
        reason = {
            "user": "requested by user",
            "inactivity": "inactivity limit",
            "time_limit": "execution time limit",
        }[run.stop_reason]
        lines.append(f"Stop reason · {reason}")
    if run.error:
        lines.append(f"Run error · {run.error}")
    if run.cleanup_pending:
        lines.append(
            "Cleanup pending · exit the organizer, then recover explicitly; do not retry yet."
        )
    if run.status == "stopped" and run.token_usage is None:
        lines.append("Token usage unknown for this stopped attempt (no CLI usage receipt).")
    return tuple(_preview(line, 1024) for line in lines)


def _artifact(folder: Path, name: str) -> Path:
    path = folder / name
    if path.is_symlink() or not path.is_file():
        raise FileNotFoundError(name)
    return path


def _report_lines(folder: Path, run: Run) -> list[str]:
    try:
        report = load_result(_artifact(folder, "worker_result.json"))
        if (report.task_id, report.agent_id, report.context_digest) != (
            run.task_id,
            run.agent_id,
            run.context_digest,
        ) or (run.worker_result_digest and artifact_digest(report) != run.worker_result_digest):
            raise ValueError("Worker report identity changed.")
    except FileNotFoundError:
        return []
    except (OSError, ValueError):
        return ["The saved worker report could not be validated."]
    return [
        f"Worker report ({report.outcome})",
        report.summary,
        *(f"Blocker · {blocker}" for blocker in report.blockers),
        *(f"Reported check · {c.check_id} · {c.outcome} · {c.detail}" for c in report.checks),
        *(f"Reported change · {change.path} · {change.description}" for change in report.changes),
        *(f"User check · {check}" for check in report.human_checks),
    ]


def _evidence_lines(folder: Path) -> list[str]:
    try:
        with _artifact(folder, "worker_evidence.json").open("rb") as stream:
            raw = stream.read(_EVIDENCE_BYTES + 1)
        if len(raw) > _EVIDENCE_BYTES:
            raise ValueError("Oversized evidence.")
        evidence = WorkerEvidence.model_validate_json(raw)
    except FileNotFoundError:
        return []
    except (OSError, ValueError):
        return ["The saved worker evidence could not be loaded for preview."]
    return [
        "Recorded execution evidence",
        *(f"Evidence violation · {violation}" for violation in evidence.violations),
        *(f"Observed check · {check} · {event}" for check, event in evidence.check_matches.items()),
        *(f"Observed command · exit {cmd.exit_code} · {cmd.command}" for cmd in evidence.commands),
        *(f"Observed change · {change.path}\n{change.diff or ''}" for change in evidence.changes),
    ]


def _messages(folder: Path) -> list[str]:
    try:
        tail = read_tail(_artifact(folder, "events.jsonl"))
    except OSError:
        return []
    messages = []
    for line in tail:
        try:
            event = json.loads(line)
        except ValueError:
            continue  # A live writer can leave a partial final record.
        item = event.get("item") if isinstance(event, dict) else None
        if (
            isinstance(item, dict)
            and item.get("type") == "agent_message"
            and isinstance(item.get("text"), str)
            and event.get("type") == "item.completed"
        ):
            messages.append(item["text"])
    return messages[-8:]


def show_attempt(path: Path, run: Run, action: AttemptAction) -> None:
    """Display saved data or ask the existing launcher to open the recorded thread."""
    typer.echo(_preview(f"{run.task_id} · revision {run.revision} · run {run.id} · {run.status}"))
    if action == "chat":
        if not run.thread_id:
            typer.echo("Codex has not reported a thread ID for this attempt yet.")
            return
        try:
            execution.open_chat(run.thread_id)
        except (OSError, ValueError, SubprocessError):
            typer.echo(
                _preview(f"Could not open the Codex chat. Recorded thread ID: {run.thread_id}")
            )
            typer.echo("Use context or output with this run ID to inspect the saved attempt.")
        else:
            typer.echo(_preview(f"Requested Codex chat for thread {run.thread_id}"))
        return

    folder = safe_folder(path, run.id)
    if folder.is_symlink():
        raise ValueError("The saved run folder must be a regular directory.")
    if action == "context":
        if run.prompt_digest and prompt_digest(run.prompt) != run.prompt_digest:
            typer.echo("The saved prompt differs from the recorded digest.")
        typer.echo("Saved worker prompt")
        typer.echo(_preview(run.prompt, MAX_WORKER_PROMPT_BYTES))
        typer.echo(_preview(f"Run record: {folder / 'run.json'}"))
        if (folder / "context.json").is_file() and not (folder / "context.json").is_symlink():
            typer.echo(_preview(f"Saved context package: {folder / 'context.json'}"))
        return

    details = attempt_status_lines(folder, run, include_saved_progress=True)
    for detail in details:
        typer.echo(detail)
    if messages := _messages(folder):
        typer.echo(_preview("Recent Codex messages\n" + "\n\n".join(messages)))
    report = _report_lines(folder, run)
    evidence = _evidence_lines(folder)
    for section in (report, evidence):
        if section:
            typer.echo(_preview("\n".join(section)))
    if not (details or messages or report or evidence):
        typer.echo("No saved worker output yet.")
    typer.echo(_preview(f"Saved execution artifacts: {folder}"))
