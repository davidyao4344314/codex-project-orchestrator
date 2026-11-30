"""Restricted Docker pytest execution. No fallback to host execution."""

import re
import selectors
import subprocess
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal
from uuid import uuid4

from pydantic import Field

from testbridge.contracts import Contract
from testbridge.workspace import export_snapshot

MAX_OUTPUT = 128 * 1024
IMAGE_ID = re.compile(r"sha256:[0-9a-f]{64}")


class ExecutionResult(Contract):
    schema_version: Literal[1] = 1
    run_id: str
    snapshot_digest: str | None = None
    image_id: str
    status: Literal["exited", "timed_out", "infrastructure_error"]
    exit_code: int | None = None
    duration_ms: int = Field(ge=0)
    output: str = ""
    output_truncated: bool = False
    error: str = ""


def validate_selectors(values: list[str]) -> None:
    if not values or len(values) > 50:
        raise ValueError("Supply between 1 and 50 pytest selectors.")
    for value in values:
        file = value.split("::", 1)[0]
        path = Path(file)
        if (
            not file
            or value.startswith("-")
            or path.is_absolute()
            or ".." in path.parts
            or any(ord(c) < 32 for c in value)
            or "\\" in value
        ):
            raise ValueError(f"Invalid pytest selector: {value!r}")


def docker_command(image: str, name: str, snapshot: Path, tests: list[str]) -> list[str]:
    return [
        "docker",
        "run",
        "--rm",
        "--name",
        name,
        "--pull",
        "never",
        "--log-driver",
        "none",
        "--network",
        "none",
        "--read-only",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        "--user",
        "65534:65534",
        "--memory",
        "512m",
        "--cpus",
        "1",
        "--pids-limit",
        "128",
        "--tmpfs",
        "/tmp:rw,nosuid,nodev,noexec,size=64m",
        "--mount",
        f"type=bind,source={snapshot},target=/project,readonly",
        "--workdir",
        "/project",
        "--env",
        "HOME=/tmp",
        "--env",
        "PYTHONDONTWRITEBYTECODE=1",
        "--env",
        "PYTEST_DISABLE_PLUGIN_AUTOLOAD=1",
        "--entrypoint",
        "python",
        image,
        "-m",
        "pytest",
        "-q",
        "-p",
        "no:cacheprovider",
        "--rootdir=/project",
        "--",
        *tests,
    ]


def run_bounded(command: list[str], timeout: int):
    deadline = time.monotonic() + timeout
    output = bytearray()
    truncated = False
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as process:
        try:
            with selectors.DefaultSelector() as monitor:
                monitor.register(process.stdout, selectors.EVENT_READ)
                while True:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0 or not monitor.select(remaining):
                        raise subprocess.TimeoutExpired(command, timeout)
                    chunk = process.stdout.read1(8192)
                    if not chunk:
                        break
                    available = MAX_OUTPUT - len(output)
                    output.extend(chunk[:available])
                    truncated |= len(chunk) > available
            code = process.wait(timeout=max(0, deadline - time.monotonic()))
            return code, bytes(output), truncated, False
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
            return None, bytes(output), truncated, True
        except BaseException:
            process.kill()
            process.wait()
            raise


def execute(project: Path, image: str, tests: list[str], timeout: int = 60) -> ExecutionResult:
    if not IMAGE_ID.fullmatch(image):
        raise ValueError("Supply a locally approved immutable Docker image ID (sha256:...).")
    validate_selectors(tests)
    if not 1 <= timeout <= 600:
        raise ValueError("Timeout must be between 1 and 600 seconds.")
    name = "testbridge-" + uuid4().hex
    start = time.monotonic()
    digest = None
    try:
        with TemporaryDirectory(prefix="testbridge-") as temporary:
            snapshot = Path(temporary) / "snapshot"
            digest = export_snapshot(project, snapshot)
            for test in tests:
                if not (snapshot / test.split("::", 1)[0]).exists():
                    raise ValueError(f"Test selector is missing from the tracked snapshot: {test}")
            command = docker_command(image, name, snapshot, tests)
            try:
                code, raw, truncated, timed_out = run_bounded(command, timeout)
            finally:
                # Only the uniquely named, locally created container is targeted.
                cleanup = subprocess.run(
                    ["docker", "rm", "-f", name],
                    capture_output=True,
                    timeout=10,
                )
                if cleanup.returncode and b"No such container" not in cleanup.stderr:
                    raise RuntimeError("Container cleanup could not be confirmed.")
            return ExecutionResult(
                run_id=name,
                snapshot_digest=digest,
                image_id=image,
                status="timed_out"
                if timed_out
                else ("infrastructure_error" if code in {125, 126, 127} else "exited"),
                exit_code=code,
                duration_ms=int((time.monotonic() - start) * 1000),
                output=raw.decode("utf-8", errors="replace"),
                output_truncated=truncated,
            )
    except (OSError, subprocess.SubprocessError, ValueError, RuntimeError) as exc:
        return ExecutionResult(
            run_id=name,
            snapshot_digest=digest,
            image_id=image,
            status="infrastructure_error",
            duration_ms=int((time.monotonic() - start) * 1000),
            error=str(exc),
        )
