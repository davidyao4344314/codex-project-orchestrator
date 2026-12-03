"""Monotonic worker supervision and small, read-only progress checkpoints."""

import os
import signal
import stat
import threading
import time
from pathlib import Path
from typing import Literal

from pydantic import Field

from codex_orchestrator.session import SessionData
from codex_orchestrator.session_manager import digest, thread_id

StopReason = Literal["user", "inactivity", "time_limit"]
PROGRESS_FILE = "progress.json"
POLL_SECONDS = 0.25
ITEM_TYPES = {
    "agent_message",
    "reasoning",
    "command_execution",
    "file_change",
    "mcp_tool_call",
    "web_search",
    "todo_list",
}


class WorkerProgress(SessionData):
    event: str = Field(max_length=80)
    started_tick: float = Field(ge=0)
    progress_tick: float = Field(ge=0)
    idle_limit_seconds: float = Field(gt=0)
    hard_limit_seconds: float = Field(gt=0)
    command_active: bool = False


def progress_summary(folder: Path, *, live: bool = False) -> str | None:
    """Read a bounded progress checkpoint. Legacy runs have no progress record."""
    path = folder / PROGRESS_FILE
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
        with os.fdopen(fd, "rb") as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                return None
            raw = stream.read(8193)
        if len(raw) > 8192:
            return None
        progress = WorkerProgress.model_validate_json(raw)
    except (OSError, ValueError):
        return None
    elapsed = max(0, progress.progress_tick - progress.started_tick)
    summary = f"Last progress: {progress.event} at {elapsed:.0f}s after launch"
    if live and (now := time.monotonic()) >= progress.progress_tick:
        silent = now - progress.progress_tick
        remaining = max(
            0,
            min(
                progress.idle_limit_seconds - silent,
                progress.hard_limit_seconds - (now - progress.started_tick),
            ),
        )
        mode = "running command" if progress.command_active else "inactivity"
        summary += f" · silent for {silent:.0f}s · {remaining:.0f}s until {mode}/time limit"
    return summary


def _signal_group(process, sig) -> bool:
    try:
        os.killpg(process.pid, sig)
    except ProcessLookupError:
        pass
    except PermissionError:
        # Some macOS sandboxes refuse a signal to an exited, unreaped leader.
        # That is not proof of exit; the worker checks the group after reaping.
        return False
    return True


def _exited_without_reaping(process) -> bool:
    """Keep the child PID reserved until all signals to its group have been sent."""
    try:
        result = os.waitid(os.P_PID, process.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT)
        return result is not None and result.si_pid == process.pid
    except (AttributeError, OSError):
        return False


def terminate_group(process, grace: float, stdout_closed: threading.Event) -> bool:
    """Stop the group, including children retaining the worker's output pipe."""
    _signal_group(process, signal.SIGTERM)
    deadline = time.monotonic() + grace
    while time.monotonic() < deadline:
        if stdout_closed.is_set() and _exited_without_reaping(process):
            break
        time.sleep(min(0.05, max(0, deadline - time.monotonic())))
    # Even an exited leader may have a child that ignores TERM. The caller has
    # not reaped the leader, so its original session/group ID cannot be reused.
    return _signal_group(process, signal.SIGKILL)


