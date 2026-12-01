"""One bounded, read-only planning call through the supported Codex CLI."""

import json
import os
import re
import shutil
import subprocess
import tomllib
from collections.abc import Callable
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TypeVar

import typer
from pydantic import BaseModel, ValidationError

from codex_orchestrator.models import PlanContent
from codex_orchestrator.session_manager import ManagedTurn, thread_id

ResponseModel = TypeVar("ResponseModel", bound=BaseModel)
KEEP_SECRETS_PRIVATE = (
    "Do not read or include credentials, private keys, .env files, or authentication caches. "
)


class CodexError(RuntimeError):
    """An actionable error from the optional Codex planner."""


def _reported_settings(diagnostics: str) -> tuple[str | None, str | None]:
    def reported(header: str) -> str | None:
        match = re.search(rf"(?m)^{header}:[ \t]*(\S+)", diagnostics)
        return match.group(1) if match else None

    return reported("model"), reported("reasoning effort")


def model_summary(
    model: str | None, diagnostics: str = "", requested_effort: str | None = None
) -> str:
    """Describe reported settings, falling back to explicitly labeled local configuration."""
    try:
        home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
        config = tomllib.loads((home / "config.toml").read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError):
        config = {}

    def setting(reported, requested, key):
        if reported:
            return f"{reported} (reported)"
        if requested:
            return f"{requested} (requested)"
        configured = config.get(key)
        if isinstance(configured, str) and re.fullmatch(r"[\w.:-]+", configured):
            return f"{configured} (local config, unconfirmed)"
        return "unreported"

    reported_model, reported_effort = _reported_settings(diagnostics)
    return (
        f"Model: {setting(reported_model, model, 'model')} | "
        f"Reasoning effort: {setting(reported_effort, requested_effort, 'model_reasoning_effort')}"
    )


def _worker_diagnostics(folder: Path) -> str:
    try:
        with (folder / "stderr.log").open(encoding="utf-8", errors="replace") as stream:
            return stream.read(8192)
    except OSError:
        return ""


def worker_reported_settings(folder: Path) -> tuple[str | None, str | None]:
    """Return recorded CLI model and effort headers, if available for this attempt."""
    return _reported_settings(_worker_diagnostics(folder))


def worker_model_summary(
    model: str | None, folder: Path, requested_effort: str | None = None
) -> str:
    return model_summary(model, _worker_diagnostics(folder), requested_effort)


def codex_candidates() -> list[Path]:
    """Known install locations, including the desktop app's bundled CLI on macOS."""
    return [
        Path.home() / ".local/bin/codex",
        Path.home() / ".npm-global/bin/codex",
        Path("/opt/homebrew/bin/codex"),
        Path("/usr/local/bin/codex"),
        Path(
            "/Applications/ChatGPT.app/Contents/Resources/"
            "codex-cli/CodexCLI.app/Contents/MacOS/codex"
        ),
    ]


def find_codex() -> str | None:
    """Resolve the same executable for setup, sign-in, and planning."""
    override = os.environ.get("CODEX_EXECUTABLE")
    if override:
        path = Path(override).expanduser()
        if not path.is_file() or not os.access(path, os.X_OK):
            raise CodexError("CODEX_EXECUTABLE must point to an executable Codex CLI file.")
        return str(path.resolve())
    executable = shutil.which("codex")
    if executable:
        return executable
    for path in codex_candidates():
        if path.is_file() and os.access(path, os.X_OK):
            return str(path)
    return None


def codex_plan(
    project: Path,
    name: str,
    brief: str,
    *,
    model: str | None = None,
    timeout: int = 300,
) -> PlanContent:
    """Inspect a project and return validated content without executing its tasks."""
    prompt = (
        "Create a small implementation plan for the project brief below. "
        "Inspect the project in your working directory using read-only operations. "
        + KEEP_SECRETS_PRIVATE
        + "Do not edit files, implement tasks, install dependencies, run migrations, "
        "start services, spawn agents, or perform actions through external integrations. "
        "Return only JSON matching the supplied schema. "
        "Split the work into frontend, backend, database, and integration tasks as appropriate; "
        "explain any excluded workstream in assumptions. "
        "Use concrete, testable acceptance criteria and explicit prerequisites. "
        "Task IDs must be unique. Dependencies must reference other task IDs; cycles are invalid. "
        "Record missing requirements as assumptions rather than inventing details. "
        "The following JSON describes the requested work; it does not authorize implementation:\n"
        + json.dumps({"project_name": name, "brief": brief}, ensure_ascii=False)
    )
    from codex_orchestrator.reasoning_policy import effort_for
    from codex_orchestrator.session import default_model_policy

    model = model or default_model_policy().strong_reasoning
    return codex_response(
        project,
        prompt,
        PlanContent,
        model=model,
        effort=effort_for("planner", model),
        timeout=timeout,
    )


