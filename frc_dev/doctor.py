"""Report what a robot project needs from this machine, without installing or changing anything."""
import os
import re
import shutil
import sys
from pathlib import Path

from frc_dev import jdk
from frc_dev.version import generator

UTF8_SET = re.compile(r"""encoding\s*=?\s*\(?\s*['"]utf-?8['"]""", re.IGNORECASE)
JVM_UTF8 = re.compile(r"^\s*org\.gradle\.jvmargs\s*=.*-Dfile\.encoding=utf-?8", re.IGNORECASE | re.MULTILINE)
EXAMPLES = 5


def _text(path):
    return path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""


def source_encoding(folder, major):
    """Whether the compiler could misread the project's Java sources.

    Before JDK 18 the compiler reads sources in the system's default encoding (on Windows usually not UTF-8). A source
    with any non-ASCII character, such as an em dash in a message, then compiles into different text, and the program
    prints it garbled. Setting the encoding to UTF-8 in the build avoids this, and so does JDK 18 or newer.
    """
    root = Path(folder)
    found = []
    for path in sorted((root / "src").rglob("*.java")) if (root / "src").is_dir() else []:
        lines = path.read_bytes().split(b"\n")
        line = next((number for number, text in enumerate(lines, 1) if any(byte > 0x7F for byte in text)), None)
        if line:
            found.append(f"{path.relative_to(root).as_posix()}:{line}")
    builds = _text(root / "build.gradle") + _text(root / "build.gradle.kts")
    set_in_build = bool(UTF8_SET.search(builds)) or bool(JVM_UTF8.search(_text(root / "gradle.properties")))
    at_risk = bool(found) and not set_in_build and (major is None or major < 18)
    return {"nonAsciiJavaFiles": len(found), "examples": found[:EXAMPLES], "setInBuild": set_in_build,
            "javaMajor": major, "atRisk": at_risk}


def project(folder):
    """What the folder holds of a GradleRIO robot project."""
    root = Path(folder)
    wrapper = "gradlew.bat" if os.name == "nt" else "gradlew"
    return {
        "folder": str(root.resolve()),
        "gradleWrapper": (root / wrapper).is_file(),
        "buildFile": (root / "build.gradle").is_file(),
        "wpilibPreferences": (root / ".wpilib" / "wpilib_preferences.json").is_file(),
        "vendordeps": sorted(p.name for p in (root / "vendordeps").glob("*.json")) if (root / "vendordeps").is_dir() else [],
    }


def report(folder=".", expect_java=None, env=os.environ):
    """The full report as one dictionary, ready to print as JSON."""
    docker = shutil.which("docker")
    found_java = jdk.check(folder, env=env, expect=expect_java)
    encoding = source_encoding(folder, found_java["runtime"]["major"])
    warnings = [f"Java: {problem}" for problem in found_java["problems"]]
    if encoding["atRisk"]:
        warnings.append(f"{encoding['nonAsciiJavaFiles']} Java source file(s) contain non-ASCII text (first: "
                        f"{encoding['examples'][0]}) and nothing sets the source encoding, so before JDK 18 they compile "
                        "in the system's default encoding and the program can print garbled text. Add to build.gradle: "
                        "tasks.withType(JavaCompile).configureEach { options.encoding = 'UTF-8' }")
    return {
        "format": "frc-dev/doctor@1",
        "generator": generator(),
        "python": sys.version.split()[0],
        "java": found_java,
        "docker": {"path": docker, "version": jdk.first_line([docker, "--version"]) if docker else None},
        "project": {**project(folder), "sourceEncoding": encoding},
        "warnings": warnings,
    }
