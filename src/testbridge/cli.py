"""Standalone JSON diagnostics command."""

import argparse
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
    run.add_argument(
        "--check",
        action="append",
        default=[],
        help="Map a stable check ID to a pytest node ID: ID=tests/file.py::test_name.",
    )
    args = parser.parse_args(argv)
    try:
        if args.command == "run":
            from testbridge.parser import normalize, validate_mapping
            from testbridge.runner import execute

            mapping = {}
            for item in args.check:
                key, separator, selector = item.partition("=")
                if not separator or key in mapping or selector not in args.tests:
                    raise ValueError(
                        "Each --check must map a unique ID to an explicit --test selector."
                    )
                mapping[key] = selector
            validate_mapping(mapping)
            result = normalize(execute(args.project, args.image, args.tests, args.timeout), mapping)
            print(result.model_dump_json(indent=2))
            return (
                0 if result.status == "passed" else 1 if result.status in {"failed", "error"} else 2
            )
        with args.results.open("rb") as stream:
            raw = stream.read(MAX_INPUT_BYTES + 1)
        if len(raw) > MAX_INPUT_BYTES:
            raise ValueError("Observation file exceeds 1 MiB.")
        observations = Observations.model_validate_json(raw)
        print(diagnose(observations).model_dump_json(indent=2))
    except (OSError, ValueError, ValidationError) as exc:
        print(f"TestBridge: {exc}", file=sys.stderr)
        return 2
    return 0
