"""Standalone JSON diagnostics command."""

import argparse
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

from pydantic import ValidationError

from testbridge.contracts import Observations
from testbridge.diagnose import diagnose

MAX_INPUT_BYTES = 1024 * 1024


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="testbridge")
    commands = parser.add_subparsers(dest="command", required=True)
    command = commands.add_parser("diagnose", help="Analyze supplied test observations.")
    command.add_argument("results", type=Path)
    run = commands.add_parser("run", help="Execute pytest in an isolated local Docker container.")
    run.add_argument("project", type=Path)
    run.add_argument("--image", required=True, help="Operator-approved immutable Docker image ID.")
    run.add_argument("--test", action="append", required=True, dest="tests")
    run.add_argument("--timeout", type=int, default=60)
    from testbridge.history import DEFAULT_DB

    run.add_argument("--db", type=Path, default=DEFAULT_DB)
    run.add_argument("--request-id")
    run.add_argument("--previous-run")
    run.add_argument(
        "--check",
        action="append",
        default=[],
        help="Map a stable check ID to a pytest node ID: ID=tests/file.py::test_name.",
    )
    history = commands.add_parser("history", help="List saved local executions.")
    history.add_argument("--db", type=Path, default=DEFAULT_DB)
    history.add_argument("--project", type=Path)
    history.add_argument("--limit", type=int, default=50)
    report = commands.add_parser("report", help="Retrieve a saved execution report.")
    report.add_argument("run_id")
    report.add_argument("--db", type=Path, default=DEFAULT_DB)
    compare = commands.add_parser("compare", help="Compare two saved executions.")
    compare.add_argument("baseline")
    compare.add_argument("current")
    compare.add_argument("--db", type=Path, default=DEFAULT_DB)
    args = parser.parse_args(argv)
    try:
        if args.command == "run":
            from testbridge.history import run as run_saved
            from testbridge.parser import validate_mapping

            mapping = {}
            for item in args.check:
                key, separator, selector = item.partition("=")
                if not separator or key in mapping or selector not in args.tests:
                    raise ValueError(
                        "Each --check must map a unique ID to an explicit --test selector."
                    )
                mapping[key] = selector
            validate_mapping(mapping)
            result = run_saved(
                args.db,
                args.project,
                args.image,
                args.tests,
                args.timeout,
                mapping,
                request_id=args.request_id,
                previous_run_id=args.previous_run,
            )
            print(result.model_dump_json(indent=2))
            return (
                0 if result.status == "passed" else 1 if result.status in {"failed", "error"} else 2
            )
        if args.command in {"history", "report", "compare"}:
            from testbridge.history import list_runs, report
            from testbridge.parser import ExecutionReport
            from testbridge.regression import compare

            if args.command == "history":
                value = list_runs(args.db, args.project, args.limit)
            elif args.command == "report":
                value = report(args.db, args.run_id)
                value["request"] = json.loads(value.pop("request_json"))
                if value["report"] is not None:
                    value["report"] = json.loads(value["report"])
            else:
                baseline = report(args.db, args.baseline)
                current = report(args.db, args.current)
                if baseline["project"] != current["project"]:
                    raise ValueError("Compare runs from the same project.")
                if baseline["report"] is None or current["report"] is None:
                    raise ValueError("Both runs need completed reports.")
                value = compare(
                    ExecutionReport.model_validate_json(baseline["report"]),
                    ExecutionReport.model_validate_json(current["report"]),
                )
                baseline_request = json.loads(baseline["request_json"])
                current_request = json.loads(current["request_json"])
                value["check_mapping_changed"] = (
                    baseline_request["mapping"] != current_request["mapping"]
                )
                value["timeout_changed"] = baseline_request["timeout"] != current_request["timeout"]
            print(json.dumps(value, indent=2))
            return 0
        with args.results.open("rb") as stream:
            raw = stream.read(MAX_INPUT_BYTES + 1)
        if len(raw) > MAX_INPUT_BYTES:
            raise ValueError("Observation file exceeds 1 MiB.")
        observations = Observations.model_validate_json(raw)
        print(diagnose(observations).model_dump_json(indent=2))
    except (OSError, ValueError, ValidationError, sqlite3.Error, subprocess.SubprocessError) as exc:
        print(f"TestBridge: {exc}", file=sys.stderr)
        return 2
    return 0
