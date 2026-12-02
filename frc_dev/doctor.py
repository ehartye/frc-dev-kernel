"""Report what a robot project needs from this machine, without installing or changing anything."""
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from frc_dev.version import generator

UTF8_SET = re.compile(r"""encoding\s*=?\s*\(?\s*['"]utf-?8['"]""", re.IGNORECASE)
JVM_UTF8 = re.compile(r"^\s*org\.gradle\.jvmargs\s*=.*-Dfile\.encoding=utf-?8", re.IGNORECASE | re.MULTILINE)
VERSION = re.compile(r'version "(\d+)(?:\.(\d+))?')
EXAMPLES = 5


def _first_line(command):
    """The first line a tool prints about itself, or None when it is missing or fails."""
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return None
    text = (done.stdout or done.stderr).strip().splitlines()
    return text[0] if done.returncode == 0 and text else None


def java(env=os.environ):
    """The Java a Gradle build would use: JAVA_HOME's first, otherwise the one on PATH."""
    home = env.get("JAVA_HOME")
    if home:
        exe = Path(home) / "bin" / ("java.exe" if os.name == "nt" else "java")
        return {"source": "JAVA_HOME", "path": str(exe), "version": _first_line([str(exe), "-version"]) if exe.exists() else None}
    found = shutil.which("java")
    return {"source": "PATH", "path": found, "version": _first_line([found, "-version"]) if found else None}


def java_major(version_line):
    """The Java feature release from 'java -version' (17 for "17.0.16", 8 for "1.8.0"), or None."""
    match = VERSION.search(version_line or "")
    if not match:
        return None
    major = int(match[1])
    return int(match[2] or 0) if major == 1 else major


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


def report(folder="."):
    """The full report as one dictionary, ready to print as JSON."""
    docker = shutil.which("docker")
    found_java = java()
    encoding = source_encoding(folder, java_major(found_java["version"]))
    warnings = []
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
        "docker": {"path": docker, "version": _first_line([docker, "--version"]) if docker else None},
        "project": {**project(folder), "sourceEncoding": encoding},
        "warnings": warnings,
    }
