"""The JDK check: finding java and javac, reading their versions, and what the project's build asks for."""
import os
import tempfile
import unittest
from pathlib import Path

from frc_dev import jdk

RUNTIME_17 = 'openjdk version "17.0.16" 2025-07-15'
COMPILER_17 = "javac 17.0.16"


def fake_jdk(folder, tools=("java", "javac")):
    """A JAVA_HOME folder holding empty stand-ins for the named tools; the probe answers for them."""
    bin_folder = Path(folder) / "jdk" / "bin"
    bin_folder.mkdir(parents=True)
    for tool in tools:
        (bin_folder / (f"{tool}.exe" if os.name == "nt" else tool)).write_text("")
    return {"JAVA_HOME": str(Path(folder) / "jdk")}


def answers(runtime=RUNTIME_17, compiler=COMPILER_17):
    """A probe standing in for running the tools: the version line each prints."""
    def probe(command):
        return compiler if Path(command[0]).stem == "javac" else runtime
    return probe


def project(folder, build):
    root = Path(folder) / "robot"
    root.mkdir()
    (root / "build.gradle").write_text(build)
    return root


class Versions(unittest.TestCase):
    def test_version_lines(self):
        """Catches "1.8" read as Java 1, or a javac line misread, which would wrongly pass or fail a JDK."""
        self.assertEqual(jdk.runtime_major(RUNTIME_17), 17)
        self.assertEqual(jdk.runtime_major('java version "1.8.0_401"'), 8)
        self.assertEqual(jdk.runtime_major('openjdk version "21" 2023-09-19'), 21)
        self.assertEqual(jdk.compiler_major(COMPILER_17), 17)
        self.assertEqual(jdk.compiler_major("javac 1.8.0_401"), 8)
        self.assertIsNone(jdk.compiler_major(None))

    def test_what_the_build_asks_for(self):
        """Catches the project's Java version missed or misread in the ways build files write it."""
        cases = {"java { sourceCompatibility = JavaVersion.VERSION_17\n targetCompatibility = JavaVersion.VERSION_17 }": (17, "targetCompatibility"),
                 "sourceCompatibility = '11'": (11, "sourceCompatibility"),
                 "sourceCompatibility = JavaVersion.VERSION_1_8": (8, "sourceCompatibility"),
                 "java { toolchain { languageVersion = JavaLanguageVersion.of(25) } }\nsourceCompatibility = 17": (25, "toolchain"),
                 "java.toolchain.languageVersion.set(JavaLanguageVersion.of(21))": (21, "toolchain")}
        for build, (major, origin) in cases.items():
            with self.subTest(build), tempfile.TemporaryDirectory() as folder:
                need, source = jdk.required(project(folder, build))
                self.assertEqual(need, major)
                self.assertIn(origin, source)

    def test_control_a_build_that_does_not_say(self):
        """Control: a build that names no Java version gives no requirement, not a guessed one."""
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(jdk.required(project(folder, "plugins {}\n")), (None, None))


class Check(unittest.TestCase):
    def run_check(self, build="sourceCompatibility = JavaVersion.VERSION_17\n", tools=("java", "javac"), expect=None, **probe):
        with tempfile.TemporaryDirectory() as folder:
            env = fake_jdk(folder, tools)
            return jdk.check(project(folder, build), env=env, expect=expect, probe=answers(**probe))

    def test_a_matching_jdk(self):
        """Control: the JDK the project asks for, with its compiler, has no problems."""
        made = self.run_check()
        self.assertEqual((made["runtime"]["major"], made["compiler"]["major"], made["requiredMajor"]), (17, 17, 17))
        self.assertEqual(made["problems"], [])

    def test_no_compiler(self):
        """Catches a runtime-only Java (a JRE) passed as able to build the project."""
        made = self.run_check(tools=("java",))
        self.assertIsNone(made["compiler"]["path"])
        self.assertTrue(any("javac" in problem for problem in made["problems"]))

    def test_wrong_major_for_the_project(self):
        """Catches a JDK of another version than the project asks for, such as 21 for a Java 17 robot."""
        made = self.run_check(runtime='openjdk version "21.0.5" 2024-10-15', compiler="javac 21.0.5")
        self.assertTrue(any("asks for Java 17" in problem for problem in made["problems"]))

    def test_runtime_and_compiler_disagree(self):
        """Catches java and javac from two different JDKs, which builds with one and runs with the other."""
        made = self.run_check(compiler="javac 21.0.5")
        self.assertTrue(any("different JDKs" in problem for problem in made["problems"]))

    def test_expect_java_overrides(self):
        """Catches --expect-java ignored when the build file says nothing."""
        made = self.run_check(build="plugins {}\n", expect=21)
        self.assertEqual((made["requiredMajor"], made["requiredFrom"]), (21, "--expect-java"))
        self.assertTrue(any("asks for Java 21" in problem for problem in made["problems"]))

    def test_missing_java_home(self):
        """Catches a JAVA_HOME that does not exist reported as a working Java."""
        made = jdk.check(".", env={"JAVA_HOME": "/nowhere"}, probe=answers())
        self.assertEqual(made["source"], "JAVA_HOME")
        self.assertIsNone(made["runtime"]["path"])
        self.assertTrue(any("no working java" in problem for problem in made["problems"]))

    def test_path_when_no_java_home(self):
        """Catches the PATH Java ignored when JAVA_HOME is not set."""
        found = {"java": "/opt/jdk/bin/java", "javac": "/opt/jdk/bin/javac"}
        made = jdk.check(".", env={}, probe=answers(), which=found.get)
        self.assertEqual((made["source"], made["compiler"]["path"]), ("PATH", "/opt/jdk/bin/javac"))


if __name__ == "__main__":
    unittest.main()
