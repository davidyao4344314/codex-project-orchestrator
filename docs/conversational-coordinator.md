# Conversational terminal coordinator

The entry point is `orchestrator chat PROJECT`. It supports one interactive terminal and one active project writer. The operator can talk to the organizer while a worker runs.

## Runtime workflow

| When | Owner | Input and decision | Output |
| --- | --- | --- | --- |
| Open the terminal | Python shell | Resolve the project and inspect its cycle. | For a new project ask “What would you like to build?” For an active cycle show the saved goal, current work and any unanswered question. |
| Describe a goal | Organizer and existing intake | Extract goal, constraints and acceptance criteria. Ask one grouped question when the answer changes scope. | Saved brief and a concise user-facing summary. |
| Brief is ready | Architect | Use the approved planning context to define stages, tasks, dependencies, owners, files and checks. | Show the proposed plan, role assignments and what the user will test. |
| User approves the displayed plan | Python controller | Bind approval to the current design revision. Re-read it before dispatch. | Schedule the first eligible task through the existing coordinator. |
| Worker runs | Worker and terminal shell | Worker owns its approved task. The shell receives typed input and local progress events independently. | User can ask for status, give feedback or answer a pending question while work continues. |
| A worker needs a decision | Organizer and scheduler | Persist a focused question identifying the affected task, options and consequence. Worker checkpoints and releases its writer lease. | Block that task and its dependents. Run another approved, ready task only if the scheduler and workspace checks permit it. |
| User answers | Python controller | Bind the answer to the pending question, task and design revision. Check whether it changes approved scope. | Resume affected work once. Route scope changes to scoped replanning and approval. |
| Feature is ready | Verifier, independent reviewer and organizer | Collect test results, changed files and review outcome. | Show a terminal testing page with exact commands and expected results. User can request a correction or approve the specific Git delivery. |
| Delivery finishes | Cycle manager | Record delivered commit, feedback and timestamps. | Ask what to improve next and resume from this history on restart. |

## Component contracts

- **Terminal shell**. Add a thin CLI entry point. One foreground component owns stdin and renders messages. Read worker events through a queue while waiting for user input. Move any nested terminal prompts behind explicit controller decisions before calling those services from chat. Current feature delivery waits in `advance_tasks()`; wrapping that function directly would freeze the conversation.
- **Organizer**. Accept the user message, compact brief, current phase, allowed actions and pending question. Return a validated proposal with an action, optional target ID and concise reply. Python resolves “show progress”, “show usage”, “pause” and straightforward answers locally. Use a budgeted model turn for ambiguous intent. Send only the compact decision context.
- **Controller**. Validate every proposal against persisted state and execute one allowed transition. Route planning to intake/design, work to `coordinator.run_next()`, corrections to cycle feedback and publication to existing Git services. Prompt directly for plan approval and approval of the reviewed Git change. Free-text interpretation alone cannot authorize publication.
- **Worker questions**. Extend the worker response schema with an optional clarification outcome. Persist a question ID, cycle, revision, task, run, question text and answer state. A worker seeking clarification yields before dependent edits. If it already changed files, record the snapshot and retain workspace ownership until reconciliation makes another dispatch safe. Resume with the answer and scoped context.
- **Persistence and recovery**. Existing cycle, design, run and publication records remain authoritative. Store conversation-only decisions alongside the checkpoint. Use stable action IDs, atomic writes and the existing project writer lock. On restart reconcile pending actions against run IDs and Git receipts before retrying. Render restored state through `recovery.inspect_project()`. Pause stops new dispatch and reports the active worker's state.

## Implementation order and gates

Each row is one independently reviewable commit. Run the named behavior check before advancing. Test model responses with fakes and Git operations in temporary local repositories.

