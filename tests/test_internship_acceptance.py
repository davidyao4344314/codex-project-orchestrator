import io
import runpy
import unittest
from pathlib import Path


def test_interrupted_acceptance_does_not_invent_passes(tmp_path):
    module = runpy.run_path(str(Path(__file__).parents[1] / "examples/internship_acceptance.py"))

    class CandidateTests(unittest.TestCase):
        def test_first(self):
            self.fail("synthetic failure")

        def test_second(self):
            pass

    suite = unittest.defaultTestLoader.loadTestsFromTestCase(CandidateTests)
    expected = [module["check_id"](test) for test in suite]
    result = unittest.TextTestRunner(
        stream=io.StringIO(), failfast=True, resultclass=module["ObservedResult"]
    ).run(suite)
    report = module["diagnostic_report"](result, expected, tmp_path)
    assert report["status"] == "failed"
    assert report["missing_check_ids"] == ["internship.second"]
    assert result.outcomes == {"internship.first": "failed"}


def test_independent_acceptance_records_explicit_success_and_skip(tmp_path):
    module = runpy.run_path(str(Path(__file__).parents[1] / "examples/internship_acceptance.py"))

    class CandidateTests(unittest.TestCase):
        def test_pass(self):
            pass

        @unittest.skip("synthetic skip")
        def test_skipped(self):
            pass

    suite = unittest.defaultTestLoader.loadTestsFromTestCase(CandidateTests)
    expected = [module["check_id"](test) for test in suite]
    result = unittest.TextTestRunner(
        stream=io.StringIO(), resultclass=module["ObservedResult"]
    ).run(suite)
    report = module["diagnostic_report"](result, expected, tmp_path)
    assert report["status"] == "incomplete"
    assert result.outcomes == {"internship.pass": "passed", "internship.skipped": "skipped"}
