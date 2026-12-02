"""The doctor report: its shape, and what it finds in a project folder."""
import json
import tempfile
import unittest
from pathlib import Path

from frc_dev import cli, doctor


def invented_project(folder):
    """A made-up GradleRIO project: just the files doctor looks for."""
    root = Path(folder)
    (root / "build.gradle").write_text("plugins {}\n")
    (root / "gradlew").write_text("#!/bin/sh\n")
    (root / "gradlew.bat").write_text("@echo off\n")
    (root / ".wpilib").mkdir()
    (root / ".wpilib" / "wpilib_preferences.json").write_text("{}\n")
    (root / "vendordeps").mkdir()
    (root / "vendordeps" / "ExampleLib.json").write_text("{}\n")
    return root


class Report(unittest.TestCase):
    def test_names_its_format_and_maker(self):
        """Catches a report a reader cannot identify: no format name, or no library version in the generator block."""
        made = doctor.report(".")
        self.assertEqual(made["format"], "frc-dev/doctor@1")
        self.assertEqual(made["generator"]["name"], "frc-dev-kernel")
        self.assertTrue(made["generator"]["version"])

    def test_prints_valid_json(self):
        """Catches a doctor command whose output an agent cannot parse."""
        with tempfile.TemporaryDirectory() as folder:
            from io import StringIO
            from contextlib import redirect_stdout
            out = StringIO()
            with redirect_stdout(out):
                self.assertEqual(cli.main(["doctor", folder]), 0)
            self.assertEqual(json.loads(out.getvalue())["format"], "frc-dev/doctor@1")


class Project(unittest.TestCase):
    def test_finds_a_robot_project(self):
        """Catches a project check that misses the build file, the wrapper, the preferences or the vendor libraries."""
        with tempfile.TemporaryDirectory() as folder:
            found = doctor.project(invented_project(folder))
        self.assertTrue(found["buildFile"])
        self.assertTrue(found["gradleWrapper"])
        self.assertTrue(found["wpilibPreferences"])
        self.assertEqual(found["vendordeps"], ["ExampleLib.json"])

    def test_control_empty_folder_is_not_a_project(self):
        """Control: an empty folder must report every project file missing, so the check above can fail."""
        with tempfile.TemporaryDirectory() as folder:
            found = doctor.project(folder)
        self.assertFalse(found["buildFile"])
        self.assertFalse(found["gradleWrapper"])
        self.assertFalse(found["wpilibPreferences"])
        self.assertEqual(found["vendordeps"], [])


class Java(unittest.TestCase):
    def test_prefers_java_home(self):
        """Catches a report that names the Java on PATH when JAVA_HOME is set, which is the one Gradle uses."""
        self.assertEqual(doctor.java({"JAVA_HOME": "/nowhere"})["source"], "JAVA_HOME")

    def test_control_missing_java_home_reports_no_version(self):
        """Control: a JAVA_HOME that does not exist must give no version, not a made-up one."""
        self.assertIsNone(doctor.java({"JAVA_HOME": "/nowhere"})["version"])


if __name__ == "__main__":
    unittest.main()
