"""Report what a robot project needs from this machine, without installing or changing anything."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

from frc_dev.version import generator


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
    return {
        "format": "frc-dev/doctor@1",
        "generator": generator(),
        "python": sys.version.split()[0],
        "java": java(),
        "docker": {"path": docker, "version": _first_line([docker, "--version"]) if docker else None},
        "project": project(folder),
    }
