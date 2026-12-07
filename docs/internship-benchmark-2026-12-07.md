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
