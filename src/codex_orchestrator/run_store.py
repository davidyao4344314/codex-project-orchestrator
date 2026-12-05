"""Validated run snapshots and bounded log reads, independent of UI and processes."""

import os
import stat
import time
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field

from codex_orchestrator.session import SessionData
from codex_orchestrator.session_manager import TokenUsage


class Run(SessionData):
    id: str
    created_at: float = Field(default_factory=time.time)
    task_id: str
    agent_id: str
    revision: int = Field(ge=1)
    status: Literal["starting", "running", "stopped", "completed", "failed", "blocked"] = "starting"
    thread_id: str | None = None
    resume_thread_id: str | None = None
    session_turn_id: str | None = None
    token_usage: TokenUsage | None = None
    session_warning: str | None = None
    branch: str | None = None
    agent_branch: str | None = None
    agent_worktree: str | None = None
    agent_commit: str | None = None
    worker_pid: int | None = None
    worker_started: str | None = None
    cleanup_pending: bool = False
    worker_exit_code: int | None = None
    cleanup_receipt_digest: str | None = None
    recovery_from: str | None = None
    feedback_id: str | None = None
    model: str | None = None
    requested_effort: str | None = None
    prompt: str
    prompt_digest: str | None = None
    full_prompt_bytes: int | None = None
    context_bytes: int | None = None
    reused_context_files: int = 0
    error: str | None = None
    stop_reason: Literal["user", "inactivity", "time_limit"] | None = None
    verified: bool = False
    verification_source: Literal["human", "automated"] | None = None
    worker_contract_version: Literal[1] | None = None
    worker_profile: str | None = None
    worker_result_digest: str | None = None
    worker_spec_digest: str | None = None
    workspace_before_digest: str | None = None
    workspace_after_digest: str | None = None
    context_digest: str | None = None
    handoff_summary: str | None = None
    handoff_truncated: bool = False

    @property
    def usage_limit_interrupted(self) -> bool:
        """Recognize a provider usage-limit failure, including old saved runs."""
        message = (self.error or "").casefold()
        return self.status == "failed" and any(
            phrase in message
            for phrase in ("hit your usage limit", "usage limit reached", "usage_limit_reached")
        )


def run_directory(path):
    return path.parent / (path.stem + ".runs")


@lru_cache(maxsize=128)
def _read_run(path: Path, modified_ns: int, size: int) -> Run:
    return Run.load(path)


def runs(path: Path) -> list[Run]:
    snapshots = []
    for file in run_directory(path).glob("*/run.json"):
        stat = file.stat()
        # Return independent snapshots so callers cannot mutate cached state.
        snapshots.append(_read_run(file, stat.st_mtime_ns, stat.st_size).model_copy(deep=True))
    return sorted(snapshots, key=lambda run: run.created_at)


def latest_runs(path: Path, revision: int) -> dict[str, Run]:
    return {run.task_id: run for run in runs(path) if run.revision == revision}


def read_tail(path: Path, *, max_bytes: int = 256 * 1024, lines: int = 60) -> list[str]:
    """Bound log previews in both disk IO and memory, including incomplete writes."""
    if max_bytes < 1 or lines < 1:
        raise ValueError("Tail limits must be positive.")
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise OSError("Log preview requires a regular file.")
        stream.seek(0, 2)
        start = max(0, stream.tell() - max_bytes)
        stream.seek(start)
        data = stream.read(max_bytes)
    if start:
        _, _, data = data.partition(b"\n")
    return data.decode("utf-8", errors="replace").splitlines()[-lines:]
