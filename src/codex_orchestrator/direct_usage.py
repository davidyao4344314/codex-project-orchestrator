"""Read explicit ordinary-Codex JSONL exports without retaining transcript data."""

import json

from codex_orchestrator.session_manager import TokenUsage, TurnRecord
from codex_orchestrator.usage_report import stats

MAX_LOG_BYTES = 32 * 1024 * 1024


def direct_usage(data: bytes):
    if len(data) > MAX_LOG_BYTES:
        raise ValueError("Choose a single Codex log smaller than 32 MiB.")
    records = []
    cumulative = None
    mode = None
    identity = None
    pending = False

    def select(new_mode):
        nonlocal mode
        if mode and mode != new_mode:
            raise ValueError("Choose one log format at a time.")
        mode = new_mode

    def identify(value):
        nonlocal identity
        if not isinstance(value, str) or not value or (identity and identity != value):
            raise ValueError("Choose a log containing only one Codex session.")
        identity = value

    def record(status, usage=None):
        records.append(
            TurnRecord(
                id=str(len(records)),
                role="direct",
                scope_digest="",
                requested_model=None,
                status=status,
                usage=usage,
            )
        )

    for line in data.splitlines():
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except (ValueError, UnicodeError, RecursionError):
            raise ValueError("The log contains invalid JSONL; select an intact export.") from None
        if not isinstance(event, dict):
            raise ValueError("Invalid Codex event.")
        kind = event.get("type")
        payload = event.get("payload")
        if kind == "thread.started":
            select("cli")
            identify(event.get("thread_id"))
        elif kind == "turn.started":
            select("cli")
            if pending:
                record("started")
            pending = True
        elif kind in ("turn.completed", "turn.failed"):
            select("cli")
            record(
                "completed" if kind == "turn.completed" else "failed",
                TokenUsage.from_event(event.get("usage")),
            )
            pending = False
        elif kind == "session_meta" and isinstance(payload, dict):
            select("rollout")
            identify(payload.get("id"))
        elif (
            kind == "event_msg"
            and isinstance(payload, dict)
            and payload.get("type") == "token_count"
        ):
            select("rollout")
            info = payload.get("info")
            if not isinstance(info, dict):
                continue
            usage = TokenUsage.from_event(info.get("total_token_usage"))
            if usage is None:
                continue
            if cumulative and any(
                getattr(cumulative, name) is not None
                and getattr(usage, name) is not None
                and getattr(usage, name) < getattr(cumulative, name)
                for name in TokenUsage.model_fields
            ):
                raise ValueError("Cumulative usage decreased; choose a single intact session.")
            cumulative = usage

    if mode == "rollout":
        if cumulative is None:
            raise ValueError("No cumulative token usage was found in this log.")
        record("completed", cumulative)
        return {
            "format": "Session cumulative snapshot",
            "coverage_unit": "snapshot",
            **stats(records),
        }
    if pending:
        record("started")
    if not records:
        raise ValueError("No Codex turn usage events were found in this log.")
    return {"format": "CLI turn events", "coverage_unit": "turn", **stats(records)}
