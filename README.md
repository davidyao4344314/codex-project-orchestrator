# Codex Project Orchestrator

A Python project planner and local execution coordinator. The current development-cycle
prototype is terminal-based; the existing Streamlit dashboard remains available separately.

## Adaptive V2 preview (`develop-v2`)

V2 is an opt-in development branch; the existing V1 commands and sessions remain
available. Supply the agreed goal directly from the Codex conversation rather than
asking another model to collect the same requirements. The deterministic router uses
explicit boundaries, integration/risk signals and the number of requirements to choose
a workflow. It is a conservative heuristic, not a correctness guarantee.

| Route | Planning | Delivery |
| --- | --- | --- |
| Simple | Local exact assignment, zero planning model calls | One builder, tests, final review and explicit Git approval |
| Medium | One compact Sol planning call when sufficient | One bounded stage; may explicitly escalate to complex |
| Complex | Astra architecture and staged decomposition | Dependency-aware assignments, scoped handoffs and stage checks |

Simple routing requires explicit exact owned files and acceptance checks. Unknown scope
is routed to planning; a requested complexity can raise but cannot lower the estimated
risk. V2 does not silently waive a failed check. A standalone final reviewer is retained
for publication on all routes; there is no additional AI verification assignment for
bounded projects. The same accepted review is reused for an unchanged audited candidate.

From the repository's activated development environment, initialize an empty or existing
local Git project. Use the session path printed by `v2 new` for subsequent commands:

```bash
orchestrator v2 new /absolute/path/to/project \
  --goal 'Implement a counter with an increment function' \
  --file counter.py --file tests/test_counter.py \
  --check 'Run the counter acceptance test' \
  --directory plans
orchestrator v2 plan "$SESSION"
orchestrator v2 status "$SESSION"
```

By default V2 requires an independently configured TestBridge stage gate. Use an
approved local immutable pytest image ID and exact test node IDs; no image is pulled
automatically. Configure each required stage after approving the design:

```bash
orchestrator cycle testbridge "$SESSION" --stage S1 \
  --image "$IMAGE" --check G1=tests/test_counter.py::test_increment --required
orchestrator v2 deliver "$SESSION"
orchestrator cycle testbridge "$SESSION" --stage S1 --run
orchestrator v2 deliver "$SESSION"
```

The supplied test selector and image above are examples, not tests already run. Use
`--testing worker-evidence` at `v2 new` (or `v2 next`) if independent Docker testing is
not feasible for this workload. This is an explicit weaker testing policy; the worker's
recorded required checks, file audit, final review and user publication approval still
apply. V2 will not advertise independent TestBridge coverage in that mode unless an
actual TestBridge policy and report exist. TestBridge records are reused only for a
matching candidate. A failed required test blocks delivery.
The chosen testing policy is part of the approved brief; a missing or conflicting
local policy checkpoint blocks V2 delivery rather than silently reverting to V1.

`v2 deliver` resumes the next approved stage and asks for actual human test observations
and publication approval. Repeat it to merge or finish the cycle. Use `--retry` for a
blocked assignment and `--retry-review` for an explicit review retry. A new goal after
completion uses `v2 next "$SESSION" --goal '...'` and obtains a fresh route; pass exact
file/check boundaries again for a direct change. The existing `orchestrator chat` and
`cycle plan` recognize explicitly initialized V2 sessions. Public source approval and
preflight remain separate safety checks; verified producer observations can be handed
to dependent agents without granting additional network access. No agent is launched
just by inspecting the status panel or saved metrics.

### V2 benchmark protocol

Create separate clean worktrees or repositories for V1, V2 and direct Codex. Record the
initial Git tree, same goal, actual model/effort settings, independent acceptance suite
hash, test outcomes and wall-clock time; keep human intervention counts separately.
Do not treat a blocked run as completed or missing usage as zero. Do not judge quality
from model-generated checks alone. The local comparison command consumes zero AI tokens:

```bash
orchestrator v2 benchmark "$V2_SESSION" --v1-source "$V1_SESSION" \
  --direct-log /absolute/path/to/direct-codex.jsonl
```

When only a manually recorded token summary is available, use `--direct-summary`
instead of `--direct-log`. The local JSON document contains `build_and_test` and
optionally `packaging`, each with integer `cached_input`, `uncached_input`, `output`,
and `total` counters. Totals must reconcile. The report labels these as user-reported
and separates packaging from building; neither counter difference certifies quality.

Optional `--acceptance-file` imports a small JSON document with `v2`, and optionally
`v1` and `direct` objects. Each contains `starting_tree`, `suite_sha256`, `passed`,
`failed`, `skipped`, `wall_seconds`, and `interventions`. Record actual independent
acceptance results, not examples. Add `--same-workload` only when the same input,
starting tree, model settings and suite were used. The report separates observed
model time, elapsed cycle time, feedback rounds, token coverage and user-supplied
acceptance observations. Direct desktop cumulative logs do not prove complete turn
coverage. No winner is inferred; the real-account internship comparison remains to
be performed with the same acceptance suite and collected baseline.

For the two existing internship-finder candidates, an independent offline suite now
exercises the same synthetic Greenhouse records and WSGI requests via small adapters:

```bash
python examples/internship_acceptance.py /path/to/regular-candidate --adapter direct --json
python examples/internship_acceptance.py /path/to/v2-candidate --adapter v2 --json
```

Run only trusted local candidate code. The suite stubs source retrieval and rejects
accidental socket connections (this is not a security sandbox). It checks seven
shared acceptance criteria, including filtering, explicit missing fields, description
requirements and source outages. It reports the test-file hash and observed counts;
it does not certify live availability, deployment, or overall maintainability.
Add `--diagnose` to include a standalone TestBridge report of those observations;
no worker or AI account is needed. This is a fixture-based comparison, not the
required delivery gate or a full repository snapshot receipt.

## What the orchestrator can do today

The orchestrator turns a software development goal into an approved plan, implements
it in stages, and guides you through testing, review, Git delivery and the next
development cycle. It uses the Codex CLI for model operations and Python for local
workflow state, scheduling, validation and Git operations.

| Capability | Current behavior |
| --- | --- |
| Conversational terminal | Ask for a goal, resume an existing cycle, inspect the agent board and saved attempts, and display progress or usage during worker execution. |
| Requirements and architecture | Collect requirements, generate a technical design, define task ownership, dependencies, context, acceptance criteria and stage boundaries. |
| Agent and model allocation | Assign workstreams and models using an approved model palette and task difficulty. Support explicit model choices. |
| Context management | Supply bounded repository context, reuse eligible Codex sessions and compact repeated inputs. Stop stalled architect clarifications and limit drafting attempts. |
| Execution | Dispatch approved tasks through the coordinator, isolate eligible agent changes, collect worker results and verify planned checks. |
| Feedback and clarification | Save blocked-worker questions and scoped user feedback, then retry the affected assignment. |
| Verification and review | Present automated evidence and user testing instructions, perform an independent AI review and require explicit Git publication approval. |
| Git and GitHub | Create stage branches, manage eligible agent worktrees, commit reviewed changes, push approved commits, and guide pull request creation and merging. |
| Cycle history and recovery | Preserve timestamped goals, feedback, commits, session IDs and evidence. Resume saved cycles and inspect interrupted workers. |
| Usage analysis and budgeting | Track observed tokens, execution time, tool activity and repeated attempts. Apply a local cycle budget and compare measured results with a supplied baseline. |
| Independent testing (TestBridge) | Run pytest in restricted Docker containers, normalize outcomes, apply deterministic diagnostic rules, store reports in SQLite, compare regressions, and optionally require selected stage checks before Git delivery. |
| Sensitive-data protection | Locally check candidate files, the Git index and reachable publication history for recognizable credentials, private paths and labeled possible bank details before orchestrator publication. |

### Current development workflow

```text
User goal
  -> Requirements and clarification
  -> Technical design and human approval
  -> Task allocation and context preparation
  -> Worker execution and automated checks
  -> User testing and independent AI review
  -> Explicit Git delivery approval
  -> Record cycle outcome and ask for the next goal
```

When a worker needs a decision, the conversational terminal presents its blocker
and accepts a task-specific answer. Common progress and usage commands read local
records, so they do not consume additional model turns.

### Quickest way to try the current version

From the orchestrator repository, activate your Python environment and open a
separate test project:

```sh
source .venv/bin/activate
python -m pip install -e .
orchestrator chat /path/to/test-project --record
```

Say `continue` to start or resume the workflow. Once you approve the design,
the board shows assigned tasks and their state. During a worker run, type
`board`, `progress`, `usage`, or `pause`. The existing
`orchestrator cycle start --record` menu remains available for detailed control.

