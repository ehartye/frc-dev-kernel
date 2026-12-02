"""Build and test receipts: reading Gradle's output, the JUnit reports, time limits and wrapper problems."""
import os
import tempfile
import unittest
from pathlib import Path

from frc_dev import build, gradle, results
from tests import fake_project

PASSED = ["> Task :compileJava", "BUILD SUCCESSFUL in 4s", "2 actionable tasks: 2 executed"]
BROKEN = ["> Task :compileJava FAILED",
          "/work/src/main/java/invented/Lifter.java:12: error: cannot find symbol",
          "/work/src/main/java/invented/Lifter.java:30: warning: [removal] old(int) has been deprecated",
          "BUILD FAILED in 3s"]


class Reading(unittest.TestCase):
    def test_outcome_from_gradle(self):
        """Catches a receipt that ignores Gradle's own BUILD SUCCESSFUL or BUILD FAILED line."""
        self.assertEqual(results.outcome(PASSED), "passed")
        self.assertEqual(results.outcome(BROKEN), "failed")

    def test_control_no_verdict_line(self):
        """Control: output without a verdict line gives no outcome rather than a guess."""
        self.assertIsNone(results.outcome(["> Task :compileJava"]))

    def test_compile_errors_and_warnings(self):
        """Catches compile errors lost from the receipt, or warnings counted as errors."""
        found = results.compile_errors(BROKEN)
        self.assertEqual(found, [{"file": "/work/src/main/java/invented/Lifter.java", "line": 12, "message": "cannot find symbol"}])
        self.assertEqual(results.warning_count(BROKEN), 1)

    def test_control_clean_output_has_no_errors(self):
        """Control: a clean build reports no compile errors, so the check above can fail."""
        self.assertEqual(results.compile_errors(PASSED), [])


class Receipts(unittest.TestCase):
    def run_scenario(self, scenario, task="test", timeout=None):
        with tempfile.TemporaryDirectory() as folder:
            root, env = fake_project.make(folder, scenario)
            return build.receipt(root, task, timeout=timeout, env=env)

    def test_failing_tests_are_named(self):
        """Catches a test receipt that loses which test failed and why."""
        made = self.run_scenario({"lines": ["BUILD FAILED in 2s"], "report": fake_project.REPORT, "exit": 1})
        self.assertEqual(made["format"], "frc-dev/build-receipt@1")
        self.assertEqual(made["outcome"], "failed")
        self.assertEqual((made["tests"]["total"], made["tests"]["failures"], made["tests"]["skipped"]), (3, 1, 1))
        self.assertEqual(made["tests"]["failed"][0]["name"], "stopsAtLimit")
        self.assertIn("1.2", made["tests"]["failed"][0]["message"])

    def test_passing_build(self):
        """Catches a passing build reported as failed."""
        made = self.run_scenario({"lines": PASSED}, task="build")
        self.assertEqual((made["outcome"], made["exitCode"]), ("passed", 0))

    def test_old_reports_are_ignored(self):
        """Catches a run that wrote no report being credited with an earlier run's test results."""
        with tempfile.TemporaryDirectory() as folder:
            root, env = fake_project.make(folder, {"lines": PASSED})
            old = Path(root) / "build" / "test-results" / "test"
            old.mkdir(parents=True)
            (old / "TEST-old.xml").write_text(fake_project.REPORT)
            os.utime(old / "TEST-old.xml", (1_000_000, 1_000_000))
            made = build.receipt(root, "test", env=env)
        self.assertEqual(made["tests"]["reports"], 0)

    def test_up_to_date_tests_report_the_earlier_results(self):
        """Catches an up-to-date test task reported as zero tests, hiding the results that still describe the code."""
        with tempfile.TemporaryDirectory() as folder:
            root, env = fake_project.make(folder, {"lines": ["> Task :test UP-TO-DATE", *PASSED]})
            old = Path(root) / "build" / "test-results" / "test"
            old.mkdir(parents=True)
            (old / "TEST-old.xml").write_text(fake_project.REPORT)
            os.utime(old / "TEST-old.xml", (1_000_000, 1_000_000))
            made = build.receipt(root, "test", env=env)
        self.assertEqual(made["tests"]["testTask"], "up-to-date")
        self.assertTrue(made["tests"]["fromEarlierRun"])
        self.assertEqual(made["tests"]["total"], 3)

    def test_control_task_state_needs_the_task_line(self):
        """Control: a task line for another task is not read as the test task, so the check above can fail."""
        self.assertIsNone(results.task_state(["> Task :compileJava UP-TO-DATE"], "test"))
        self.assertEqual(results.task_state(["> Task :test"], "test"), "ran")

    def test_relative_project_path(self):
        """Catches a wrapper path built relative to the caller's folder but run from inside the project, which cannot be found."""
        with tempfile.TemporaryDirectory() as folder:
            root, env = fake_project.make(folder, {"lines": PASSED})
            here = os.getcwd()
            os.chdir(Path(root).parent)
            try:
                made = build.receipt(Path(root).name, "build", env=env)
            finally:
                os.chdir(here)
        self.assertEqual(made["outcome"], "passed")

    def test_time_limit_stops_a_hung_run(self):
        """Catches a run that hangs past its time limit, or a stopped run reported as passed."""
        made = self.run_scenario({"lines": ["> Task :compileJava"], "sleep": 30}, task="build", timeout=3)
        self.assertEqual(made["outcome"], "timeout")
        self.assertIsNone(made["exitCode"])
        self.assertLess(made["seconds"], 20)


class Wrapper(unittest.TestCase):
    def test_missing_wrapper_is_an_error_receipt(self):
        """Catches a crash, rather than an error receipt, when the folder has no Gradle wrapper."""
        with tempfile.TemporaryDirectory() as folder:
            made = build.receipt(folder, "build")
        self.assertEqual(made["outcome"], "error")
        self.assertIn("gradlew", made["problem"])

    @unittest.skipIf(os.name == "nt", "the shell script is only used on Linux and macOS")
    def test_windows_line_endings_are_named(self):
        """Catches the shell's puzzling 'bad interpreter' error instead of a plain line-ending message."""
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "gradlew").write_bytes(b"#!/bin/sh\r\necho hi\r\n")
            with self.assertRaises(gradle.WrapperProblem) as raised:
                gradle.wrapper(folder)
        self.assertIn("line endings", str(raised.exception))


if __name__ == "__main__":
    unittest.main()
