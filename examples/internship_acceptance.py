"""Independent offline acceptance checks for the two internship benchmark candidates.

Run with a trusted local candidate and its explicit adapter: direct or v2. The
adapters inject the same synthetic source response; all assertions are shared.
No model calls, network requests, or candidate file edits are needed.
"""

import argparse
import hashlib
import io
import json
import sys
import unittest
from datetime import date, datetime
from email.message import Message
from pathlib import Path
from unittest.mock import patch
from wsgiref.util import setup_testing_defaults
from zoneinfo import ZoneInfo

TODAY = date(2026, 12, 6)
BOARD = "https://boards-api.greenhouse.io/v1/boards/rocketlab/jobs"


def job(number, title, location, *, deadline=None, content="", kind="Intern"):
    return {
        "id": number,
        "title": title,
        "location": {"name": location},
        "company_name": "Rocket Lab Corporation",
        "absolute_url": f"https://job-boards.greenhouse.io/rocketlab/jobs/{number}",
        "metadata": [{"name": "Employment Type", "value": kind}],
        "application_deadline": deadline,
        "content": content,
    }


def fixture():
    return {
        "jobs": [
            job(
                1,
                "Engineering Intern",
                "Auckland, NZ",
                deadline="2026-12-06",
                content="<h2>Required skills</h2><p>Python programming</p>",
            ),
            job(2, "Science Intern", "Wellington, NZ"),
            job(3, "California Intern", "California, United States"),
            job(4, "Expired Intern", "Auckland, NZ", deadline="2026-12-05"),
            job(5, "Permanent Engineer", "Auckland, NZ", kind="Regular"),
        ]
    }


class Response(io.BytesIO):
    status = 200

    def __init__(self, payload):
        super().__init__(json.dumps(payload).encode())
        self.headers = Message()
        self.headers["Content-Type"] = "application/json"

    def geturl(self):
        return BOARD


def application(module, source, adapter, payload, *, unavailable=False):
    if adapter == "direct":

        def fetch():
            if unavailable:
                raise source.SourceUnavailable
            return payload

        return module.create_app(
            source.Board(fetch=fetch),
            now=lambda: datetime.combine(TODAY, datetime.min.time(), ZoneInfo("Pacific/Auckland")),
        )

    def fetch(url, **kwargs):
        if unavailable:
            raise TimeoutError("synthetic timeout")
        if url != BOARD:
            raise AssertionError("Unexpected source URL")
        return Response(payload)

    return module.create_app(fetch=fetch, today=TODAY)


def check_suite(module, source, adapter):
    class Acceptance(unittest.TestCase):
        def request(self, payload, query="", *, unavailable=False):
            env = {}
            setup_testing_defaults(env)
            env["QUERY_STRING"] = query
            observed = []
            app = application(module, source, adapter, payload, unavailable=unavailable)
            body = b"".join(app(env, lambda status, headers: observed.append(status))).decode()
            return observed[0], body

        def test_current_nz_only(self):
            status, page = self.request(fixture())
            self.assertTrue(status.startswith("200"))
            for expected in ("Engineering Intern", "Science Intern"):
                self.assertIn(expected, page)
            for excluded in ("California Intern", "Expired Intern", "Permanent Engineer"):
                self.assertNotIn(excluded, page)

        def test_keyword_filter(self):
            _, page = self.request(fixture(), "q=Engineering")
            self.assertIn("Engineering Intern", page)
            self.assertNotIn("Science Intern", page)

        def test_original_link_and_employer(self):
            _, page = self.request(fixture())
            self.assertIn('href="https://job-boards.greenhouse.io/rocketlab/jobs/1"', page)
            self.assertIn("Rocket Lab Corporation", page)

        def test_missing_fields_are_explicit(self):
            _, page = self.request(fixture(), "q=Science")
            self.assertRegex(page.casefold(), r"not provided by (the )?source")

        def test_requirements_from_description(self):
            _, page = self.request(fixture(), "q=Engineering")
            self.assertIn("Python programming", page)

        def test_empty_board(self):
            status, page = self.request({"jobs": []})
            self.assertTrue(status.startswith("200"))
            self.assertIn("no current", page.casefold())

        def test_unavailable_board(self):
            status, page = self.request(fixture(), unavailable=True)
            self.assertTrue(status.startswith("503"))
            self.assertIn("unavailable", page.casefold())

    return unittest.defaultTestLoader.loadTestsFromTestCase(Acceptance)


def check_id(test):
    return "internship." + test.id().rsplit(".", 1)[-1].removeprefix("test_")


class ObservedResult(unittest.TextTestResult):
    """Track explicit outcomes, including interrupted or skipped checks."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.outcomes = {}

    def addSuccess(self, test):
        super().addSuccess(test)
        self.outcomes[check_id(test)] = "passed"

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self.outcomes[check_id(test)] = "failed"

    def addError(self, test, err):
        super().addError(test, err)
        self.outcomes[check_id(test)] = "error"

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        self.outcomes[check_id(test)] = "skipped"


def diagnostic_report(result, expected, candidate):
    """Send observed acceptance results to standalone TestBridge, never to a worker."""
    from testbridge.contracts import CheckResult, Observations
    from testbridge.diagnose import diagnose

    checks = [
        CheckResult(id=name, outcome=result.outcomes[name])
        for name in expected
        if name in result.outcomes
    ]
    digest = hashlib.sha256()
    for name in ("app.py", "source.py", "style.css", "templates/index.html"):
        file = candidate / name
        if file.is_file():
            digest.update(name.encode() + b"\0" + hashlib.sha256(file.read_bytes()).digest())
    return diagnose(
        Observations(
            source="execution",
            run_id="internship-acceptance",
            snapshot_digest="selected-files:" + digest.hexdigest(),
            expected_check_ids=expected,
            checks=checks,
        )
    ).model_dump(mode="json")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--adapter", choices=("direct", "v2"), required=True)
    parser.add_argument("--json", action="store_true", help="Print observed counts and suite hash")
    parser.add_argument(
        "--diagnose", action="store_true", help="Include standalone TestBridge diagnostics in JSON"
    )
    args = parser.parse_args()
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(args.candidate.resolve()))
    # An accidental external request is a test failure, not live evidence.
    with patch("socket.socket.connect", side_effect=AssertionError("Network disabled")):
        import app
        import source

        suite = check_suite(app, source, args.adapter)
        expected = [
            "internship." + test.id().rsplit(".", 1)[-1].removeprefix("test_") for test in suite
        ]
        result = unittest.TextTestRunner(verbosity=2, resultclass=ObservedResult).run(suite)
    if args.json or args.diagnose:
        diagnostics = (
            {"testbridge": diagnostic_report(result, expected, args.candidate)}
            if args.diagnose
            else {}
        )
        print(
            json.dumps(
                {
                    "suite_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                    "passed": sum(value == "passed" for value in result.outcomes.values()),
                    "failed": len(result.failures),
                    "errors": len(result.errors),
                    "skipped": len(result.skipped),
                    "unobserved": len(set(expected) - result.outcomes.keys()),
                    "failed_checks": [test.id().rsplit(".", 1)[-1] for test, _ in result.failures],
                    **diagnostics,
                },
                indent=2,
            )
        )
    return 0 if result.wasSuccessful() and set(expected) == result.outcomes.keys() else 1


if __name__ == "__main__":
    raise SystemExit(main())
