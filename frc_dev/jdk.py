"""The Java a robot project builds with: which JDK, its runtime and compiler versions, and the version the project asks for.

The project says which Java it needs in its own build file (GradleRIO projects set `sourceCompatibility` and
`targetCompatibility`; others set a toolchain `languageVersion`). The library holds no table of WPILib years: the year
and its Java version are the project's to declare.
"""
import os
import re
import shutil
import subprocess
from pathlib import Path

RUNTIME = re.compile(r'version "(\d+)(?:\.(\d+))?')
COMPILER = re.compile(r"^javac (\d+)(?:\.(\d+))?")
TOOLCHAIN = re.compile(r"languageVersion\b[^\n]*?JavaLanguageVersion\.of\(\s*['\"]?(\d+)")
COMPATIBILITY = re.compile(r"\b(source|target)Compatibility\s*=\s*(?:JavaVersion\.VERSION_(\d+)(?:_(\d+))?|['\"]?(\d+(?:\.\d+)?)['\"]?)")


def first_line(command):
    """The first line a tool prints about itself, or None when it is missing or fails."""
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return None
    text = (done.stdout or done.stderr).strip().splitlines()
    return text[0] if done.returncode == 0 and text else None


def _major(first, second):
    """Java's feature release: 17 for 17.x, and 8 for the old style 1.8."""
    major = int(first)
    return int(second or 0) if major == 1 else major


def runtime_major(line):
    """The feature release from `java -version` ("17" from 'openjdk version "17.0.16"', 8 from "1.8.0"), or None."""
    match = RUNTIME.search(line or "")
    return _major(match[1], match[2]) if match else None


def compiler_major(line):
    """The feature release from `javac -version` ("javac 17.0.16" gives 17), or None."""
    match = COMPILER.search(line or "")
    return _major(match[1], match[2]) if match else None


def _tool(env, name, which=shutil.which):
    """Where a JDK tool is: under JAVA_HOME when it is set (what Gradle uses), otherwise on PATH."""
    home = env.get("JAVA_HOME")
    if home:
        path = Path(home) / "bin" / (f"{name}.exe" if os.name == "nt" else name)
        return "JAVA_HOME", (str(path) if path.exists() else None)
    return "PATH", which(name)


def required(folder):
    """The Java major the project's build asks for, and where that came from; (None, None) when it does not say.

    A toolchain wins, because Gradle then compiles with that version; otherwise the target version, then the source one.
    """
    root = Path(folder)
    for name in ("build.gradle", "build.gradle.kts"):
        path = root / name
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        match = TOOLCHAIN.search(text)
        if match:
            return int(match[1]), f"{name}: toolchain languageVersion"
        found = {}
        for kind, named, minor, plain in COMPATIBILITY.findall(text):
            major = _major(named, minor) if named else _major(*(plain.split(".") + [None])[:2])
            found.setdefault(kind, major)
        for kind in ("target", "source"):
            if kind in found:
                return found[kind], f"{name}: {kind}Compatibility"
    return None, None


def check(folder, env=os.environ, expect=None, probe=first_line, which=shutil.which):
    """The JDK report: runtime and compiler (path, version line, major), what the project needs, and any problems."""
    source, java_path = _tool(env, "java", which)
    _, javac_path = _tool(env, "javac", which)
    runtime = probe([java_path, "-version"]) if java_path else None
    compiler = probe([javac_path, "-version"]) if javac_path else None
    need, need_from = (int(expect), "--expect-java") if expect is not None else required(folder)
    report = {"source": source,
              "runtime": {"path": java_path, "version": runtime, "major": runtime_major(runtime)},
              "compiler": {"path": javac_path, "version": compiler, "major": compiler_major(compiler)},
              "requiredMajor": need, "requiredFrom": need_from}
    report["problems"] = problems(report)
    return report


def problems(report):
    """Plain sentences for each way this JDK cannot build the project as asked."""
    runtime, compiler, need = report["runtime"]["major"], report["compiler"]["major"], report["requiredMajor"]
    where = "JAVA_HOME" if report["source"] == "JAVA_HOME" else "PATH"
    found = []
    if runtime is None:
        found.append(f"no working java found on {where}")
    if compiler is None:
        found.append(f"no working javac found on {where}: a runtime alone cannot compile the project")
    if runtime is not None and compiler is not None and runtime != compiler:
        found.append(f"java is {runtime} but javac is {compiler}: they come from different JDKs")
    if need is not None and runtime is not None and runtime != need:
        found.append(f"the project asks for Java {need} ({report['requiredFrom']}) but the JDK found is {runtime}")
    return found