| Commit | Implement | Acceptance check |
| --- | --- | --- |
| 1. Add chat entry and resumable goal intake | New terminal entry, project lookup, initial goal prompt, existing-cycle recovery and local status/usage commands. | New project accepts a goal. Reopening an active project shows that goal. Status and usage trigger zero model calls. |
| 2. Route conversation through planning | Typed organizer proposals, bounded model context, intake and architect adapters, revision-bound approval. | A free-form request produces a plan. A requested edit invalidates the prior approval. No worker starts before approval. |
| 3. Keep chat responsive during execution | Separate terminal input and event rendering from task dispatch. Schedule one eligible task and observe existing run records. | A delayed fake worker stays active while the user checks progress and pauses future dispatch. Duplicate completion events cannot launch a second worker. |
| 4. Add questions, answers and scoped resumption | Persist worker clarification, scheduler eligibility, answer validation, restart recovery and feedback routing. | Task A asks a question, dependent B waits, independent C progresses when safe. Restart, answer A once and verify B runs only after A passes. |
| 5. Deliver a reviewed feature through chat | Render test instructions and review evidence, invoke existing approval and Git delivery flow, then record feedback. | A failed check prevents publication. A changed diff invalidates approval. An approved local test delivery creates one commit. Restart does not repeat it. |

## End-to-end release check

Use a disposable repository and a fake notes-CLI project. Ask for add/list commands, approve the plan, ask for usage while a worker runs, answer a storage-location question, restart the terminal, and request a wording correction. Verify only the affected task reruns. Review the final test page and approve delivery to a temporary local Git remote. Record model calls, observed tokens and elapsed time by phase. Run the project's pytest and Ruff checks after integrating all five commits.

## Terminal agent board and Codex session links

The terminal shows the board after design approval and after reopening an
approved cycle. Each row uses the design's task ID and the saved assignment,
dependencies and run state. Model and effort requested by the orchestrator are
labeled separately from settings reported by Codex. While a task is running,
short status updates keep you informed while you type.

| Local command | Result |
| --- | --- |
| `board` | Refresh the board from the current approved revision and run records. |
| `history TASK` | List saved attempts and their run IDs for the task. |
| `chat TASK [RUN_ID]` | Ask the operating system to open the thread recorded for the selected attempt. |
| `context TASK [RUN_ID]` | Preview the saved orchestrator input supplied for that attempt and show the path to the exact run record. |
| `output TASK [RUN_ID]` | Inspect available worker output and evidence with bounded log reads. |

Omitting `RUN_ID` selects the latest attempt in the current approved revision.
Use a run ID listed by `history TASK` to select a specific attempt after retry
or restart. When a run resumed a Codex thread, multiple attempts can share a
thread ID while retaining their own recorded inputs and outputs. Chat opening
requires a recorded thread ID and a local app that can handle the link. If the
launcher fails, the recorded ID is available for manual lookup. Inspecting
context or output can put project data in a `--record` transcript, so keep
these recordings private. Terminal previews escape control characters and omit
lines that match the sensitive-data rules. The saved records are unchanged.

### Agent board acceptance checks

1. Start `orchestrator chat PROJECT` in a disposable test project. Approve the
   plan and type `board` twice while a worker is active. Expect one assignment
   per task, current status and no additional worker or model call.
2. If the worker returns a question, note its task ID. Use `history TASK` to
   note that attempt's run ID, answer with `answer TASK YOUR_DECISION`, and
   type `retry`. Verify that the latest attempt updates and the earlier run ID
   still selects the earlier prompt and output.
3. Save and reopen the conversational terminal. Confirm the board and attempt
   history still appear. Continue to the existing testing and Git approval
   screens. The new commands require no approval and cannot authorize a Git
   operation.
4. On a Mac with the Codex desktop app, test `chat TASK RUN_ID` for a real
   attempt with a recorded thread ID. Verify the app opens the intended worker
   conversation. If two attempts used different thread IDs, check both. Compare
   `context TASK RUN_ID` with the orchestrator input for that specific attempt.
   Automated tests use fake workers and do not open the native app.
