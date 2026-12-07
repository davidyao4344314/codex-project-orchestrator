# Internship finder benchmark checkpoint — 2026-12-07

This checkpoint records a repeat of the independent offline acceptance suite against
the two existing candidates and a replay of the recorded V2 prompt. It is not a new
model-driven development run. No model calls were made for these measurements.

| Metric | Regular Codex | V2 saved candidate |
| --- | ---: | ---: |
| Shared acceptance tests passed | 7/7 | 6/7 |
| TestBridge diagnostic status | passed | failed |
| Original observed token total | 1,110,608 (user-reported) | 1,302,224 |
| Original build-and-test tokens (excluding ZIP) | 970,315 (user-reported) | Not separately measured |

Both candidates used the same seven checks from `examples/internship_acceptance.py`
(SHA-256 `02b21da5df91332595c048d3dd69e51ff5445c953c6a2d28ce473b9cfa99ee4e`).
The V2 failure is `internship.requirements_from_description`: a synthetic listing
with a required skill in its description displays a missing-field marker instead.
The listing classification and application link checks passed. TestBridge identifies
description normalization and rendering as investigation targets, not confirmed root causes.

Replaying the original worker prompt with the current serializer reduced its UTF-8 size
from 29,955 to 29,077 bytes (878 bytes, 2.93%). The complete audit package is unchanged.
This is a fresh replay of the saved attempt; it does not measure a new worker's actual
token consumption or establish a reduction in model execution time.

The original V2 run remains blocked at delivery. The compact planning change has
regression coverage for a multiline requirement referenced by its original ID; its
effect on live architecture escalation is not yet measured. A new end-to-end run
and its actual model usage and approval evidence are still needed.

### Explicit-outcome recheck

After adding explicit per-test callbacks to the standalone runner, both candidates were
retested without any model calls. The suite hash is now
`2655ddf1ecd45f8a07571bb348a3bdaafb4c7244427a8cb331a2a080dee8e457`;
the seven checks and fixture inputs remain the same. All outcomes were observed:
regular Codex 7 passed, 0 failed, 0 unobserved; V2 6 passed, 1 failed, 0 unobserved.
The same description extraction failure remains. These observations do not establish
new token savings or constitute a fresh development run.
### Live development benchmark

The benchmark started from candidate commit
`888346c6986ae2f04314afe443d747495eb834fe` (empty tree
`4b825dc642cb6eb9a060e54bf8d69288fbee4904`) and reused the original internship
finder goal. It used a fresh local candidate repository without a remote and
required separate TestBridge evidence.

The first session used the original multiline goal as a single requirement. The
compact planner produced invalid agent and requirement references, and the
explicit fallback failed because it returned task IDs for requirements absent
from the brief. Those two Sol turns used 95,785 observed tokens and 113.45
seconds of model execution. A second session supplied separate requirement
arguments and used the complex route. Its reviewed design retained all seven
original listing fields and moved the independent pytest check out of the worker
assignment. The model settings and planning path differ from the saved runs.

The task-scoped preflight retrieved the two operator-approved Rocket Lab URLs.
Both returned HTTP 200 with access permitted by robots.txt. The jobs API returned
a complete collection with 544 job records. The preflight makes no claim that
all 544 records are current New Zealand internships. The first read-only worker
result omitted its command and failed validation. Its explicit retry recorded
the offline command and passed after the source receipts were reviewed.

| Metric | Explicit-scope session | All fresh attempts |
| --- | ---: | ---: |
| Wall-clock elapsed, including operator steps | 18m 34.48s | 21m 04s |
| Managed model execution | 852.74s | 966.19s |
| Managed turns with token and timing evidence | 7/7 | 9/9 |
| Cached input tokens | 777,344 | 823,680 |
| Uncached input tokens | 195,781 | 240,939 |
| Output tokens | 36,022 | 40,313 |
| Total observed tokens | 1,009,147 | 1,104,932 |

The explicit-scope session requested Astra for three architecture turns and Sol
for four worker turns, including the read-only retry. The CLI supplied usage for
every turn but did not report the resolved model name. Wall time ends at the saved
delivery prompt. It includes the time spent on validation, source checks, approvals,
local tests and TestBridge.

The candidate's offline Python suite passed 13/13. Feature delivery paused after
worker verification and instructed the operator to run TestBridge. That separate
command ran
`tests/test_web.py::WebAcceptanceTests::test_search_and_filter_rocketlab_listings`
in 1.52 seconds and passed 1/1. The TestBridge run ID was
`testbridge-1673d8b2136345159fd45233675dd8fd` and the candidate snapshot was
`sha256:c6d75b7aa6b9dde3a94db963c37b033723d7a2709b73764f5faaf7883939e620`.
Resuming delivery displayed the saved passing report and prompted for combined
stage evidence.

The shared acceptance suite ran all seven unchanged assertions using an
in-memory adapter for the candidate's HTTP handler. The adapter mapped the shared
`q` parameter to `keyword` and injected the same fixture bytes and date at the
transport boundary. Suite SHA-256 was
`2655ddf1ecd45f8a07571bb348a3bdaafb4c7244427a8cb331a2a080dee8e457`.
Five checks passed and two failed.

| Failed check | Observed result |
| --- | --- |
| `internship.requirements_from_description` | The page omitted the `Python programming` skill from the fixture description. |
| `internship.empty_board` | The handler returned HTTP 200 and an explicit empty state. The page said “no qualifying” and the assertion expected “no current”. |

Stage S1 was saved at `awaiting_stage_acceptance` because the shared acceptance
suite failed. The benchmark candidate received no stage acceptance, publication
review, commit, merge or push. Its HEAD remained the starting commit. This is an
observed delivery result for the fresh run. The different planning route and
model settings prevent an equivalent-workload token comparison with the saved
runs.