Use `history TASK` to find saved attempts, then use `chat TASK RUN_ID`,
`context TASK RUN_ID`, or `output TASK RUN_ID` to inspect one. See the
[terminal board guide](docs/conversational-coordinator.md#terminal-agent-board-and-codex-session-links).

### Worker progress and stalled runs

During execution, `board`, `progress`, and `output TASK` show the last observed
worker progress when it is available. By default the local watchdog stops a worker
after five minutes without meaningful Codex progress. An observed shell command
in progress receives ten minutes of inactivity time to accommodate slow tests.
The existing 30-minute hard execution limit still applies.

If a task needs a longer inactivity allowance, set positive seconds in your test
terminal before starting the orchestrator, for example:

```sh
export ORCHESTRATOR_WORKER_IDLE_SECONDS=300
export ORCHESTRATOR_WORKER_COMMAND_IDLE_SECONDS=900
orchestrator chat /path/to/test-project --record
```

A watchdog stop records the reason and keeps the partial work and evidence for
inspection. Downstream tasks remain blocked. Inspect `output TASK` and the current
files, then explicitly type `retry` if appropriate. A retry rebuilds the approved
task's context and reruns its required checks. A missing CLI usage receipt leaves
that attempt's token consumption unknown; the observed cycle total is only a lower
bound. Automatic replay could spend more unmeasured usage, so each retry is explicit.
If Codex reports that the account usage limit was reached, the organizer keeps
the interrupted assignment and partial files. Once Codex usage is available again,
reopen the same project and plans directory and type `resume` at the `You` prompt.
This retries the interrupted assignment through the existing checks, without
replanning completed stages. It does not poll, bypass, or reset the account limit;
failed sessions may need a fresh Codex thread with a saved recovery brief.
When chat runs through an open input pipe, the worker wait also returns on completion
or stop without requiring another input line. Buffered commands and ordinary prompts
share the same reader.

### Worker cleanup and recovery

Model completion and process exit are separate. The worker waits a bounded ten
seconds for the process group to disappear after its leader exits. If cleanup is
still pending, the project lease remains held; do not start another worker.
For a successful exit in a shared workspace, the orchestrator preserves the
result and event-log hashes and tentative workspace snapshot. After the owner
and worker group have exited, explicit local recovery can validate intact
evidence without invoking Codex again. It does not accept verification or publish.
Changed files, missing receipts, old attempts without exit evidence and isolated
worktrees require inspection and, if necessary, an explicit retry.

Exit the old organizer with `:save`, then inspect the cycle status and recover
the reported run ID:

```sh
orchestrator cycle status "$SESSION"
orchestrator cycle deliver "$SESSION" recover --run-id RUN_ID
```

Confirm only after inspecting partial work and stopping external writers. If
the group is still active or its status is uncertain, recovery refuses to release
the lease. No process group is signaled after its leader has been reaped.

### Current limitations

- Workers execute serially. A blocked stage waits for the user's decision before
  dispatching its next task.
- Worker answers are saved as scoped feedback and require an explicit retry.
- The token budget uses observed local CLI usage. A percentage of a user-supplied
  remaining-token estimate can be allocated, but the actual Codex five-hour
  account allowance is not automatically measured.
- Default reasoning effort follows responsibility and task difficulty. Automatic model
  escalation after failure remains a future feature.

### Default model and reasoning policy

New interactive projects use these defaults unless a user supplies a custom model
or palette. Existing approved allocations are preserved. The catalog supports the
current Sol and Astra IDs (`gpt-6.2-sol` and `gpt-6.2-astra`).

| Responsibility | Model | Effort |
| --- | --- | --- |
| Requirements and organizer | Sol | Low |
| Planning and architecture | Astra | Medium |
| Architecture with a complex planned task or scope-changing clarification | Astra | High |
| Implementation | Sol | Medium for routine, high for moderate or complex |
| Stage review | Sol | High |
| Explicit whole-codebase review | Sol | Ultra |
| Independent automated testing | TestBridge | No AI usage |

Use `orchestrator review-codebase PROJECT` to explicitly request a separate
whole-codebase review. Its advisory report does not grant delivery approval.
TestBridge remains an independently configured deterministic Docker test runner;
it needs an approved image and test selectors before it can run.
  The terminal distinguishes reported model settings from requested or locally
  configured settings.

Model calls in automated tests are simulated, so live Codex behavior still
needs manual acceptance testing. TestBridge itself requires no AI account.

### Independent test verification

TestBridge runs independently of the orchestrator. See
[TestBridge examples and commands](examples/testbridge/README.md) for the
standalone runner, JSON reports, history and comparisons.

To opt in to testing for an approved delivery stage, first build an approved
Docker image and inspect its immutable ID:

```sh
docker build -t testbridge-pytest:local -f examples/testbridge/Dockerfile examples/testbridge
IMAGE="$(docker image inspect testbridge-pytest:local --format '{{.Id}}')"
orchestrator cycle testbridge "$SESSION" --stage core
orchestrator cycle testbridge "$SESSION" --stage core --image "$IMAGE" \
  --check G1=tests/test_notes.py::test_reload --required
```

Replace the stage and selector with the actual approved plan's IDs and test
files. Omit `--required` for informational reports. The normal feature and chat
workflow stops after worker verification when required evidence is missing or stale.
Run `orchestrator cycle testbridge "$SESSION" --stage core --run` and then
resume delivery. Delivery presents the saved report and includes it in review
context. Required checks must pass on the current candidate before stage
acceptance, review, commit and publication. An unchanged candidate reuses its
saved report. Use `--rerun` to request a fresh report before publication.
Existing worker evidence and human review still apply.

This MVP requires pytest and an approved local Docker image. It exports tracked
files and explicitly owned stage files, excludes unrelated untracked files,
and rejects missing tracked files or symlinks. Tests maintained by the project
can influence their own results. Strong independent acceptance suites and
multi-framework integration are future work.

## Quick start: open a terminal and test the latest code

### 1. Open the orchestrator in a fresh terminal (macOS)

In PyCharm, open the orchestrator project and choose **View → Tool Windows → Terminal**.
Use the **+** button in the terminal tool window to open another terminal tab. Alternatively,
open macOS Terminal and run `cd` followed by the path to your cloned orchestrator repository.

Open the repository directory (replace the example path in an external terminal). If PyCharm's
terminal already opens at the repository root, skip the first line:

```sh
cd /path/to/codex-project-orchestrator
source .venv/bin/activate
orchestrator cycle --help
```

The prompt should begin with `(.venv)`. If the virtual environment does not exist (for example,
on a fresh checkout), run `python3 -m venv .venv`, activate it as above, and install the package:

```sh
python -m pip install -e '.[dev,web]'
```

The editable installation means local Python changes are available in the terminal without
reinstalling the project after each commit.

### 2. Run the fast automated cycle tests first

```sh
python -m pytest tests/test_cycle_store.py tests/test_cycle_manager.py tests/test_cycle_cli.py tests/test_feedback_records.py tests/test_cycle_feedback.py -q
```

These tests simulate Codex and remote pushes, using temporary repositories. They verify the
cycle records, targeted feedback, preservation of independent tasks, final commit contents,
and user push confirmation without using your Codex account. For the full project suite, run
`python -m pytest -q`, then
`ruff check src tests examples` and `ruff format --check src tests examples`.

### 3. Create a disposable real-worker test project

Run these commands from the orchestrator directory. The sample is copied into a unique folder
under ignored `plans/`, so the real worker never edits your orchestrator source:

```sh
mkdir -p plans
PROJECT="$(mktemp -d "$PWD/plans/notes-smoke.XXXXXX")"
cp -R examples/worker-smoke/. "$PROJECT/"
git -C "$PROJECT" init -b main
git -C "$PROJECT" add .
git -C "$PROJECT" commit -m "Initialize disposable notes app"
printf '%s\n' "$PROJECT"
```

If Git asks for an identity, configure your own name and email in that repository and rerun
the initial commit. For the complete push/merge workflow, create an empty disposable private
remote repository on your Git host. Connect it and explicitly publish its initial main commit
using your own Git credentials:

```sh
git -C "$PROJECT" remote add origin https://github.com/YOUR_ACCOUNT/YOUR_TEST_REPO.git
git -C "$PROJECT" push -u origin main
```

Replace the URL first. The latter command really pushes the starter commit; skip it if you
only want to test planning locally. Do not put credentials into the URL.

### 4. Start Cycle 001

Check your existing Codex sign-in and start the cycle with the sample brief:

```sh
orchestrator setup
orchestrator cycle new "$PROJECT" --goal "$(cat "$PROJECT/BRIEF.md")"
```

The second command prints a new session path. Copy that actual path into the shell variable
below (do not use the example filename literally):

```sh
SESSION="plans/session-EXAMPLE.json"
orchestrator cycle models "$SESSION"
orchestrator cycle plan "$SESSION"
orchestrator cycle history "$SESSION"
orchestrator cycle status "$SESSION"
```

Answer questions and approve the requirements and technical design together.
The notes app brief asks for independent database, backend, frontend and integration
assignments, with exact files and test evidence. Read the printed stage and task IDs; these
are generated per design, so do not assume that their names match the examples.

#### Automatic planning route and model selection

For a well-defined feature in an existing repository, use the lightweight outline route:

```sh
orchestrator cycle new "$PROJECT" --route outline
```

Intake gathers requirements, Python prepares a scope-only approval draft without another
model call, and the architect designs tasks from the approved brief and a bounded repository
map. The normal stage, verification, review and Git gates still apply. For an unapproved
existing draft, select it with `orchestrator resume "$SESSION" --route outline`.
For a small one-stage task, the compact route can combine planning and design instead.

Configure an available model palette before intake with `orchestrator cycle models "$SESSION"`
to use a routine intake model, standard planning model, strong architect model and automatic
task allocation. Then inspect `orchestrator cycle usage "$SESSION" --details` for measured
tokens, prompt sizes, elapsed times and observed tool completions.
See [planning efficiency evaluation](docs/planning-efficiency-evaluation.md).

The default planning route is `auto`. The requirements agent recommends a compact
route for a small, well-defined local change. Compact planning generates the task plan
and technical design in **one Codex turn**; after approving the requirements plan,
`orchestrator design "$SESSION"` loads the saved draft without another architect
call. Design approval, each stage approval, tests, independent review and push consent
remain required. Complex projects, databases and multi-stage designs use the standard route.
If the compact attempt discovers complexity, it saves a standard fallback and stops;
explicitly resume to use the full workflow.

```sh
orchestrator cycle new "$PROJECT" --route auto
orchestrator resume "$SESSION" --route standard
```

Choose `--route compact` to request the compact route for a small project or
`--route standard` to keep the separate planner and architect. The compact validation
limits still apply; never delete required work to fit them.

The optional `cycle models` command lists models from the installed Codex app-server
and proposes a palette. Confirm it once per project/cycle (subsequent cycles inherit it).
It uses exact catalog IDs, not guessed display names; it doesn't start a model turn.
Routine work uses the economical tier, moderate work the standard tier, and complex
work the strong-reasoning tier when those options are available. The architecture model
uses the strong tier, and each task receives its approved allocated model. A single
agent can have different models for different tasks. The reviewer is still independent.

```sh
orchestrator cycle models "$SESSION" --show
orchestrator design "$SESSION" --auto-models
```

Use `--auto-models` to apply the palette to an existing unstarted design, creating a
new reviewable revision if needed. New designs use the palette automatically. Once
delivery starts, retain the approved choices and apply a new palette in a future cycle.
The model review menu and `--agent-model` let you override automatic choices; manual
choices take precedence. If catalog access is unavailable, decline or continue with
the Codex default. The catalog is not a guarantee of account access at dispatch.
See [optimization testing](docs/planning-optimization-testing.md).

If you stop after planning, close the terminal and resume later by activating the
orchestrator environment and setting `SESSION` to the saved path again. Then run
`orchestrator cycle status "$SESSION"`. Status and history alone never launch a model.

### Inspect persistent Codex sessions and usage

The orchestrator now remembers Codex thread IDs for requirements, planning, architecture
and each implementation agent/workstream. It resumes the exact known ID on related work.
Frontend, backend, database and read-only verification keep separate conversations, even
when the planner assigns the same logical agent to multiple workstreams. The independent
reviewer always starts a fresh read-only turn.

```sh
orchestrator cycle sessions "$SESSION"
orchestrator cycle usage "$SESSION"
orchestrator cycle usage "$SESSION" --details
orchestrator cycle usage "$SESSION" --summary
orchestrator cycle context-audit "$SESSION"
orchestrator cycle analyze "$SESSION"
orchestrator cycle budget "$SESSION" --limit 50000
orchestrator cycle budget "$SESSION"
orchestrator cycle budget "$SESSION" --remaining-tokens 100000
orchestrator cycle start --local --record --remaining-tokens 100000
```

`context-audit` measures each saved worker prompt in the selected delivery, including
historical attempts. Use `--task T1` to narrow the report. It partitions actual UTF-8
wire bytes and reports exact repeated values by field path, without printing the values.
Duplicate bytes overlap the category totals and may be intentional; they are not token
estimates. The audit is read-only and uses no additional model calls.

The terminal navigation menu also offers **Set or change cycle token budget** and
**Analyze expensive and repeated operations**. The budget is opt-in per registered
cycle (including its archived correction deliveries); set `--limit 0` to disable it.
When you supply a remaining token estimate, the default allocation is 50% of
that estimate as additional observed tokens. Use `--percent` to change the share.
This does not read or enforce the account's five-hour usage allowance.
At 80% the menu and new-turn dispatch warn you, and at 100% it prevents new
managed Codex turns.
An already-running turn can exceed the limit, and missing CLI usage means the
observed count is a lower bound, not an account billing limit. Local checks,
review of saved evidence and Git operations remain available. A new cycle
starts without a budget until you configure it.

The compact summary is also printed after finishing a cycle. It reports input
plus output tokens, not cached input or reasoning tokens a second time. Coverage
shows how many turns supplied both counts. The analyzer ranks tasks and roles
by tokens and execution time and lists repeated and non-completed attempts.
These signals help investigate inefficiency; retries are not necessarily waste.

To compare with a regular Codex run, use the same goal, starting revision,
acceptance tests and timing boundaries, then enter the measured baseline:

```sh
orchestrator cycle analyze "$SESSION" --baseline-tokens 60000 --baseline-seconds 180
```

The seconds measure summed AI turn durations, not total wall-clock project time.
Token differences are withheld when any managed turn lacks complete token counts.
The existing model palette (`orchestrator cycle models "$SESSION"`) remains
the way to allocate models based on task difficulty; the analyzer never changes
model or reasoning settings automatically.

These commands only inspect local records. The first shows saved thread IDs; the second
groups measured token usage and elapsed time by role, stage, task and fresh/resumed turns.
It also groups by requested model to help compare allocation choices.
Uncached input tokens are calculated per turn as input tokens minus cached input tokens
when both counts are available. Cached input is part of total input. Check token
coverage before comparing runs; missing values remain unknown.
Missing usage is reported as unknown: historical/ad-hoc calls are not reconstructed.
The session ID and observed token counts are also shown after a managed turn.

Requirements/architect clarification follow-ups send only new answers when the saved
context matches. Workers still receive a freshly built, approved assignment and current
inputs every time, even when their thread is resumed. Changing model, design revision,
project, workstream or permissions starts a fresh thread; persistent threads also rotate
after eight successful turns. Failed or interrupted turns retire their binding and a
deliberate retry starts fresh. No request is automatically replayed on a failed resume.
New cycles and scoped correction delivery designs start separate threads.

For a fresh-session baseline, use `export ORCHESTRATOR_FRESH_SESSIONS=1` in a separate
test terminal. Create an equivalent disposable project with the same goal and model
settings. Compare its usage report to the persistent-session run, then
`unset ORCHESTRATOR_FRESH_SESSIONS`. Reusing a thread does not guarantee less billing:
the model may process its previous history. Compare measured tokens and correctness.
See [session and usage testing](docs/session-usage-testing.md) for specific checks.

### 5. Deliver a stage and test the feedback loop

With a clean base branch and an approved design, enable stage branches once and pick the
first delivery stage from the design. New cycles cannot run before a branch is both
enabled and prepared.

```sh
orchestrator cycle deliver "$SESSION" enable --base main
STAGE="ACTUAL_STAGE_ID"
orchestrator cycle deliver "$SESSION" approve --stage "$STAGE"
orchestrator cycle deliver "$SESSION" prepare --stage "$STAGE"
orchestrator cycle deliver "$SESSION" run --stage "$STAGE"
```

Inspect the run evidence folder printed in the terminal and actually perform its required
human checks. Copy the reported run ID, then verify:

```sh
RUN_ID="ACTUAL_RUN_ID"
orchestrator cycle deliver "$SESSION" verify --run-id "$RUN_ID"
```

A failed or blocked run prints its status, diagnostic and evidence folder and returns exit
code 1 (a stopped run returns 130). Inspect it, then explicitly retry; it will not automatically
advance the stage.

Choose improvement when the terminal asks if you want a correction, or record it explicitly
with `orchestrator cycle feedback "$SESSION" --kind improve --task ACTUAL_TASK_ID`.
For a frontend correction, choose the frontend task; a useful
test is "Make the empty-state text clearer." Check that the branch, task, workstream and
owned files match the approved assignment. If the stage is still uncommitted, retry:

```sh
orchestrator cycle deliver "$SESSION" retry --stage "$STAGE"
```

Expect only the selected agent to run, a new run ID, the original checks plus a feedback check,
and previously verified independent tasks to retain their run IDs. Use the new run ID when
verifying. Repeat run/verify until all tasks in the stage pass, then:

```sh
orchestrator cycle deliver "$SESSION" accept --stage "$STAGE"
```

For the notes sample, run the generated app and tests from a separate terminal in the
disposable project folder (see the sample's README for its environment setup). Check that
blank titles are rejected, notes display newest first, and your disposable notes persist
after restarting. These are product checks, separate from the orchestrator's automated tests.

### 6. Review, push, merge and finish

For the last delivery stage only, after all earlier merges and successful final checks,
record the final feedback before running review:

```sh
orchestrator cycle feedback "$SESSION" --kind goal-achieved --stage "$STAGE"
```

For every accepted stage:

```sh
orchestrator cycle deliver "$SESSION" review --stage "$STAGE"
orchestrator cycle deliver "$SESSION" commit --stage "$STAGE"
orchestrator cycle deliver "$SESSION" push
```

Review must approve the actual changes first. At the push prompt, inspect the displayed commit,
branch and destination and answer yes only if you want to publish. Try answering no first to
confirm nothing is pushed. Merge the stage branch into main on your Git host using a normal
merge (not squash/rebase), then run:

```sh
orchestrator cycle deliver "$SESSION" refresh
orchestrator cycle deliver "$SESSION" record-merge --stage "$STAGE"
```

Select the next stage and repeat. After the final merge:

```sh
orchestrator cycle finish "$SESSION"
orchestrator cycle history "$SESSION"
orchestrator cycle next "$SESSION"
```

Expect Cycle 001 to be completed, with timestamps, feedback, and commit SHAs. The final commit
message should include the goal-achieved note and acceptance ID. The next command asks for
another goal, creates Cycle 002, and prints its new session path. Replace `SESSION` with that
path when continuing. See [feedback acceptance checks](docs/cycle-feedback-testing.md)
for additional failure and boundary tests.

## Terminal development cycles (current version)

A project can now contain numbered development cycles, each with a goal, UTC start and
completion timestamps, delivered changes, feedback and verified stage commit SHAs.
The existing planning, stage execution, review and Git gates are reused. No browser UI
changes are included in this version.

### Interactive cycle navigation

Run from the orchestrator's activated Python environment:

```sh
orchestrator cycle start
```

Choose a saved project or create a new cycle, then select the next action from
the menu. To open an exact saved session directly:

```sh
orchestrator cycle start plans/session-EXAMPLE.json
```

The menu reads the current checkpoint and offers the relevant actions, including
planning and approval, feature implementation and tests, PR merge or local merge,
scoped corrections, cycle completion and a new development cycle. Each action
returns to the menu. The user is still asked to approve the plan, publication
and merge at the existing checkpoints.

You can inspect usage and history, adjust context file and package budgets, and
check GitHub connection from the menu. Failure or a declined approval returns to
saved progress. Explicit retry and recovery remain available when relevant.
For a compatible blocked worker report, the menu offers local evidence reconciliation
without calling a model. The saved checks and file hashes must still pass validation.
Select **Save and exit** or type `:save` at a menu to pause. Opening the menu
does not launch an AI request; only choosing a planning, implementation or
review action can do so.

For local-only project creation, use `orchestrator cycle start --local`.
The individual terminal commands below remain available for direct control and recovery.

#### Recording terminal output for a Codex review

To keep a live local transcript while using the interactive menu:

```sh
orchestrator cycle start --record
```

Or resume a specific project with `orchestrator cycle start SESSION --record`.
The terminal prints the recording path, which is a separate private log file
under `plans/terminal-logs/` (or the selected `--directory`). Prompts and
Python command output are recorded as they appear, including recognized errors.
The logs are ignored by Git and recognizable credentials are omitted from recorded
lines. The recording is local; it does not automatically submit a message to a
Codex chat. Ask Codex to inspect the latest terminal log from the shared workspace.
Shell history, direct subprocess terminal output and password entry are outside
this recording. Keep transcripts private because they can contain project details.

### GitHub connection (initial setup)

Before asking for a new project's goal, `cycle new` checks its local Git repository,
origin, branch, GitHub CLI sign-in and read access to the GitHub repository. If
GitHub is disconnected, you can connect an existing repository or continue locally.
Use a credential-free GitHub HTTPS or SSH remote URL. If the folder has no Git
repository, accepting connection setup initializes it on `main`.

```sh
orchestrator cycle github /path/to/project --status-only
orchestrator cycle github /path/to/project
orchestrator cycle new /path/to/project
```

Install [GitHub CLI](https://cli.github.com/) if needed. If sign-in is required, the
interactive setup offers to open GitHub's own authorization flow. Follow the
instructions in the terminal to complete sign-in. The orchestrator does not store
authentication tokens or include them in planning sessions. Existing origin
configuration is preserved. For local-only projects, use `cycle new PROJECT --local`.
GitHub read access does not establish push permission. Create the initial local
commit and configure your Git credentials before delivery; pull requests and
merging remain separate from connection setup.

### Adaptive branch management

The technical design displays the workspace strategy for each task. Independent
writers with distinct agents and disjoint declared file inputs and outputs are
eligible for private local agent branches and worktrees. Small stages, dependent
tasks, shared-file tasks and combined verification use the feature's shared stage
branch. Worktree dispatch is currently serialized.

```mermaid
flowchart TD
    Base[Local integration base] --> Stage[Feature stage branch]
    Stage --> Split{Independent compatible writers?}
    Split -->|Yes| A[Agent branch and worktree A]
    Split -->|Yes| B[Agent branch and worktree B]
    Split -->|No| Shared[Shared stage implementation]
    A -->|Audited local patch| Integrated[Combined stage tree]
    B -->|Audited local patch| Integrated
    Shared --> Integrated
    Integrated --> Checks[Combined checks and user testing]
    Checks --> Review[Independent review]
    Review --> Permission[User approves publication]
    Permission --> Push[Commit and optional push of stage branch]
```

Use a clean `develop` checkout as the integration base if your project has one:

```sh
git -C /path/to/project switch develop
orchestrator cycle feature SESSION --stage STAGE --base develop
```

Omitting `--base` defaults to the checked-out branch when the cycle first enables stage
branches. Use `--base main` for a simple repository. The selected base is preserved
throughout that delivery. The orchestrator does not automatically merge into it.

Successful isolated workers create a local draft commit and apply their audited
changes to the uncommitted stage. Agent branches are never pushed by the workflow.
The terminal prints each agent branch and worktree location; failed attempts leave
their files isolated for inspection. A retry runs only the affected assignment on the
shared stage. Worktrees remain under `.orchestrator-worktrees` beside the target
project for inspection.

### Sensitive-data protection before Git delivery

The orchestrator runs deterministic Python checks before AI review, before its
publication and agent draft commits, and before pushing an approved commit.
No AI account or model call is needed for these checks. Findings identify the
type and location without printing the matched value. Recognizable credentials,
private file paths and labeled possible bank details block publication. Inspect
the finding locally, remove the sensitive data and repeat review and approval.
The terminal reports successful checks under the configured rules.

The push check conservatively scans the reachable history, including earlier
commits whose sensitive content was later deleted. It requires complete local
history and supports up to 5,000 commits, subject to the existing Git output
and timeout limits. A scan error blocks delivery. This version also blocks
possible bank-account findings pending local correction. It has no override
for suspected values. It uses pattern matching, so unknown formats, encoded
data and unlabeled personal information may escape detection. Direct Git pushes
outside the orchestrator require their own protection.

### GitHub pull request delivery

For a cycle that delivers directly to `main`, start from a clean local main checkout.
Use `--base main` when delivering its first feature. After the automated checks,
manual testing and AI review, the terminal shows the generated PR title and body
before asking to commit, push the feature branch and create the PR.

```sh
orchestrator cycle feature SESSION --stage STAGE --base main
orchestrator cycle pr SESSION status --stage STAGE
orchestrator cycle pr SESSION merge --stage STAGE
```

Replace SESSION and STAGE with the saved session path and actual approved stage ID.
The PR description reuses the approved requirements, task descriptions, reviewed
paths and observed test outcomes. It contains the user test note, and it does not
require a separate model call. Review the preview before publishing it to GitHub.

The status command reads GitHub CI and review results. Merge requires the exact
reviewed and pushed head, an unchanged integration base, passing reported checks,
and a mergeable GitHub state. If no CI checks are configured, status explicitly
reports that fact. Pending, failed, conflicting or unknown checks block merge.
The merge command asks for explicit permission and rechecks the remote state.
It requests a merge commit and pins the approved head SHA; GitHub's own branch
rules still apply. No admin override, automatic merge queue, squash or rebase is
requested.

After GitHub confirms the merge, the orchestrator fast-forwards the local base,
checks merge ancestry, records the stage acceptance and saves the PR number and
merge SHA in cycle history. If the network fails after a push or merge, resume with:

```sh
orchestrator cycle pr SESSION create --stage STAGE
orchestrator cycle pr SESSION status --stage STAGE
orchestrator cycle pr SESSION merge --stage STAGE
```

Creation finds an existing matching PR. Merge resumes local synchronization when
GitHub already reports the PR merged. If the integration base changes before
merge, a new reviewed delivery against the refreshed base is needed. For a larger
project using `--base develop`, stage PRs target develop; promotion of the integrated
develop branch to main is a separate release review and merge.

```mermaid
flowchart TD
    Connect[Initial GitHub connection check] --> Idea[New cycle: ask for goal]
    Idea --> Plan[Clarify requirements and draft technical design]
    Plan --> Approval[User approves combined plan]
    Approval --> Stage[Prepare stage branch and implement]
    Stage --> Automated[Run automated task and combined stage checks]
    Automated --> Tests[Show evidence and user testing page]
    Tests --> FeedbackChoice{Your feedback}
    FeedbackChoice -->|Improve| Target[Retry selected affected assignment]
    Target --> Tests
    FeedbackChoice -->|Current stage accepted| Final{Final delivery stage?}
    Final -->|No| Review[Independent AI review]
    Final -->|Yes| Goal[Record goal-achieved feedback]
    Goal --> Review
    Review -->|Changes requested| Target
    Review -->|Approved| Permission{User approves publication?}
    Permission -->|Yes| Commit[Commit and push if origin configured]
    Permission -->|Not yet| PauseReview[Save accepted work and review]
    PauseReview --> Permission
    Commit --> Hosted{GitHub remote?}
    Hosted -->|Yes| PR[Create PR and inspect CI]
    PR --> MergeApproval[User approves PR merge]
    MergeApproval --> Merge[Merge, synchronize and record]
    Hosted -->|No| Merge
    Merge --> More{More stages?}
    More -->|Yes| Stage
    More -->|No| Feedback[Finish cycle with recorded goal acceptance]
    Feedback --> Again{Another idea?}
    Again -->|Yes| Idea
    Again -->|Later| Pause[Save history and return later]
```

Start from the orchestrator repository with its Python environment activated:

```sh
orchestrator cycle new /path/to/project
orchestrator cycle plan plans/session-EXAMPLE.json
orchestrator cycle status plans/session-EXAMPLE.json
orchestrator cycle history plans/session-EXAMPLE.json
```

Use the real session path printed by the first command. For an existing session, use
`orchestrator cycle register SESSION` instead. Imported timestamps are estimated from the
session's modification time and marked imported. Keep sessions under ignored plans/.
Before delivering, initialize the project's Git repository, configure Git identity,
and make an initial clean base commit. Configure origin if you want to push to a remote.
Use the default design output path.

For the streamlined terminal workflow, use:

```sh
orchestrator cycle plan SESSION
orchestrator cycle feature SESSION --stage STAGE --base main
```

The combined planning command collects the brief, generates the local scope outline and
drafts the technical design for **one** approval. It keeps both checkpoints unapproved
until the operator approves the combined review. Save and resume the same command to
continue without restarting a completed draft. Existing approved sessions and the
separate `resume` and `design` commands remain supported.
The command prints the first ready stage ID. Use `cycle status SESSION` to inspect
saved progress and locate the next feature command.

The feature command prepares stage branches from the approved design, advances ready tasks
through their structured automated evidence, and displays the combined user testing checklist.
It stops on failures and external read-only prerequisites needing human confirmation. Enter
actual test evidence, `:improve` for scoped feedback, or `:save` to pause. After independent
AI review passes, confirm publication once. With no origin, the command creates a local
commit. A configured remote is displayed before approval and only the approved branch is
pushed. Existing committed work can be resumed without launching another worker or reviewer.
Newly generated plans assign each combined stage check to a worker after its required
implementation tasks. Passing command evidence is required before stage acceptance.
Older plans retain their recorded verification history and display a manual confirmation
notice for checks without an evidence mapping.

The independent reviewer receives your recorded manual test results along with the
automated evidence. An unchanged completed review can be reused, even if it requested
changes. Resume with the same feature command to see the saved findings. After resolving
the findings, run the feature command again. To explicitly retry an interrupted or
completed review of an accepted feature, use:

```sh
orchestrator cycle feature SESSION --stage STAGE --retry-review
```

This option requires accepted feature testing and does not dispatch implementation work.
For GitHub remotes, follow the PR status and merge commands above. For local-only
or other Git hosts, merge the reviewed stage into the integration base and record
the merge before proceeding.
The manual commands below remain available for diagnostics and recovery.

For the manual workflow:

```sh
orchestrator cycle deliver SESSION enable --base main
orchestrator cycle deliver SESSION approve --stage STAGE
orchestrator cycle deliver SESSION prepare --stage STAGE
orchestrator cycle deliver SESSION run --stage STAGE
orchestrator cycle deliver SESSION verify --run-id RUN_ID
orchestrator cycle deliver SESSION accept --stage STAGE
orchestrator cycle deliver SESSION review --stage STAGE
orchestrator cycle deliver SESSION commit --stage STAGE
orchestrator cycle deliver SESSION push
```

Repeat run/verify for every task before accepting the stage. Before reviewing and committing
the final stage of a feedback-enabled cycle, record goal acceptance using the command below.
Review and verification prompts
require your actual checks. Push displays the exact commit, branch and remote and asks permission.
Manually merge on the Git host or in your terminal, refresh the local base if needed, and use
`orchestrator cycle deliver SESSION record-merge --stage STAGE`. Prepare the next stage only
after recording prerequisite merges. The delivery command also offers pause, resume, retry,
recovery and status actions. No inference or Git writes happen when viewing cycle history/status.

After every delivery stage has a recorded merge, return to the clean integrated base:

```sh
orchestrator cycle finish SESSION
orchestrator cycle next SESSION
```

Finish prompts for what changed and uses the final acceptance feedback. Legacy cycles that
have not enabled feedback rounds can still use the original finish prompt. Next prompts for the next goal and prints
a fresh session path. It carries the immediately preceding cycle's goal, outcomes, feedback
and commit references into the planner as historical context. Earlier cycle sessions and
artifacts stay available. Feedback does not automatically enlarge the next goal.
Between cycles, simply exit the terminal and later run cycle status/history. No automatic
inference, deployment, merge or push is triggered by finishing a cycle.

### Two types of feedback during a cycle

After testing, if a correction or addition fits an existing task's approved scope, enter:

```sh
orchestrator cycle feedback SESSION --kind improve --task TASK_ID
orchestrator cycle deliver SESSION retry --stage STAGE
```

The verify command also asks whether the current implementation task needs improvement before
acceptance. Running `orchestrator cycle feedback SESSION` without options prompts for the type,
note and affected task or final stage.

The terminal asks for feedback and displays the saved assignment, agent, workstream and exact
owned files. Only that selected assignment is retried, using its existing model and skills.
The new attempt includes your feedback and must pass its original checks plus a focused
feedback check. Verify the new attempt and accept the combined stage again. Other independent
verified tasks are preserved; previously executed dependent tasks or overlapping audited files
block the narrow retry. Do not select a frontend assignment for a database contract change.
Wider changes require an explicit design scope decision; this version does not automatically
expand ownership or migrate previous acceptance across a redesigned plan.

If the original task's stage has already merged, the same feedback command creates a
scoped correction delivery **inside the current cycle**. It keeps old commits and evidence,
retains unfinished stages, and adds read-only regression checks for affected merged tasks.
No model runs when recording feedback. Copy the new session filename and correction stage
ID printed by the command:

```sh
SESSION="ACTUAL_CORRECTION_SESSION_PATH"
STAGE="ACTUAL_CORRECTION_STAGE_ID"
orchestrator design "$SESSION"
orchestrator cycle deliver "$SESSION" enable --base main
orchestrator cycle deliver "$SESSION" approve --stage "$STAGE"
orchestrator cycle deliver "$SESSION" prepare --stage "$STAGE"
orchestrator cycle deliver "$SESSION" retry --stage "$STAGE"
```

Verify the corrected run and dispatch any remaining read-only regression tasks using
`run`. Accept the stage only after all checks, then use normal review, commit, push
confirmation and recorded merge. Continue unfinished stages. A previous session filename
still works with `cycle history` and `cycle status`, which point to the active round.
Do not rewrite a committed but unmerged stage; finish its merge first. Dirty files,
missing archived context, or a correction to a task no longer in the current scoped
design require an explicit scope decision rather than silently discarding work.

When all other stages have recorded merges and the final stage's checks pass:

```sh
orchestrator cycle feedback SESSION --kind goal-achieved --stage FINAL_STAGE
orchestrator cycle deliver SESSION review --stage FINAL_STAGE
orchestrator cycle deliver SESSION commit --stage FINAL_STAGE
orchestrator cycle deliver SESSION push
```

Goal-achieved feedback is timestamped and binds the current test evidence. It becomes part
of the AI-review fingerprint and commit message (cycle number, note, timestamp and acceptance
ID). Even a no-change final verification stage creates a metadata-only commit so the feedback
is in Git history. AI approval and a separate explicit push confirmation are still required.
After manual merge and merge recording, finish the same cycle. New cycles use this final
acceptance gate by default; existing registered cycles adopt it when feedback is recorded.


A Python project planner and local execution coordinator, with a terminal interface and a
Streamlit dashboard. Plan frontend, backend, database and integration work, inspect each agent's
context, then run approved assignments through your installed Codex CLI one at a time.

## Earlier dashboard workflow

The diagram shows the existing dashboard workflow as of 16 November 2026 (with stage branches enabled). Product stages 1–3 describe
the planner itself; **delivery stages** are the smaller implementation milestones it creates
for your project. Every delivery stage has its own approval and verification gates.

```mermaid
flowchart TD
    Start[Describe your project] --> Setup[Check Codex installation and sign-in]
    Setup --> Intake[Stage 1: clarify requirements and boundaries]
    Intake --> Requirements{Approve requirements?}
    Requirements -->|Feedback| Intake
    Requirements -->|Approve| Design[Stage 2: architecture and delivery stages]
    Design --> Team[Assign tasks, agents, skills, models and context]
    Team --> DesignReview{Approve technical design?}
    DesignReview -->|Feedback or reallocation| Design
    DesignReview -->|Approve| StagePlan{Approve this delivery stage's plan?}
    StagePlan -->|Feedback| Design
    StagePlan -->|Approve| Branch[Create or switch to this stage branch from the integration base]
    Branch --> Dispatch[Stage 3: explicitly run next ready task]
    Dispatch --> Gates{Prerequisite tasks verified and stages merged?}
    Gates -->|No| Wait[Resolve prerequisites or missing approvals]
    Wait --> Dispatch
    Gates -->|Yes| Context[Rebuild and save bounded context under project lock]
    Context --> Ready{Required context ready?}
    Ready -->|No| Resolve[Resolve missing inputs, skills or budgets]
    Resolve --> Dispatch
    Ready -->|Yes| Worker[Run assigned worker and model: one task at a time]
    Worker --> Evidence[Validate report, command evidence and observed file changes]
    Evidence --> Result{Run completed with valid evidence?}
    Result -->|Failed, blocked or stopped| Inspect[Inspect report and partial edits; explicitly retry]
    Inspect --> Dispatch
    Result -->|Yes| Human[User reviews output and performs required manual tests]
    Human --> Verify{Accept task verification?}
    Verify -->|Changes needed or stale artifacts| Inspect
    Verify -->|Accept| Tasks{All tasks in this delivery stage verified?}
    Tasks -->|No: explicitly dispatch next task| Dispatch
    Tasks -->|Yes| StageReview[Review combined changes and record stage test evidence]
    StageReview --> Accept{Accept stage verification?}
    Accept -->|Changes needed| Inspect
    Accept -->|Accept| Git[Preview this stage in Git connection]
    Git --> Approval{Independent AI reviewer approves exact changes?}
    Approval -->|Approved| Commit[Prepare local commit]
    Approval -->|Changes requested or blocked| Inspect
    Commit --> Permission{User gives permission for this commit and destination?}
    Permission -->|Yes| Push[Push approved commit]
    Permission -->|No or not yet| Local[Keep local commit; do not push]
    Push --> Merge[User merges stage branch into main]
    Merge --> Record[Refresh local base and record stage merge]
    Record --> More{More delivery stages?}
    More -->|Yes| StagePlan
    More -->|No| Done[Project delivery complete]
```

Frontend, backend, database, integration and general workers share one runner. Assignments
without owned files use read-only verification. A selected team of 1–8 logical agents still
executes sequentially. You can inspect context, reports, code diffs and the recorded Codex chat
from the agent workspace.

Every dispatch, retry and acceptance is explicit; refreshing never starts model work. Pause
requests cancellation and preserves partial edits; resume clears the pause and waits for another
dispatch. Feedback, reallocation and model changes that create a design revision require renewed
approval. A completed run waits for user verification; it does not automatically advance the
project. Stage acceptance records human evidence, while Git commit/push is available through explicit dashboard actions after stage acceptance.
Merging and deployment remain manual.

Try **New project → Try worker test project** in the dashboard and follow the
[worker acceptance checklist](docs/worker-testing.md). See the
[quality review](docs/quality-review.md) for current checks and remaining limitations.

## Stack

- Python 3.11+ for the script.
- Typer for commands and help.
- Pydantic for validated JSON plans.
- Streamlit for the optional local dashboard, with small browser components for selection
  and drag-and-drop.
- Git for checkpoints; pytest and Ruff for development checks.

Local JSON files store plans, approvals and run checkpoints. No database server or agent
orchestration library is required.

## Set up

From this repository's directory, with Python 3.11 or later installed:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
orchestrator --help
```

The equivalent module entry point is `python -m codex_orchestrator`.
On this initialized workspace, `.venv` already exists and has the dependencies installed; start
with `source .venv/bin/activate` in each new terminal session.

In PyCharm, open this repository folder as a project and select the existing `.venv/bin/python`
as its Python interpreter. Run `python -m codex_orchestrator --help` in the PyCharm terminal.

Run `orchestrator setup` to check Codex installation and sign-in. Interactive planning also
runs this check after saving your initial idea. The program searches PATH, common install
locations, and the Codex CLI bundled with ChatGPT on macOS. To select a specific executable,
set `CODEX_EXECUTABLE` to its full path in your terminal environment.

If Codex is missing, setup offers to install `@openai/codex` with npm after confirmation. If
npm is unavailable or you prefer another method, it shows the official installation guide
and accepts the path to an installed executable. If sign-in is needed, it offers to open
Codex's browser login and verifies the result before continuing. Existing sign-ins are reused.
Codex handles credential storage. Setup keeps credentials out of the project files.

If you postpone setup, resume your saved session with `orchestrator resume` and its JSON path.
Setup is also available as a separate command so you can check it before starting a session.

## Local browser interface

Install the optional interface and start it from the repository directory:

```sh
python -m pip install -e '.[web]'
orchestrator web
```

Open [the local planner](http://127.0.0.1:8501) on this computer. The server binds to loopback. The browser uses
the same session files, Codex connection, validation, and approval actions as the terminal.
Start a session, answer questions, approve Stage 1, then switch to Technical design.

The “Try sample project” button copies a reading-list starter into an isolated Git repository
under the ignored `plans/samples/` directory and fills in its brief. Create the session and
choose Continue with Codex. The sample asks for a Python/Streamlit/SQLite reading tracker
with book entry, status filters, and persistent storage.

Use Check connection in the sidebar to inspect Codex sign-in. The browser can open Codex's
sign-in flow if necessary. For CLI installation, run `orchestrator setup` in the terminal.
Model requests are triggered by explicit actions. Reloading a saved plan makes no model request.

Stage checks are displayed as planned verification gates. The Dashboard can execute one
approved assignment at a time. Verification requires explicit user acceptance; merging is manual.

## Stage 1: interactive planning

With Codex CLI installed and signed in, start a session from your terminal:

```sh
orchestrator plan . --interactive -o plans/activity-session.json
```

Pass the directory of the project you want to plan for in place of `.`. You can also pass
an initial brief as an argument or with `--brief-file`. If you omit `-o`, the program creates
a unique session file under `plans/`.

1. Describe the feature. The intake model asks about gaps that affect scope or success criteria.
   Type `:plan` at an intake question to proceed with the information you have.
2. The planning model reads the brief and inspects the project. It can ask a clarification
   question before drafting. The plan links tasks to requirements and suggests a specialist
   role, difficulty, dependencies, scope, and automated and human checks for each task.
3. Review the dependency groups and the agent recommendation. Tasks in the same group have
   their dependencies satisfied at the same time. Whether they can run concurrently also
   depends on whether their changes overlap.
4. Choose `approve`, `revise`, or `save`. Approval records the current revision. A revision
   request opens a draft and keeps the previous plan in the session history.

Use `:save` at a question or resume after an interrupted call:

```sh
orchestrator resume plans/activity-session.json
```

The session JSON stores the conversation, structured brief, revisions, and approval. The
interactive workflow ends with the saved plan. It uses read-only Codex planning calls.
Set `--intake-model` and `--model` to choose intake and planning models separately, or
omit them to use your Codex configuration. `--timeout` applies per model call.

On first use, the terminal asks for the intake and planning model IDs that you have not
specified through flags. Press Enter to use the Codex configuration. Enter a model ID
available to your account to select it explicitly. `--planning-model` is an alias for `--model`.
At a question, type `:models` to change these choices. At the plan review prompt, enter
`models`. You can also override them when resuming:

```sh
orchestrator resume plans/activity-session.json --intake-model MODEL_ID --planning-model MODEL_ID
```

Use `default` in the selector or resume options to return to the Codex configuration. Choices
are saved per session. The terminal displays the requested model before each call and the
model reported by the CLI after a successful response. Some CLI versions omit model metadata.
In that case, the display explicitly says the model was unreported and shows the request
setting. Each response stores its stage and requested/reported model names, and each plan
revision keeps its own model attribution even after you change future model choices. Older
session files remain readable and display unknown model attribution where it was not recorded.

## Stage 2: technical design and staged agent workflow

Finish and approve a Stage 1 session, then pass its saved path to the architect:

```sh
orchestrator design plans/activity-session.json
```

The default output is beside the source, such as `plans/activity-session.design.json`.
The same command reopens it and resumes a saved question or draft. Use `--output` to create
a separate design, `--model` / `--architect-model` to choose the architect, and
`--agent-model` to set the initial model choice for proposed agents. Enter `default` to
use Codex's configuration. The architect initially inherits the Stage 1 planning model.

The full review displays the approved requirements and exclusions, repository findings,
components, interfaces, data flow, storage, technology choices, and staged delivery workflow.
Each assignment includes the responsible agent, scope, exact owned files, required and optional
context, model recommendation, selected model, skills, deliverables, checks, escalation,
and handoff. Skill availability is reported from the presence of a named `SKILL.md` file.
A missing or unverified skill remains a setup item.

Each delivery stage has a verification gate. It specifies agent checks with expected results,
required user tests, acceptance criteria, review and failure owners, and completion evidence.
The merge policy calls for actual check commands/results against the audited working tree, review of
the combined stage changes, and any required user acceptance before merging. Dependent stages
are described by the plan as starting after verified merges. The initial runner enforces
accepted prerequisite verification; merge evidence still needs human review. Stage 2 approval
records approval of the design.

At review, choose `approve`, `revise`, `models`, or `save`. The model menu lets you change the
architect for future requests and the selected model for each proposed agent. Allocation
changes create a fresh reviewable revision. At an architect question, use `:models` to change
request defaults or `:save` to exit.

Display a saved design without a model request:

```sh
orchestrator design plans/activity-session.json --show
```

Designs retain the approved Stage 1 revision and a fingerprint of its snapshot. If Stage 1
is revised, approve its new revision and start a new design with a different `--output` path.
The old design stays available as a historical artifact. Required project-file context must
exist before approval. Invalid reference IDs, requirement coverage gaps, dependency cycles,
unordered writes to a shared declared file, and missing dependencies on required upstream
context are rejected. Validation feedback is saved for the next architect attempt.

These structural checks operate on the declared design. Semantic scope decisions still need
review. The runner uses the workspace-write sandbox, which permits project-wide writes;
declared owned paths remain instructions. Verified merges still require human review.
The architect uses the existing read-only Codex adapter. Sessions under `plans/` are ignored by Git.

See [Stage 2 manual checks](docs/stage2-testing.md) for a walkthrough and expected results.

## Create a starter plan

```sh
orchestrator plan . "Build an activity planner with saved activities" \
  --name activity-planner --output plans/activity-planner.json
```

Alternatively, put the brief in a UTF-8 file:

```sh
orchestrator plan . --brief-file examples/brief.md \
  --name activity-planner --output plans/activity-planner.json
```

The starter plan is a **generic offline template**. It records the brief but does not analyze it
or inspect project code. Review and adapt the tasks before implementation. The JSON records
`planning_mode: "template"` to make this explicit.

See [`examples/plan.template.json`](examples/plan.template.json) for a complete output example.

## Ask Codex to plan from a real project

Install the [Codex CLI](https://learn.chatgpt.com/docs/cli) if `codex --version` is unavailable,
then sign in. This optional mode needs a working Codex account and network connection:

```sh
codex --version
codex login
orchestrator plan /path/to/your/project "Add activity creation and editing" \
  --provider codex --output plans/activity-feature.json
```

Replace `/path/to/your/project` with an existing project directory. For a new project, create
the directory first. To use this repository as a planning example, use `.` instead.

This performs one Codex planning call. It asks Codex to inspect the project with read-only
operations and return structured tasks; the script validates the response before saving it.
The JSON records `planning_mode: "codex"`. Review the generated assumptions and acceptance criteria.

The adapter uses the officially supported
[`codex exec` interface](https://learn.chatgpt.com/docs/non-interactive-mode), with
`--sandbox read-only`, `--ask-for-approval never`, `--output-schema`, and
`--output-last-message`. The brief is passed through standard input, without a shell.
Authentication and the default model come from the CLI. There are no credentials in this repo.
Codex account usage applies when you select this provider.

Use `codex login status` to check your sign-in. If you need to sign in, run `codex login` and
complete the ChatGPT browser flow. Keep Codex's credential store outside the repository.
Git ignores `auth.json`, `.env` files, generated plans under `plans/`, and the generated
Codex session-binding and turn-metrics sidecars. Native Codex retains persistent conversation
history in its own local storage. The binding/metrics files contain IDs and numeric
observations, not credentials or copied chat logs. If you choose an
output path elsewhere, review the saved brief and session before staging it. Codex can read
project files during planning, so keep secrets out of the brief and use a project folder that
you are comfortable sharing with your signed-in Codex service.

Use `--model MODEL_NAME` to choose a model available to your account, and `--timeout 600` to
change the default 300-second timeout. Missing Codex, authentication failures, timeouts, and
invalid responses produce an error; they do not silently fall back to template tasks.

### Why use the CLI from Python?

Official OpenAI documentation currently supports both a
[Python SDK (`openai-codex`)](https://learn.chatgpt.com/docs/codex-sdk) and a TypeScript SDK.
This repository uses Python's standard-library `subprocess` module to call `codex exec`.
Planning uses bounded read-only requests; implementation uses persistent chats and streamed
JSON events. Both reuse the installed CLI and its sign-in. You do not need to write JavaScript
or install an SDK to use this code.

These interfaces were checked against official documentation on 2026-11-11 and the locally
installed Codex CLI `0.167.0-alpha.3.2`. Local help confirms the flags above. Older installations
may need updating if a flag is unavailable.

## What a plan contains

Each task includes its workstream, prerequisites, description, and acceptance criteria. Plans
reject duplicate IDs, unknown dependencies, self-dependencies, and cycles. The workflow allows
frontend work with mocks to begin once the contract is agreed, while database and backend work
progress along their own dependencies.

The project directory must exist. Output paths are relative to the terminal's current directory,
and missing output directories are created. Existing output files require `--force` to replace.
Only the chosen plan file is written; the command does not implement any tasks.
For Codex mode, the CLI also manages its own authentication/runtime files and temporary response
files. The script requests read-only project access and does not run the proposed implementation.

## Read the Python code

Start with `planner.py` for the offline template, or `coordinator.py` for the current execution
workflow. The main module boundaries are:

| File | What it does |
| --- | --- |
| `src/codex_orchestrator/planner.py` | Defines the generic offline workflow. |
| `src/codex_orchestrator/models.py` | Defines a task and checks the dependency graph. |
| `src/codex_orchestrator/cli.py` | Reads command-line options and writes the plan. |
| `src/codex_orchestrator/codex.py` | Sends a request and validates structured Codex output. |
| `src/codex_orchestrator/interactive.py` | Runs the terminal intake, planning, and review flow. |
| `src/codex_orchestrator/session.py` | Defines briefs and revisions and saves resumable checkpoints. |
| `src/codex_orchestrator/design.py` | Builds and revises technical designs from approved requirements. |
| `src/codex_orchestrator/coordinator.py` | Derives stage schedules and handles explicit dispatch and acceptance. |
| `src/codex_orchestrator/context_builder.py` | Builds bounded, inspectable assignment packages. |
| `src/codex_orchestrator/execution.py` | Manages the Codex process, project lock, cancellation and verification. |
| `src/codex_orchestrator/worker_models.py` | Defines worker contracts, reports and evidence. |
| `src/codex_orchestrator/worker_runtime.py` | Prepares contracts and reconciles final worker artifacts. |
| `src/codex_orchestrator/worker_audit.py` | Observes bounded file changes and produces diff evidence. |
| `src/codex_orchestrator/web.py` | Opens the local dashboard and planning forms. |
| `tests/` | Checks behavior using Python and pytest. |

The template starts with a contract, then separates database/backend work from frontend work
with mocks. Integration depends on both branches, and verification comes last. This expresses
possible coordination without starting workers. Approved interactive designs can use the
execution coordinator described above.

## Development

```sh
python -m pip install -e '.[dev,web]'
python -m pytest -q
ruff check src tests examples
ruff format --check src tests examples
```

Tests cover planning, revisions, approvals, dependency/stage gates, bounded context, worker
reports, file audits, cancellation and stale-artifact rejection. Model calls are mocked and
execution tests use local fake Codex programs. The suite does not spend account usage or open
native chats. Browser and real-account acceptance steps are documented separately.

## Next increments

1. Add independent stage review and richer test-evidence evaluation.
2. Extend the initial token/timing reports into a workflow analyzer and compare completion
   time, tokens, tool calls, errors and test results against ordinary Codex runs.
3. Add durable process recovery and isolated Git worktrees before parallel worker execution.
4. Extend terminal execution controls and verified commit/merge evidence.

See the [project roadmap](docs/roadmap.md) for the Workflow Analyzer, Task Planner,
Performance Optimizer, and Evaluation Engine.

## Project dashboard

Home lists saved projects. Each project's Dashboard groups planned assignments into
Frontend, Backend, and Database, with shared/integration work listed separately.
Open an assignment to inspect its supplied context, skills, boundaries, model, and
saved read-only plan discussion. Start implementation runs from the same workspace.
Code output also offers a read-only preview
of existing source within that assignment's owned paths. Conversations stay in ignored
local session files and are separated by assignment and design revision.

See [browser testing instructions](docs/web-testing.md) for expected results.

### Compare token usage with regular Codex

Run `orchestrator web`, open [the local dashboard](http://127.0.0.1:8501),
select a saved project, and choose **Usage comparison**. The two panels show:

- **Orchestrator:** recorded usage for the selected cycle, including its archived
  deliveries and managed planning, implementation and review turns.
- **Regular Codex:** observed usage from a single JSONL log you explicitly select.
  Use a regular Codex CLI `--json` export or an existing desktop session rollout
  (typically under `~/.codex/sessions/`). Select a log for direct Codex work,
  not an orchestrator-managed thread. The import does not launch Codex or save
  the log in the project. Logs can contain private conversation and code content;
  only select your own intended log on the local dashboard.

For a new direct-Codex benchmark, you may run the following from a separate
copy of the same starting project (this command consumes Codex usage):

```bash
codex exec --json 'Implement the same approved task' > /tmp/direct-codex.jsonl
```

Select that JSONL file in the right panel. Compare runs with the same starting
code, scope and acceptance criteria. A grouped bar chart above the panels
compares observed counters for each run; unavailable counters are omitted.
Both panels show input, cached and uncached
input, output, reasoning output, total tokens and available coverage. Session
rollouts use the latest cumulative snapshot, not the sum of repeated snapshots.
Missing counters are unknown, and a partial total is not a complete measurement.
The panels compare observed tokens, not subscription quota or billing. Cached
input and reasoning output are subsets and are never added twice.

If your cycle files are in a different plans directory, launch the dashboard with
`ORCHESTRATOR_PLANS=/absolute/path/to/plans orchestrator web` instead.

## Implementation and Codex chats

Approve the technical design and the chosen stage's plan, then choose Start implementation.
The runner uses persistent `codex exec --json` sessions and explicit-ID `codex exec resume`
within the approved agent/workstream boundary, with the workspace-write sandbox
(read-only for verification assignments),
existing Codex sign-in, and the assigned model. Only one task can write in a project at a time.
The run panel refreshes every two seconds and shows events, agent output, status, and the
exact supplied prompt. Open chat in Codex launches `codex://threads/<recorded-thread-id>`;
each current assignment's supplied context is visible in its own message and downloadable
from the panel. Use orchestrator feedback/retry rather than issuing unrelated instructions in
an orchestrator-managed native chat.
Codex also loads its own user/project instructions; the displayed prompt is the context our
application supplies, not an inventory of Codex's internal context.

Drag cards between agent lanes, or use the reassignment form. To introduce another agent,
enter a new role and model in the form; its skills and boundaries are copied from the current
owner and should be reviewed. Reassignment preserves previous revisions and run history,
updates required handoffs, and invalidates approval. Stop an active run and wait for its stopped
status before moving work. Changes already made remain in the project for the next agent.

A completed Codex turn is not a test-pass verdict. Inspect its checks and run the required
manual tests, then accept verification. Dependent tasks wait for accepted prerequisite tasks.
The runner never automatically commits, merges, pushes, or deploys. Its prompt forbids those
actions; owned file boundaries are likewise instructions within the project sandbox.

Runs time out after 30 minutes. Logs and prompts are saved alongside the design in ignored
`plans/` storage. A hard planner crash may leave a project lock in the system temporary directory
(`codex-orchestrator-locks-<uid>`); check and stop the associated Codex process before removing
an abandoned lock. Ordinary shutdown requests cancellation and waits for workers to stop.

References: [Codex CLI](https://learn.chatgpt.com/docs/cli/reference) and
[local chat links](https://learn.chatgpt.com/docs/reference/commands).

## Maintaining the project

See [architecture and maintenance review](docs/architecture.md) for module boundaries,
state rules, reviewed efficiency improvements, and the remaining execution limitations.
Install both development extras (`.[dev,web]`) when working on the UI so its tests run.

## AI team allocation

After creating a technical design, the sidebar offers **AI team** settings on each project
page. Choose 1–8 logical agents and enter a role and accessible model ID (or `default`) for
each. **Suggest task assignments** makes one read-only planner request. Review its task-owner
mapping, reasons, skills, and stage verification owners, then choose **Apply suggested team**.
Applying preserves the task/stage graph and scope, creates a new design revision, and clears
approval. Review and approve the new design and stage plans before starting implementation.

The selected count is a logical team size, not parallel process concurrency. Current execution
still runs one task at a time. Every proposed agent must have a task or verification role;
unused agents and incomplete mappings are rejected. Settings and proposals are local session
data under ignored `plans/`. Refreshing or editing settings never makes a model request.
Task assignment reasons remain in the revision and are supplied to the assigned agent's context.

### Automatic job assessment

The architect assesses task difficulty, uncertainty, dependencies, specialties, context size,
and verification effort while generating the technical design. It chooses a small useful
team and records its reasoning and required model capabilities. The sidebar defaults to
**Planner recommendation** and displays that assessment; choose **Custom team** to override
count, roles, or concrete model IDs. Overall complexity summarizes the hardest planned task.
The assessment uses the latest architect revision, so manual reallocations do not erase the
original recommendation. No extra assessment call runs on page load or refresh. Existing
projects show their stored planner decisions; a new technical-design revision reassesses them.

## Stage 3: execution coordinator

The project Dashboard now includes **Execution coordinator**. Select a delivery stage and
choose **Run next ready task**. The coordinator uses the existing runner and the assigned
agent/model/context, selects a task whose prerequisites have accepted verification, and
keeps project writes sequential. Inspect task and verification opens its agent workspace
for live output, the native Codex chat, and task-level verification controls.

After each task completes, review its checks and accept task verification. Return to the
Dashboard and dispatch the next ready task. Refresh/polling never dispatches jobs. Failed
or stopped attempts block the stage until an explicit retry. **Pause coordinator** saves a
checkpoint and requests cancellation of an active run in this design; **Resume coordinator**
clears the pause but does not itself launch work. Existing changes remain on disk for retries.

When all stage tasks have accepted verification, record review/manual-test evidence and
choose **Accept stage verification**. Dependent stages cannot start before this acceptance,
even through the individual-task runner. Acceptance is tied to the latest verified run IDs
and the design revision, so a new attempt invalidates the previous acceptance. Checkpoints
live beside the design under ignored plans storage and survive browser/server restarts.

This is the first coordinator increment, not the complete Stage 3 pipeline. Automatic test-evidence grading, verified merges, durable crash recovery,
and parallel worktrees remain later increments. Human acceptance is not proof of a merge.

## Stage 3: context builder

Open an Agent workspace, choose **Context**, and select **Build context preview**. This
builds a versioned package locally without inference. It includes approved assignment metadata,
selected requirements/contracts, stage checks, declared project files, existing owned files,
applicable project AGENTS.md files, configured local SKILL.md content, and declared upstream
handoffs. It does not copy another agent's full conversation or crawl the repository.

Each resource shows why it is included, whether it is required, availability, content hash,
and its source run when applicable. Required missing/excluded/truncated inputs block execution;
optional inputs produce warnings. Uncreated owned files are expected. A skill with no configured
location is reported as unconfigured; a configured missing skill blocks implementation.

Default budgets are 128 KiB per package, 24 KiB per file, 16 KiB per handoff, and 32 unique
resources. The package limit also caps the actual worker prompt. **Context budgets** lets
you change byte limits for future builds, or use the terminal:

```sh
orchestrator cycle context "$SESSION"
orchestrator cycle context "$SESSION" --task ACTUAL_TASK_ID
orchestrator cycle context "$SESSION" --task ACTUAL_TASK_ID --full
orchestrator cycle context "$SESSION" --budget-kib 64 --file-kib 12 --handoff-kib 6
```

The first two commands list tasks and resource availability/hash metadata. `--full`
shows the canonical snapshot, including content and applicable feedback. No Codex call
runs. The last command changes budgets explicitly; defaults are deliberately large
enough for required source and can be narrowed for a small project. These are byte
limits, not billed token counts. Narrow large assignments or raise an appropriate
limit when required resources do not fit; required content is never silently dropped.

New designs use `task_summary` for the verified prerequisite summary and
`upstream_file` with `producer-task-id:file-path` for only the named files needed.
Legacy `task_output` references still include their owned files. Related corrections
can retrieve the original merged summary without copying its entire history.
Generated agent logs and conversations cannot enter context as ordinary project files.

The full canonical snapshot remains on disk. The worker receives a compact JSON
projection, with checks in one authoritative worker spec and only relevant task
metadata. On a resumed worker session, identical large file contents are referenced
by their verified current hash; changed required files, configured skills and required handoffs
remain inline. Optional source previews can be referenced rather than copied when
needed to fit the prompt budget. Included source hashes are checked immediately
before launching Codex; changed inputs block dispatch. `cycle usage` reports measured
prompt-byte savings and unchanged-file references alongside actual CLI token counters.
See [context efficiency tests](docs/context-efficiency-testing.md).

Live handoffs require the latest eligible completed, user-verified prerequisite run from
the current design revision and a declared recipient when the owner changes. They supply
the verified summary and selected current produced files. A failed newer attempt prevents
reuse of an older success. Only correction checkpoints can restore a declared handoff
from validated merged history. Legacy runs can supply their summary from a bounded tail
of existing Codex events.

Execution rebuilds the package under the project writer lock and saves `context.json` beside
the run, with a digest recorded in run metadata. Use **Context package used for this run → Load
recorded context package** to inspect/download that snapshot. File/budget changes do not rewrite
saved run snapshots. The full supplied prompt remains available in the run panel and Codex chat.

Credential/private-key paths, binary files, generated dependency trees, symlink escapes, and
recognizable credential patterns are excluded from automatic context inclusion. These filters
are not a comprehensive secret scanner or a filesystem access boundary. Codex still has its own
configured instructions/tools and sandbox permissions. A preview is a snapshot, not a guarantee
that a human or native Codex follow-up has not changed the workspace since verification.

## Stage 3: worker agents

All task workstreams now have worker profiles: frontend, backend, database, integration, and
general. Assignments with empty owned_paths select the read-only verification profile. Workers
use the approved context, configured skills, assigned model and ownership, with focused instructions
for their domain. They return structured completion/blocked/failure reports rather than a prose-only
success message. The coordinator still dispatches one task at a time.

Each planned check has an ID. Reports are validated against the assigned identity/context and
matched to observed command/exit-code events. Workspace snapshots compare actual edits against
reported changes and owned files. Unsupported pass claims and scope violations block verification;
failed or invalid reports fail. Checks still require human review for semantic adequacy. Accepting
verification also rejects modified report artifacts or changed audited inputs/outputs. New runs
also record and check the full worker-specification and final-snapshot hashes. Older records
remain readable with their original checks; hashes detect inconsistencies rather than protect
against someone able to rewrite the run record itself. Unreadable assigned files before or
after execution block completion, and command evidence must match the exact reported command.

The workspace now displays Worker report, remaining human checks, and Load worker evidence
for command output and diffs. To try every worker type, choose **New project → Try worker test
project** and follow the [worker testing checklist](docs/worker-testing.md). Automated tests use
local fake Codex programs; real model behavior and native chat routing need your manual acceptance.

The CLI integration follows the [official structured-output Codex example](https://developers.openai.com/cookbook/examples/codex/build_iterative_repair_loops_with_codex).
Per-file ownership is post-run detection within the existing project sandbox, not a permissions
boundary. The runner leaves edits intact for review and never automatically rolls them back.

## Connect Git and publish AI changes

Open a project's **Dashboard → Git connection**. This panel is available before technical design
is complete. If the project is not a Git repository, choose **Initialize Git repository**; the
folder must be its own repository root. Create a repository on your Git hosting service, paste
its HTTPS URL or `git@host:owner/repository.git`, then choose **Connect to Git**. Existing origin
connections are reused; changing an existing origin is a terminal operation.

Authentication uses your computer's Git credential helper or SSH setup. For GitHub, sign in with
GitHub Desktop or run `gh auth login` in your terminal. Set your Git name/email there if needed.
Do not put a token/password in the repository URL or project files. Connecting stores the remote
locally; it does not create a hosted repository or validate network access. Push tests access.

1. Complete and verify the stage's tasks, then accept stage verification with your test evidence.
2. Select the stage in Git connection and choose **Preview accepted stage changes**.
3. Inspect the diff and file list. Only changed owned files from that stage are eligible. To
   narrow the list, select files and choose **Update preview for selected files**.
4. Run **Run independent review** and resolve any blocking findings. After AI approval, enter a
   commit message, confirm your file review, and choose **Commit reviewed AI changes**. This is local.
5. Inspect the AI review, commit SHA, remote and branch. Tick the permission checkbox and choose
   **Approve and push this commit**. Pushing
   publishes the commit and its existing branch history. It uses a normal push, with no force,
   pull, merge, branch switching or deployment. A rejected push needs terminal investigation.

The application performs these Git operations on behalf of the AI workflow. Worker model
processes continue to implement code without committing or pushing independently. Browser
refresh never publishes. Git writes share the project writer lock with Codex execution. Existing
staged changes block publication; resolve those in your terminal first. Only up to 64 selected
small text files (24 KiB each) can be published through this initial UI. Private paths, unreadable
files and recognizable credential content are excluded; these checks are not a full secret scan.

Previews are checked again under the writer lock before commit. Source changes since worker
execution require a rerun and verification. New design revisions, changed HEAD/branch/remote, or
new edits to committed files prevent pushing an old receipt. Commit/push metadata is stored beside
the design as `.publication.json` (under ignored plans/ by default). A failed push preserves the
local commit for retry. A failed commit may leave selected files staged; inspect your Git index.

Test with a disposable project and remote: connect it, verify/accept a stage, preview and commit,
then push. Expect only selected files in the commit and the displayed SHA on the remote branch.
Refresh before each action to confirm nothing publishes automatically. Fake-worker tests cover
stage gates, stale previews, index isolation, push failure/retry, and dashboard refresh behavior.

## Independent reviewer and permission before push

The required sequence is **AI review → local commit → your explicit permission → push**.
There is no automatic-push mode. Existing saved opt-in settings are ignored, and the former
review-and-publish API rejects combined publication requests.

1. Finish task tests and required human stage acceptance. Build a preview in Git connection.
2. Choose **Run independent review**. A separate read-only Codex turn inspects selected source,
   full diffs, requirements, stage gates and recorded command evidence. Set its model in
   **Review and publishing settings**. It returns approved, changes_requested or blocked.
3. Read findings and optionally **Load reviewer input**. A blocking finding, incomplete evidence
   or additional outstanding human checks prevents approval. Fix problems, rerun the worker
   checks and accept the stage again before a fresh review. User confirmation cannot bypass
   mandatory AI review.
4. After AI approval, confirm your file review and choose **Commit reviewed AI changes**. This
   creates only a local commit. Development branches under orchestrator/ remain recommended;
   **Create development branch** is available in settings.
5. The app shows the AI review, exact commit SHA, branch and remote, then asks permission to push.
   Tick **I give permission to push this commit to the destination shown above** and click
   **Approve and push this commit**. Leaving it unchecked or leaving the page keeps work local.

Neither AI approval, a local commit, nor stage acceptance grants push permission. Every push
request—including a retry—needs an explicit user action scoped to that commit and destination.
Refresh never calls the reviewer or publisher. There is no automatic merge or deployment.

AI approvals bind selected contents/diffs, design, latest task attempts, evidence, base HEAD,
branch and remote. A newer review supersedes the old decision, including a failed/timed-out
review. Changes invalidate approval. Commit receipts bind the required AI review, evidence and
selected tree; changed inputs or altered reviews block pushing. A permission for a different
commit, branch or remote is rejected by the Git service, even if called outside the UI.

Review inputs are limited to 256 KiB and never silently truncated. Artifacts are stored beside
the design in .reviews.json, .review-policy.json and .review-inputs/ (ignored under plans/ by
default). Older receipts without the required AI review remain readable but cannot be published
through the new gate. Inspect such commits in your terminal.

This is model review plus user permission, not a correctness guarantee or isolation from someone
who can rewrite local application state. Required tests, ordinary Git authentication, sequential
writer locking and manual merge/deployment remain. See [reviewer acceptance tests](docs/reviewer-testing.md).

## One branch per delivery stage

In **Dashboard → Execution coordinator → Delivery stage branch**, enable stage branches for the
approved design revision. Existing projects keep their previous execution behavior until this
explicit upgrade. No branches are renamed or reset automatically. The runner remains sequential;
frontend/backend/database are agent roles, not permanent branches.

Start on a clean, committed integration base (normally main). For an empty repository, create an
initial README/.gitignore commit in your terminal first. Keep generated plans, logs, environments
and credentials ignored. Enter the base branch and choose **Enable stage branches for this revision**.

For each delivery stage:

1. Select the stage and choose **Create or switch to stage branch**. Names include a project/design
   identifier and revision, followed by `stage-1-storage`, `stage-2-api`, etc. The branch starts at
   the local base. The app does not reuse an unrelated existing branch or carry dirty files across.
2. Run tasks, verify actual results and accept the stage's manual checks. All workers for this
   stage share that branch. Retrying on the same branch preserves partial work. The direct task
   runner enforces the same branch gate as the coordinator.
3. In Git connection, preview the stage, obtain AI review, and prepare the local commit. Give your
   explicit permission to push the displayed SHA/branch/remote. Only selected files are published.
4. Merge the stage branch into the base yourself, using your Git host or terminal. Use a normal
   merge or fast-forward. If merged remotely, choose **Refresh base from origin**: this explicitly
   fetches and fast-forwards the local base. Divergence stops with an error; nothing is reset.
5. Choose **Record stage merge into base**. The app checks the pushed receipt, AI review, evidence
   and approved commit's ancestry in the local base. Stage acceptance alone is insufficient.
6. Only then prepare a dependent stage. It starts from the integrated base. Even independent
   stages run one at a time and must finish their merge checkpoint before another stage starts.

Verification-only stages may produce no source changes. They still need tests, stage acceptance,
AI review and push permission; their receipt uses the existing commit instead of an empty commit.

Branch checkpoints are stored beside the design in `.stage-branches.json`, with separate revision
history. Enabling does not invent branch provenance for old runs: rerun those tasks on their stage
branch. New design revisions require explicit setup on the clean base; previous branches/history
are retained. Polling only reads state and never switches branches, fetches, merges or publishes.

This first version recognizes ancestor-preserving merges only. Squash/rebase merges replace the
reviewed SHA and cannot satisfy the merge checkpoint. Complete those workflows outside the app
or use normal merge/fast-forward for managed stages. The checkpoint validates local ancestry and
recorded evidence, not a hosting provider's branch-protection rules or the correctness of later
base edits. Parallel workers still require separate worktrees in a future increment.

See [stage branch acceptance checks](docs/stage-branch-testing.md).

## Resume previous work

On Home, choose **Resume project** for a saved project. This reads checkpoints and opens the
recommended Requirements, Technical design, Dashboard or Agent workspace page. It does not
start a model call. Existing projects can also choose **Check saved progress** after opening.

The Resume project panel shows the last completed step, current Git branch/HEAD when available,
pending task/stage, detected problems and the next explicit action. It recognizes saved intake
or architect questions, design approval, active work, interrupted attempts, task verification,
AI review, a local commit awaiting push permission and a pushed stage awaiting its merge. Source,
review/evidence or destination changes are flagged rather than treated as current acceptance.
The panel rechecks state on page reruns; **Go to recommended step** only changes navigation.

A retry starts a new worker attempt with a rebuilt context and a bounded recovery brief. The
brief includes the same task's latest attempt ID/status, earlier summary/error, historical
command/exit-code observations, scope violations and current owned-input hashes. It instructs
the worker to inspect existing partial edits and rerun all required checks. It does not replay
an old prompt or claim past tests still pass. Earlier attempts and code edits are preserved.

A worker stopped by the inactivity watchdog can be inspected and retried through the same
workflow. Its stopped status, reason and available progress evidence are retained. The
watchdog detects extended absence of observed progress, which can also occur during silent
model reasoning or a slow command; it does not diagnose the remote service's root cause.

For an interrupted worker:

1. Inspect the recorded Codex chat/processes and partial files. A live owning application,
   worker PID or process group prevents recovery and another writer.
2. When the app can identify a single unfinished worker and finds no live owner/worker/group,
   the panel offers **Recover interrupted worker**. Confirm that you inspected partial edits
   and stopped external writers, then click it. This records stopped/unverified status and
   releases only the matching project lease; it never deletes files or kills processes.
3. Explicitly retry from the agent workspace/coordinator. Expect a new attempt with recovery
   context, fresh tests and the normal verification, AI-review and push-permission gates.

New jobs save owner/process metadata; old sessions remain readable. Legacy/unreadable locks,
interrupted Git/review locks, multiple ambiguous unfinished runs, and a crash in the tiny window
before a worker PID is saved require terminal/process inspection and manual lock recovery. The
app does not delete a lock because it is old or assume an unknown process has stopped. Review
attempts without a final decision remain blocked; rerunning review is an explicit action.

This is local recovery, not a durable background supervisor. External/native writers and detached
children can escape application observation; process checks plus your confirmation complement
rather than replace that boundary. No saved push permission is restored: each push needs your
explicit approval of the displayed commit and destination. See [recovery acceptance checks](docs/recovery-testing.md).

### Conversational terminal

Open a project directly:

```sh
orchestrator chat /path/to/project --record
```

The organizer asks for the goal of a new project and restores the current cycle
of an existing project. Say `continue` to run the existing planning and approval
flow, then dispatch the approved tasks. The agent board appears after design
approval and when reopening a cycle with an approved design. It shows task IDs,
assigned agents, dependencies, state, and requested or observed model and effort.
During execution you can type `progress`, `usage`, or `pause` (pause future
dispatch after the current task).
After a blocked task requests input, use `answer TASK_ID YOUR_DECISION`, then
`retry`. Use `feedback TASK_ID DESCRIPTION` for a scoped correction.
After a Codex usage-limit interruption, wait for usage to become available and
type `resume` to retry the saved assignment.

### Public source connectivity and recovery

Workers remain in their existing restricted Codex sandboxes. When an approved
task needs evidence from a public website, the architect can declare up to three
exact HTTPS `public_source` references. The orchestrator's local Python preflight
retrieves only user-approved pages and their `robots.txt`, checks DNS and TLS,
rejects non-public addresses, redirects and blocked paths, and records bounded
visible-text observations and hashes. It never accesses login forms or follows
application links. It does not make model calls or enable worker-wide networking.

Approve and check the sources before running the task. For a previously saved
plan without source declarations, explicitly specify the task's relevant URLs:

```bash
orchestrator network approve "$SESSION" T2 --url 'https://careers.example.com/jobs/'
orchestrator network check "$SESSION" T2
orchestrator network status "$SESSION" T2
```

For new designs with declared sources, omit `--url`. Evidence is specific to the
task and design revision and expires after 24 hours. Failed or expired evidence
blocks dispatch before a model turn. Resolve the diagnostic, run `network check`
again, and use `resume` or the existing explicit retry command. The agent receives
the dated local evidence as untrusted context; it must not claim to have retrieved
the complete page independently. If the test requires complete live HTML or a
separate live browser action, that verification remains a separate explicit check.
On macOS with a missing Python certificate bundle, install/configure the trusted
system CA bundle; never disable TLS verification. Local approval/evidence files
are ignored by Git and excluded from publication.
The existing testing, review, commit and merge approval prompts still apply.
Use `next` after completing a cycle or `:save` to leave.

| Command at the `You` prompt | What it shows or opens |
| --- | --- |
| `board` | The approved design's assignments and current status. |
| `history TASK` | Saved attempts for the task, including their run IDs. |
| `chat TASK [RUN_ID]` | The recorded Codex thread when its ID is available. |
| `context TASK [RUN_ID]` | A safe prompt preview and the path to the exact saved run record. |
| `output TASK [RUN_ID]` | A bounded view of the saved worker output and evidence. |

Use the task's ID from the board in place of `TASK`. The three attempt commands
default to its latest attempt in the approved revision. Provide a run ID from
`history TASK` to inspect an earlier attempt. A thread may become available
while its task is running. If chat opening fails, the terminal gives you the
recorded thread ID, and the local context and output commands still work.
Treat recordings as private when using `--record` to inspect saved context
or output. See [terminal board testing](docs/conversational-coordinator.md#agent-board-acceptance-checks)
for the manual check of native chat opening on macOS.

Common commands use local state. Ambiguous requests while idle can use a
budgeted organizer turn, and its proposed state-changing actions require your
confirmation. Worker questions currently use the saved blocked-run report and
scoped feedback records. Tasks still run serially, and a blocked stage waits
for a decision before dispatching its next task.