class WorkerWatchdog:
    """One monitor per child. Only the worker thread reaps the process."""

    def __init__(self, process, folder: Path, stop, *, idle, command_idle, hard, grace):
        self.process = process
        self.folder = folder
        self.stop = stop
        self.idle = idle
        self.command_idle = command_idle
        self.hard = hard
        self.grace = grace
        self.started = self.last_progress = time.monotonic()
        self.event = "process started"
        self.reason: StopReason | None = None
        self.expired_idle_limit: float | None = None
        self.signal_denied = False
        self.seen = set()
        self.completed_items = set()
        self.running_commands = set()
        self.guard = threading.Lock()
        self.reaped = threading.Event()
        self.termination_done = threading.Event()
        self.stdout_closed = threading.Event()
        self.thread = threading.Thread(target=self._monitor, daemon=True)
        self._checkpoint()
        self.thread.start()

    @property
    def idle_limit(self) -> float:
        return max(self.idle, self.command_idle) if self.running_commands else self.idle

    def _checkpoint(self) -> None:
        try:
            WorkerProgress(
                event=self.event,
                started_tick=self.started,
                progress_tick=self.last_progress,
                idle_limit_seconds=self.idle_limit,
                hard_limit_seconds=self.hard,
                command_active=bool(self.running_commands),
            ).save(self.folder / PROGRESS_FILE)
        except OSError:
            # A display checkpoint is optional. The in-memory watchdog remains active.
            pass

    def observe(self, event: dict) -> None:
        """Only real lifecycle changes and new structured items reset inactivity."""
        kind = event.get("type")
        if not isinstance(kind, str):
            return
        if kind == "thread.started" and thread_id(event.get("thread_id")):
            identity, label = (kind,), kind
        elif kind in {"turn.started", "turn.completed", "turn.failed"}:
            identity, label = (kind,), kind
        elif kind in {"item.started", "item.updated", "item.completed"}:
            item = event.get("item")
            if not isinstance(item, dict) or not isinstance(item.get("type"), str):
                return
            if item["type"] not in ITEM_TYPES:
                return
            item_id = item.get("id")
            if not isinstance(item_id, str) or not item_id:
                return
            item_identity = (item["type"], item_id)
            label = f"{item['type']} {kind.removeprefix('item.')}"
            identity = (kind, *item_identity)
            if kind == "item.updated":
                identity += (digest(item),)
        else:
            # Reconnect warnings, malformed JSON, and unrecognized notices are
            # diagnostics rather than evidence that a worker is making progress.
            return

        with self.guard:
            if self.reason or self.reaped.is_set() or identity in self.seen:
                return
            if kind.startswith("item."):
                if item_identity in self.completed_items:
                    return
                if kind == "item.completed":
                    self.completed_items.add(item_identity)
                    self.running_commands.discard(item_identity)
                elif item["type"] == "command_execution" and (
                    kind == "item.started" or item.get("status") == "in_progress"
                ):
                    self.running_commands.add(item_identity)
            self.seen.add(identity)
            self.last_progress = time.monotonic()
            self.event = label
        self._checkpoint()

    def _monitor(self) -> None:
        while True:
            with self.guard:
                if self.reaped.is_set():
                    return
                now = time.monotonic()
                hard_remaining = self.started + self.hard - now
                idle_remaining = self.last_progress + self.idle_limit - now
                if self.stop.is_set():
                    self.reason = "user"
                elif hard_remaining <= 0:
                    self.reason = "time_limit"
                elif idle_remaining <= 0:
                    self.reason = "inactivity"
                    self.expired_idle_limit = self.idle_limit
                if self.reason:
                    self.stop.set()
                    break
                delay = min(POLL_SECONDS, hard_remaining, idle_remaining)
            self.stop.wait(delay)

        try:
            self.signal_denied = not terminate_group(self.process, self.grace, self.stdout_closed)
        finally:
            self.termination_done.set()

    def wait(self, *, stdout_closed: bool = True) -> int:
        if self.reaped.is_set():
            return self.process.returncode
        if stdout_closed:
            self.stdout_closed.set()
        while True:
            with self.guard:
                if not self.stop.is_set() and not self.reason:
                    if (code := self.process.poll()) is not None:
                        self.reaped.set()
                        break
                elif self.termination_done.is_set():
                    code = self.process.wait(timeout=max(1, self.grace))
                    self.reaped.set()
                    break
            time.sleep(0.05)
        self.thread.join()
        return code

    def stop_message(self) -> str | None:
        if self.reason == "inactivity":
            return (
                f"Worker stopped after {self.expired_idle_limit:g}s of inactivity "
                f"(last progress: {self.event})."
            )
        if self.reason == "time_limit":
            return "Worker exceeded its execution time limit."
        if self.reason == "user":
            return "Worker stopped by request."
        return None
