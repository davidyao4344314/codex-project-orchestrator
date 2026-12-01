# TestBridge integration proposal

Status: proposed for architecture review. First release: local Python CLI, isolated pytest execution and SQLite history.

Milestone 1 is implemented as the standalone `testbridge diagnose` command.
It accepts labeled, recorded observations and generates a deterministic JSON
report using predefined rules. See [the runnable examples](../examples/testbridge/README.md).
Milestones 2 and 3 add `testbridge run` with a tracked-file snapshot, restricted
Docker pytest runner, bounded JUnit transport, normalized test cases and
explicit acceptance-check mappings for deterministic diagnosis. Milestone 4 adds
SQLite run receipts, report retrieval, request replay protection and regression
comparison. Milestone 5 adds the opt-in orchestrator adapter with stage gate
mappings, snapshot-bound evidence, reviewer summaries and publication checks.
See the runnable examples for configuration and usage.

## 1. Where verification happens today

| Workflow step | Existing owner | Evidence available |
| --- | --- | --- |
| Intake and approval | `chat.py`, `interactive.py`, `design.py`, `design_models.py` | Approved design revision, stage acceptance criteria, assignment ownership, automated and human checks. |
| Dispatch | `coordinator.run_next`, `execution.start_run`, `worker_runtime.prepare_worker` | Task dependencies, scoped context, worker specification, required check IDs, workspace and run identity. |
| Worker execution | `execution._worker`, `worker_runtime.finalize_worker` | CLI events, command exit codes, workspace changes, structured worker report and saved evidence. |
| Check reconciliation | `worker_results.reconcile_result` | Matches reported commands and exit codes, checks ownership and required check IDs, retains human checks. |
| Acceptance and delivery | `execution.verify_run`, `stage_verification.check_stage_verification`, `feature_delivery.py` | Artifact and workspace checks, stage evidence, manual testing instructions, independent review and explicit publication approval. |

The current verifier already catches a worker claiming a pass without matching command evidence. Its evidence comes from the worker's own run. One successful pytest command can cover several check IDs without identifying which test exercised each criterion. TestBridge adds a separately launched run on a specific source snapshot and exposes individual test outcomes to any agent.

## 2. Proposed boundary and interfaces

Keep the first version in a separate Python package in this repository, with no imports from the orchestrator. A small orchestrator adapter imports the public contract or invokes the CLI. Other agents can call the same CLI. REST and MCP can wrap that contract once it stabilizes.

| Proposed module | Owns |
| --- | --- |
| contracts | Versioned request, report, outcome enums and validation rules. |
| workspace | Resolve a locally registered project, export the exact candidate tree and compute its digest, including approved uncommitted changes. Reject paths that escape the project. |
| runner | Launch a pinned pytest image using a fixed argument vector. Enforce timeout and resource limits, capture bounded output and tear down the entire execution environment. |
| parser | Normalize per-test records and collection, setup, call and teardown errors. Keep exit status and parse diagnostics alongside test outcomes. |
| store | SQLite run metadata, immutable reports, idempotency keys, previous-run references and bounded diagnostic artifacts outside the project tree. |
| cli | Submit a request, retrieve a report and list history. Emit machine-readable JSON on stdout and operational messages on stderr. |
| orchestrator adapter | Translate approved checks into requests and attach returned report IDs to the existing run and stage. The existing workflow owns approval, retries and Git. |

Proposed commands: `testbridge run --request request.json`, `testbridge report RUN_ID`, `testbridge history --project notes`. MVP submission is synchronous. Persist a run ID before dispatch. Repeating the same request ID and payload returns its existing run; a changed payload under the same ID is a conflict. Interrupted runs remain visible as interrupted.

## 3. Example v1 contracts

An operator registers the project root and runner profile locally. A request supplies identities and approved relative pytest selectors. It cannot choose a host path, image, shell command or mount.

```json
{
  "schema_version": 1,
  "request_id": "notes-stage1-attempt2",
  "project_id": "notes",
  "snapshot_digest": "sha256:<candidate-tree>",
  "profile": "python-pytest",
  "checks": [
    {"id": "persist", "criterion_id": "AC-1", "selectors": ["tests/test_notes.py::test_reload"]}
  ],
  "timeout_seconds": 60,
  "previous_run_id": null
}
```

