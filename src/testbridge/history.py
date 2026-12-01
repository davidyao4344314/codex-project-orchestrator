"""Local SQLite run receipts, immutable reports, and replay protection."""

import hashlib
import json
import os
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from testbridge.parser import ExecutionReport, normalize, validate_mapping
from testbridge.runner import execute_snapshot, validate_execution
from testbridge.workspace import export_snapshot

DEFAULT_DB = Path(".testbridge/history.sqlite3")


def timestamp():
    return datetime.now(UTC).isoformat()


def connect(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        pass
    else:
        os.close(fd)
    connection = sqlite3.connect(path, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("""
        CREATE TABLE IF NOT EXISTS runs (
            run_id TEXT PRIMARY KEY,
            project TEXT NOT NULL,
            request_id TEXT NOT NULL,
            fingerprint TEXT NOT NULL,
            request_json TEXT NOT NULL,
            snapshot_digest TEXT NOT NULL,
            previous_run_id TEXT,
            started_at TEXT NOT NULL,
            finished_at TEXT,
            status TEXT NOT NULL,
            report TEXT,
            UNIQUE(project, request_id)
        )
    """)
    return connection


def run(
    db: Path,
    project: Path,
    image: str,
    selectors: list[str],
    timeout: int,
    mapping: dict[str, str],
    *,
    request_id: str | None = None,
    previous_run_id: str | None = None,
    include_paths: list[str] | None = None,
    expected_digest: str | None = None,
) -> ExecutionReport:
    validate_execution(image, selectors, timeout)
    validate_mapping(mapping)
    project = project.resolve(strict=True)
    request_id = uuid4().hex if request_id is None else request_id
    if len(request_id) > 200 or not request_id.strip():
        raise ValueError("Request ID must contain 1–200 characters.")
    with TemporaryDirectory(prefix="testbridge-") as temporary:
        snapshot = Path(temporary) / "snapshot"
        digest = export_snapshot(project, snapshot, include_paths=include_paths)
        if expected_digest is not None and digest != expected_digest:
            raise ValueError("Candidate snapshot changed before independent execution.")
        payload = {
            "snapshot": digest,
            "image": image,
            "selectors": selectors,
            "timeout": timeout,
            "mapping": mapping,
            "previous_run_id": previous_run_id,
        }
        if include_paths:
            payload["include_paths"] = sorted(set(include_paths))
        fingerprint = hashlib.sha256(
            json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        with closing(connect(db)) as connection:
            with connection:
                connection.execute("BEGIN IMMEDIATE")
                existing = connection.execute(
                    "SELECT * FROM runs WHERE project = ? AND request_id = ?",
                    (str(project), request_id),
                ).fetchone()
                if existing:
                    if existing["fingerprint"] != fingerprint:
                        raise ValueError("Request ID already refers to different execution inputs.")
                    if existing["report"] is None:
                        raise ValueError(
                            "Request has no completed report; "
                            "inspect history and use a new request ID."
                        )
                    return ExecutionReport.model_validate_json(existing["report"])
                if previous_run_id:
                    parent = connection.execute(
                        "SELECT project, report FROM runs WHERE run_id = ?", (previous_run_id,)
                    ).fetchone()
                    if not parent or parent["project"] != str(project) or parent["report"] is None:
                        raise ValueError("Previous run must have a saved report for this project.")
                run_id = "testbridge-" + uuid4().hex
                connection.execute(
                    """INSERT INTO runs
                    (run_id, project, request_id, fingerprint, request_json, snapshot_digest,
                     previous_run_id, started_at, status)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'running')""",
                    (
                        run_id,
                        str(project),
                        request_id,
                        fingerprint,
                        json.dumps(payload, sort_keys=True),
                        digest,
                        previous_run_id,
                        timestamp(),
                    ),
                )
            try:
                result = normalize(
                    execute_snapshot(snapshot, digest, image, selectors, timeout, run_id=run_id),
                    mapping,
                )
                if result.execution.run_id != run_id or result.execution.snapshot_digest != digest:
                    raise ValueError("Execution report does not match its reserved run.")
                with connection:
                    connection.execute(
                        "UPDATE runs SET report = ?, status = ?, finished_at = ? WHERE run_id = ?",
                        (result.model_dump_json(), result.status, timestamp(), run_id),
                    )
            except BaseException:
                with connection:
                    connection.execute(
                        "UPDATE runs SET status = 'interrupted', finished_at = ? WHERE run_id = ?",
                        (timestamp(), run_id),
                    )
                raise
            return result


def report(db: Path, run_id: str):
    with closing(connect(db)) as connection:
        row = connection.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()
    if not row:
        raise ValueError("Unknown TestBridge run ID.")
    return dict(row)


def list_runs(db: Path, project: Path | None = None, limit: int = 50):
    if not 1 <= limit <= 500:
        raise ValueError("History limit must be between 1 and 500.")
    fields = (
        "run_id, request_id, project, snapshot_digest, previous_run_id, "
        "started_at, finished_at, status"
    )
    with closing(connect(db)) as connection:
        if project is None:
            rows = connection.execute(
                f"SELECT {fields} FROM runs ORDER BY started_at DESC LIMIT ?", (limit,)
            ).fetchall()
        else:
            rows = connection.execute(
                f"SELECT {fields} FROM runs WHERE project = ? ORDER BY started_at DESC LIMIT ?",
                (str(project.resolve()), limit),
            ).fetchall()
    return [dict(row) for row in rows]
