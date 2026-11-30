"""Restricted Docker pytest execution. No fallback to host execution."""

import base64
import binascii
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
MAX_JUNIT_BYTES = 64 * 1024
REPORT_MARKER = "\nTESTBRIDGE_JUNIT_V1:"
IMAGE_ID = re.compile(r"sha256:[0-9a-f]{64}")

# The fixed wrapper runs only inside the restricted container. The report is
# transported over the existing bounded pipe, never through a writable host mount.
PYTEST_WRAPPER = """
import base64, pathlib, subprocess, sys
report = pathlib.Path('/tmp/testbridge-junit.xml')
code = subprocess.call([
    sys.executable, '-m', 'pytest', '-q', '-p', 'no:cacheprovider',
    '--rootdir=/project', '-o', 'junit_family=xunit1',
    '-o', 'xfail_strict=true', '--junitxml=' + str(report), '--', *sys.argv[1:]
])
if report.is_file():
    with report.open('rb') as stream:
        raw = stream.read(65537)
    if len(raw) <= 65536:
        print('\\nTESTBRIDGE_JUNIT_V1:' + base64.b64encode(raw).decode('ascii'), flush=True)
sys.exit(code)
"""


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
    junit_xml: str | None = None
    selectors: list[str] = Field(default_factory=list)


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
        "-c",
        PYTEST_WRAPPER,
        *tests,
    ]


def extract_junit(output: str, truncated: bool) -> tuple[str, str | None]:
    if REPORT_MARKER not in output:
        return output, None
    text, _, payload = output.rpartition(REPORT_MARKER)
    if truncated or not payload.endswith("\n"):
        return text, None
    try:
        raw = base64.b64decode(payload.strip(), validate=True)
        if len(raw) > MAX_JUNIT_BYTES:
            return text, None
        return text, raw.decode("utf-8")
    except (ValueError, UnicodeError, binascii.Error):
        return text, None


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


def validate_execution(image: str, tests: list[str], timeout: int) -> None:
    if not IMAGE_ID.fullmatch(image):
        raise ValueError("Supply a locally approved immutable Docker image ID (sha256:...).")
    validate_selectors(tests)
    if not 1 <= timeout <= 600:
        raise ValueError("Timeout must be between 1 and 600 seconds.")


def execute_snapshot(
    snapshot: Path,
    digest: str,
    image: str,
    tests: list[str],
    timeout: int = 60,
    *,
    run_id: str | None = None,
) -> ExecutionResult:
    validate_execution(image, tests, timeout)
    name = run_id or "testbridge-" + uuid4().hex
    if not re.fullmatch(r"testbridge-[0-9a-f]{32}", name):
        raise ValueError("Invalid internal run identity.")
    start = time.monotonic()
    try:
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
        output, junit_xml = extract_junit(raw.decode("utf-8", errors="replace"), truncated)
        return ExecutionResult(
            run_id=name,
            snapshot_digest=digest,
            image_id=image,
            status="timed_out"
            if timed_out
            else ("infrastructure_error" if code in {125, 126, 127} else "exited"),
            exit_code=code,
            duration_ms=int((time.monotonic() - start) * 1000),
            output=output,
            output_truncated=truncated,
            junit_xml=junit_xml,
            selectors=tests,
        )
    except (OSError, subprocess.SubprocessError, ValueError, RuntimeError) as exc:
        return ExecutionResult(
            run_id=name,
            snapshot_digest=digest,
            image_id=image,
            status="infrastructure_error",
            duration_ms=int((time.monotonic() - start) * 1000),
            error=str(exc),
            selectors=tests,
        )


def execute(project: Path, image: str, tests: list[str], timeout: int = 60) -> ExecutionResult:
    validate_execution(image, tests, timeout)
    start = time.monotonic()
    try:
        with TemporaryDirectory(prefix="testbridge-") as temporary:
            snapshot = Path(temporary) / "snapshot"
            digest = export_snapshot(project, snapshot)
            return execute_snapshot(snapshot, digest, image, tests, timeout)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        return ExecutionResult(
            run_id="testbridge-" + uuid4().hex,
            image_id=image,
            status="infrastructure_error",
            duration_ms=int((time.monotonic() - start) * 1000),
            error=str(exc),
            selectors=tests,
        )