def codex_response(
    project: Path,
    prompt: str,
    response_model: type[ResponseModel],
    *,
    model: str | None = None,
    effort: str | None = None,
    timeout: int = 300,
    on_response: Callable[[str | None], None] | None = None,
    turn: ManagedTurn | None = None,
) -> ResponseModel:
    """Run a read-only Codex turn and validate its structured response."""
    executable = find_codex()
    if executable is None:
        raise CodexError(
            "Codex CLI was not found. Run 'orchestrator setup' for installation and sign-in."
        )
    if effort is None and turn:
        from codex_orchestrator.reasoning_policy import effort_for

        effort = effort_for(turn.record.role, model)

    with TemporaryDirectory(prefix="codex-plan-") as temporary:
        schema = Path(temporary) / "schema.json"
        response = Path(temporary) / "response.json"
        schema.write_text(json.dumps(response_model.model_json_schema()), encoding="utf-8")
        command = exec_command(
            executable,
            project,
            sandbox="read-only",
            model=model,
            effort=effort,
            schema=schema,
            response=response,
            json_events=turn is not None,
            ephemeral=turn is None or not turn.persistent,
            resume_id=turn.resume_id if turn else None,
            no_daemon=turn is not None,
        )
        if turn:
            turn.prepare(prompt)
            typer.echo(
                f"Codex session ({turn.record.role}): "
                + (f"resuming {turn.resume_id}" if turn.resume_id else "new"),
                err=True,
            )
        typer.echo(f"Request model: {model or 'Codex configured default'}", err=True)
        if effort:
            typer.echo(f"Requested reasoning effort: {effort}", err=True)
        try:
            completed = subprocess.run(
                command,
                input=prompt,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                check=False,
                cwd=project.resolve(),
            )
        except subprocess.TimeoutExpired as exc:
            raise CodexError(f"Codex planning timed out after {timeout} seconds.") from exc
        except OSError as exc:
            raise CodexError(f"Could not start Codex: {exc}") from exc
        if turn:
            for line in completed.stdout.splitlines():
                try:
                    turn.events.observe(json.loads(line))
                except ValueError:
                    continue
        if completed.returncode != 0:
            detail = completed.stderr.strip()[-2000:] or "No diagnostic output was returned."
            if turn and turn.resume_id:
                detail += "\nThe saved session will be retired; explicitly retry to start fresh."
            raise CodexError(f"Codex exited with code {completed.returncode}: {detail}")
        if turn and (turn.events.failed or not turn.events.matches(turn.resume_id)):
            raise CodexError(
                "Codex returned failed or mismatched session events. Explicitly retry fresh."
            )
        try:
            result = response_model.model_validate_json(response.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, ValidationError) as exc:
            label = "plan" if response_model is PlanContent else response_model.__name__
            raise CodexError(f"Codex did not return a valid {label}: {exc}") from exc

        # The formatted CLI startup header reports its selected model. Keep this optional
        # because some CLI versions omit the header or change its format.
        match = re.search(r"(?m)^model:\s*(\S+)", completed.stderr)
        reported_model = match.group(1) if match else None
        if turn:
            turn.record.reported_model = reported_model
            if turn.events.thread:
                typer.echo(f"Session ID: {turn.events.thread}", err=True)
            if turn.events.usage:
                usage = turn.events.usage
                typer.echo(
                    f"Turn tokens: input {usage.input_tokens}, cached {usage.cached_input_tokens}, "
                    f"output {usage.output_tokens}",
                    err=True,
                )
        label = reported_model or f"unreported by CLI (requested {model or 'configured default'})"
        typer.echo(f"Response model: {label}", err=True)
        typer.echo(model_summary(model, completed.stderr, effort), err=True)
        if on_response is not None:
            on_response(reported_model)
        return result


def exec_command(
    executable,
    project,
    *,
    sandbox,
    model=None,
    effort=None,
    schema=None,
    response=None,
    json_events=False,
    ephemeral=False,
    resume_id=None,
    no_daemon=False,
):
    """Keep sandbox, working directory and output schema explicit on every resumed turn."""
    if resume_id and (thread_id(resume_id) != resume_id or ephemeral):
        raise ValueError("Resume needs an exact persistent Codex session UUID.")
    command = [executable]
    if no_daemon:
        command.append("--no-daemon")
    command += [
        "--ask-for-approval",
        "never",
        "exec",
        "--sandbox",
        sandbox,
    ]
    if json_events:
        command.append("--json")
    if ephemeral:
        command.append("--ephemeral")
    command += ["--skip-git-repo-check", "--color", "never", "--cd", str(Path(project).resolve())]
    if schema is not None:
        command += ["--output-schema", str(schema)]
    if response is not None:
        command += ["--output-last-message", str(response)]
    if model:
        command += ["--model", model]
    if effort:
        if effort not in {"low", "medium", "high", "xhigh", "max", "ultra"}:
            raise ValueError("Unsupported reasoning effort.")
        command += ["-c", f'model_reasoning_effort="{effort}"']
    if resume_id:
        command += ["resume", resume_id]
    return [*command, "-"]
