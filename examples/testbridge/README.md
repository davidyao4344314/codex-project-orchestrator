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

Actual isolated test execution and storage are later milestones.
