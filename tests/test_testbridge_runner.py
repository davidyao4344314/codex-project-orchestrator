import subprocess

import pytest

from testbridge import runner
from testbridge.workspace import export_snapshot

IMAGE = "sha256:" + "a" * 64


@pytest.fixture
def tracked_project(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    subprocess.run(["git", "init", str(project)], check=True, capture_output=True)
    (project / "test_sample.py").write_text("def test_ok():\n    assert True\n")
    (project / ".env").write_text("private")
    (project / "untracked.txt").write_text("exclude")
    subprocess.run(
        ["git", "-C", str(project), "add", "test_sample.py", ".env"],
        check=True,
        capture_output=True,
    )
    return project


def test_snapshot_uses_current_tracked_content(tracked_project, tmp_path):
    first = tmp_path / "first"
    digest = export_snapshot(tracked_project, first)
    assert (first / "test_sample.py").exists()
    assert not (first / ".env").exists()
    assert not (first / "untracked.txt").exists()
    assert not (first / ".git").exists()
    (tracked_project / "test_sample.py").write_text("def test_ok():\n    assert False\n")
    assert export_snapshot(tracked_project, tmp_path / "second") != digest


@pytest.mark.parametrize("selector", ["../test.py", "/test.py", "-p", "test.py\n--help"])
def test_rejects_unsafe_selectors(selector):
    with pytest.raises(ValueError):
        runner.validate_selectors([selector])


@pytest.mark.parametrize(
    ("code", "timed_out", "status"),
    [
        (0, False, "exited"),
        (1, False, "exited"),
        (None, True, "timed_out"),
        (125, False, "infrastructure_error"),
    ],
)
def test_isolated_command_and_cleanup(monkeypatch, tracked_project, code, timed_out, status):
    calls = []
    monkeypatch.setattr(
        runner,
        "run_bounded",
        lambda command, timeout: (
            calls.append(command) or code,
            b"pytest evidence",
            False,
            timed_out,
        ),
    )
    original = subprocess.run

    def run(command, **kwargs):
        if command[:2] == ["docker", "rm"]:
            calls.append(command)
            return subprocess.CompletedProcess(command, 0, b"", b"")
        return original(command, **kwargs)

    monkeypatch.setattr(subprocess, "run", run)
    result = runner.execute(tracked_project, IMAGE, ["test_sample.py"], 1)
    assert result.status == status
    assert result.exit_code == code
    assert result.snapshot_digest.startswith("sha256:")
    command, cleanup = calls
    assert command[:2] == ["docker", "run"]
    assert ["--network", "none"] == command[
        command.index("--network") : command.index("--network") + 2
    ]
    assert "--read-only" in command
    assert command[command.index("--mount") + 1].endswith("target=/project,readonly")
    assert "--pull" in command and "never" in command
    assert cleanup[-1] == command[command.index("--name") + 1]


def test_no_host_fallback_when_docker_unavailable(tracked_project, monkeypatch):
    def missing(*_args):
        raise FileNotFoundError("docker")

    monkeypatch.setattr(runner, "run_bounded", missing)
    result = runner.execute(tracked_project, IMAGE, ["test_sample.py"])
    assert result.status == "infrastructure_error"
    assert result.exit_code is None


def test_bounded_output_and_timeout():
    import sys

    code, output, truncated, timeout = runner.run_bounded(
        [sys.executable, "-c", "print('x' * 200000)"], 5
    )
    assert code == 0 and truncated and not timeout
    assert len(output) == runner.MAX_OUTPUT
    code, _, _, timeout = runner.run_bounded(
        [sys.executable, "-c", "import time; time.sleep(10)"], 1
    )
    assert code is None and timeout
