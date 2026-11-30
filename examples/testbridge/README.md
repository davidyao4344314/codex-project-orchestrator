# TestBridge milestone 1

Run these commands from the repository root with the Python environment activated.

```sh
python -m testbridge diagnose examples/testbridge/passing.json
python -m testbridge diagnose examples/testbridge/broken_reload.json
python -m testbridge diagnose examples/testbridge/incomplete.json
python -m pytest tests/test_testbridge.py -q
```

After installing the updated project, `testbridge diagnose` is also available
as a console command. No AI account, Codex process, or network connection is
needed. TestBridge depends on Python and Pydantic only.

These JSON fixtures represent recorded example outcomes, not live pytest runs.
The report preserves the supplied observations and labels diagnostic suggestions
with their rule, supporting check IDs, suspected causes, and recommended next
check. The command exits successfully when it generates a report, even when the report
contains failed checks. Invalid input exits with status 2.

For the broken reload case, both write checks passed and the reload check failed.
The diagnostic points to the example loader and recommends comparing paths.
The incomplete fixture lacks a passing prerequisite, so the same rule cannot
identify the reload path. Empty observations are always incomplete.

## Milestone 2: isolated execution

Build the operator-approved image once. The runner accepts its immutable image ID
and never pulls images automatically.

```sh
docker build -t testbridge-pytest:local -f examples/testbridge/Dockerfile examples/testbridge
IMAGE="$(docker image inspect testbridge-pytest:local --format '{{.Id}}')"
python -m testbridge run examples/testbridge/runner-fixture --image "$IMAGE" --test test_sample.py::test_pass
python -m testbridge run examples/testbridge/runner-fixture --image "$IMAGE" --test test_sample.py::test_fail
python -m testbridge run examples/testbridge/runner-fixture --image "$IMAGE" --test test_sample.py::test_timeout --timeout 2
python -m testbridge run examples/testbridge/runner-fixture --image "$IMAGE" --test test_sample.py::test_isolation
```

Run the examples in a Git checkout. Snapshot export uses current tracked files
(including edits), excludes untracked files, common credential paths and Git
metadata, and rejects missing tracked files or symlinks. Select an operator-approved
project and image. The container runs with a read-only snapshot, disabled network,
resource limits and a bounded scratch directory. Docker access is required and
there is no host execution fallback.

The execution report contains the snapshot and image IDs, duration, raw exit
code, bounded combined output and timeout/infrastructure status. For this
milestone `exited` means the process returned, with its actual exit code recorded.
The command returns 0 for an exited test process and 2 for timeout, infrastructure
failure or invalid input. Per-test normalization, diagnostic integration and
storage are subsequent milestones.