```json
{
  "schema_version": 1,
  "run_id": "run-42",
  "request_id": "notes-stage1-attempt2",
  "project_id": "notes",
  "snapshot_digest": "sha256:<candidate-tree>",
  "runner_image_digest": "sha256:<pinned-image>",
  "status": "failed",
  "started_at": "2026-11-30T01:00:00Z",
  "duration_ms": 620,
  "exit_code": 1,
  "counts": {"passed": 0, "failed": 1, "errored": 0, "skipped": 0},
  "tests": [{"id": "tests/test_notes.py::test_reload", "phase": "call", "outcome": "failed",
             "duration_ms": 12, "message": "Expected one saved note", "traceback": "…"}],
  "checks": [{"id": "persist", "criterion_id": "AC-1", "status": "failed"}],
  "diagnostics": [],
  "log_ref": "run-42/output"
}
```

Run status distinguishes passed, failed, timed_out, interrupted and infrastructure_error. A timeout can include partial results. Missing or malformed results, unavailable isolation, and an empty selection cannot produce a passing report. Define pytest skip, expected failure and unexpected pass explicitly in the parser contract. A required check passes only when its mapped tests ran and satisfied the approved policy. Unmapped criteria and human observations stay pending. A rerun creates a new report linked to the prior one.

## 4. Integration and trust

1. At design approval, record a mapping from each automatable criterion to check IDs and selectors. For example, “notes survive restart” maps to a test that saves, reopens and reads a note. A visual usability criterion remains a human check.
2. After the worker finishes, freeze the candidate and run the approved verification profile. For stage acceptance, test the integrated stage tree, which may differ from an individual worker tree.
3. The adapter reads the report from TestBridge storage, verifies the request, snapshot, profile and approved mapping, then displays failed test IDs, messages and bounded tracebacks through the existing terminal. A new candidate or changed check mapping invalidates prior evidence.
4. Start with opt-in informational reports. Once parity tests pass, let selected TestBridge checks satisfy their matching automated gate. Continue enforcing existing ownership, human checks and review requirements. Schedule a single verification run per unchanged request to avoid duplicate test execution.

Treat imports, conftest, plugins and test code as executable untrusted input. Use disposable, nonprivileged containers with networking disabled, a read-only source snapshot, writable bounded scratch space, dropped capabilities, and CPU, memory, PID and wall-time limits. Exclude secrets, Git metadata and host sockets. Prebuild dependencies into operator-approved images. Fail closed if the isolation profile is unavailable. Bound and redact logs, tracebacks and report input before parsing or presenting them to agents.

Isolation protects the host. A project that controls its tests or pytest hooks can still weaken assertions or fabricate in-container output. Record the test-suite digest and distinguish project-owned tests from operator-owned acceptance tests. Independently maintained acceptance tests and runner-owned exit evidence provide a stronger release gate.

## 5. Implementation milestones for Sol

| Commit | Scope | Gate before moving on |
| --- | --- | --- |
| 1 | Standalone request/report schemas, examples and CLI validation | A caller with no Codex installation validates the example. Reject traversal, option-like selectors, unknown profiles and duplicate check IDs. |
| 2 | Snapshot exporter and isolated pytest runner | Run a known fixture in the pinned image. Verify read-only source, network restriction, timeout cleanup and fail-closed behavior without Docker. |
| 3 | Parser and report builder | Golden fixtures cover pass, assertion failure, collection/setup/teardown error, skipped, empty suite, malformed output and timeout. Check counts, tracebacks and durations. |
| 4 | SQLite history and regression comparison | Retrieve a run after process restart. Replay an identical request without re-execution. Show new failures, fixed tests and changed selection separately. |
| 5 | Opt-in orchestrator adapter and terminal output | Deliver a disposable feature through the normal chat path. A failing acceptance test blocks its enabled gate; a fix on a new snapshot produces a new passing report. Stale or incomplete evidence cannot approve delivery. |

**Assumptions for review:** one local operator, Docker available for execution, pytest only, operator-managed runner images. **Decisions before implementation:** supported Python/dependency profiles, snapshot inclusion policy for untracked files, retention and redaction limits, and which checks require an operator-owned suite. MCP, HTTP, PostgreSQL, autonomous repairs and distributed workers are outside the MVP.
