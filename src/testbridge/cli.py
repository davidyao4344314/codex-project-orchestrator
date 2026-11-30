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
    args = parser.parse_args(argv)
    try:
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
