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

## Milestone 3: structured results and diagnosis

The runner transports bounded JUnit XML from inside the container. Python
normalizes each testcase, including errors, skips, durations and tracebacks.
Repeated records for the same test (for example a failed assertion and teardown
error) retain their phases and count once using the most severe outcome.
Expected failures count as skipped. Unexpected passes use pytest's strict xfail
default, subject to explicit project-level overrides.

The outer report contains a normalized status, counts, test records, diagnostics
and the original execution evidence. The command returns 0 for a passing report,
1 for failed tests or test errors, and 2 for incomplete results, timeout,
infrastructure failure or invalid input. A zero process exit alone is insufficient.

Try the deliberate notes reload defect with explicit acceptance-check mappings:

```sh
python -m testbridge run examples/testbridge/runner-fixture --image "$IMAGE" \
  --test test_notes.py::test_save_creates_file \
  --test test_notes.py::test_file_contains_note \
  --test test_notes.py::test_reload_returns_note \
  --check save_creates_file=test_notes.py::test_save_creates_file \
  --check file_contains_note=test_notes.py::test_file_contains_note \
  --check reload_returns_note=test_notes.py::test_reload_returns_note
```

Expect two passed checks, one failed check and a finding that recommends
investigating `NotesStore.load`. The diagnosis uses the actual run rather than
the recorded example fixture. The hypothesis and recommended next check remain
separate from observed evidence. Project-controlled tests can influence their own
JUnit report, so independent acceptance suites are still required for strong
delivery verification.

## Milestone 4: persistent history and regression comparisons

Every valid `run` request now stores a local SQLite receipt and report in
`.testbridge/history.sqlite3`. Use `--db PATH` to choose another database, preferably
outside the tested tree. The default directory is ignored by Git.

```sh
python -m testbridge history
python -m testbridge history --project examples/testbridge/runner-fixture
python -m testbridge report RUN_ID
python -m testbridge compare BASELINE_RUN_ID CURRENT_RUN_ID
```

Use the IDs printed by `history` in place of the examples. A run can also take
`--request-id my-attempt` and `--previous-run RUN_ID`. Repeating the same request
ID with identical code snapshot, image, selectors, mapping, timeout and previous
run returns the saved report. Changed inputs require a new request ID. Without a
request ID, each invocation creates a new run. Receipts reserved before execution
prevent simultaneous duplicate dispatch. An interrupted invocation is recorded;
an abrupt process termination may leave an unfinished `running` receipt, which
cannot be replayed. Use a new request ID after reviewing that receipt.

Comparisons report new failures, fixed tests, missing observations, changed test
selection, runner differences and duration changes. Only observed common tests
can be classified as fixed or regressed. Changes in runner image or incomplete
reports prevent a comparable classification. TestBridge cannot establish whether
test assertions themselves were weakened between runs.

The SQLite history contains diagnostic logs and is intended for local use.
## Milestone 5: orchestrator integration

The orchestrator can opt in to TestBridge for an approved stage. List the
stage's gate IDs with `orchestrator cycle testbridge "$SESSION" --stage core`.
Configure an existing gate such as G1 with a real pytest node ID:

```sh
orchestrator cycle testbridge "$SESSION" --stage core --image "$IMAGE" \
  --check G1=tests/test_notes.py::test_reload --required
```

Choose a stage and test selector from your actual approved design. Use
`--run` after worker verification to test manually, or continue normal
feature delivery or chat. Repeat `--check` to map additional stage gates.
Omit `--required` for informational mode. The gate adds independent evidence
to existing worker and human checks. It does not replace them.

Required checks must pass before acceptance and publication, and the saved
report must match the current candidate bytes. A change to the plan requires
reconfiguration. Successful publication freezes its report and settings.
The complete tested candidate must be included in the commit. New approved
stage-owned files are included even before committing them.
Deleted tracked files are not supported by the current snapshot exporter.

Stage-specific receipts and history are stored next to the planning checkpoint.
The standalone CLI and its default SQLite database remain independently usable.

Run the optional container-backed integration acceptance test using the approved
image from above:

```sh
TESTBRIDGE_LIVE_IMAGE="$IMAGE" python -m pytest -q \
  tests/test_testbridge_integration.py::test_live_independent_stage_report
```
