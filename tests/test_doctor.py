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


class SourceEncoding(unittest.TestCase):
    DASH = 'class Lifter {\n  String note = "up — down";\n}\n'

    def project_with(self, folder, java_text, build="plugins {}\n", properties=None):
        root = invented_project(folder)
        source = root / "src" / "main" / "java" / "invented" / "Lifter.java"
        source.parent.mkdir(parents=True)
        source.write_text(java_text, encoding="utf-8")
        (root / "build.gradle").write_text(build)
        if properties:
            (root / "gradle.properties").write_text(properties)
        return root

    def test_non_ascii_source_without_an_encoding(self):
        """Catches sources that JDK 17 would compile in the system's encoding, so the program prints garbled text."""
        with tempfile.TemporaryDirectory() as folder:
            found = doctor.source_encoding(self.project_with(folder, self.DASH), 17)
        self.assertTrue(found["atRisk"])
        self.assertEqual(found["examples"], ["src/main/java/invented/Lifter.java:2"])

    def test_control_safe_projects(self):
        """Control: an encoding set in the build or in Gradle's JVM, JDK 18 or newer, or plain ASCII sources are not at risk."""
        cases = [("build", {"build": "tasks.withType(JavaCompile) { options.encoding = 'UTF-8' }\n"}, 17, self.DASH),
                 ("properties", {"properties": "org.gradle.jvmargs=-Xmx2g -Dfile.encoding=UTF-8\n"}, 17, self.DASH),
                 ("newer JDK", {}, 21, self.DASH),
                 ("plain ASCII", {}, 17, "class Lifter {}\n")]
        for name, options, major, text in cases:
            with self.subTest(name), tempfile.TemporaryDirectory() as folder:
                self.assertFalse(doctor.source_encoding(self.project_with(folder, text, **options), major)["atRisk"])

    def test_java_versions(self):
        """Catches "1.8" read as Java 1, or a modern version misread, which would wrongly clear or flag the risk."""
        self.assertEqual(doctor.java_major('openjdk version "17.0.16" 2025-07-15'), 17)
        self.assertEqual(doctor.java_major('java version "1.8.0_401"'), 8)
        self.assertEqual(doctor.java_major('openjdk version "21" 2023-09-19'), 21)
        self.assertIsNone(doctor.java_major(None))

    def test_report_carries_the_check(self):
        """Catches the check computed but left out of the report an agent reads."""
        with tempfile.TemporaryDirectory() as folder:
            made = doctor.report(invented_project(folder))
        self.assertIn("sourceEncoding", made["project"])
        self.assertEqual(made["warnings"], [])   # no Java sources at all, so nothing to warn about


class Java(unittest.TestCase):
    def test_prefers_java_home(self):
        """Catches a report that names the Java on PATH when JAVA_HOME is set, which is the one Gradle uses."""
        self.assertEqual(doctor.java({"JAVA_HOME": "/nowhere"})["source"], "JAVA_HOME")

    def test_control_missing_java_home_reports_no_version(self):
        """Control: a JAVA_HOME that does not exist must give no version, not a made-up one."""
        self.assertIsNone(doctor.java({"JAVA_HOME": "/nowhere"})["version"])


if __name__ == "__main__":
    unittest.main()
