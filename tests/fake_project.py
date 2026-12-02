"""An invented robot project whose Gradle wrapper is a stand-in that replays a scenario.

The stand-in prints the scenario's lines, writes its JUnit report, waits if asked, and exits with its code. It lets the
tests run the real wrapper-calling code without Gradle, Java or a network.
"""
import json
import os
import stat
import sys
from pathlib import Path

STAND_IN = r'''
import json, sys, time
from pathlib import Path
here = Path(__file__).resolve().parent
scenario = json.loads((here / "scenario.json").read_text())
for name, text in scenario.get("write", {}).items():
    (here / name).write_text(text)
for name, hexed in scenario.get("write_bytes", {}).items():
    (here / name).parent.mkdir(parents=True, exist_ok=True)
    (here / name).write_bytes(bytes.fromhex(hexed))
for line in scenario.get("lines", []):
    print(line, flush=True)
if scenario.get("report"):
    folder = here / "build" / "test-results" / "test"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "TEST-invented.xml").write_text(scenario["report"])
time.sleep(scenario.get("sleep", 0))
sys.exit(scenario.get("exit", 0))
'''


def make(folder, scenario):
    """Write the project, its stand-in wrapper and the scenario; return the folder and the environment to run it in."""
    root = Path(folder)
    (root / "stand_in.py").write_text(STAND_IN)
    (root / "scenario.json").write_text(json.dumps(scenario))
    (root / "build.gradle").write_text("plugins {}\n")
    (root / "gradlew.bat").write_text('@"%FAKE_PYTHON%" "%~dp0stand_in.py" %*\r\n')
    script = root / "gradlew"
    script.write_bytes(b'#!/bin/sh\nexec "$FAKE_PYTHON" "$(dirname "$0")/stand_in.py" "$@"\n')
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    return root, {**os.environ, "FAKE_PYTHON": sys.executable}


REPORT = """<testsuite name="invented.LifterTest" tests="3" skipped="1" failures="1" errors="0">
  <testcase classname="invented.LifterTest" name="liftsToTop"/>
  <testcase classname="invented.LifterTest" name="stopsAtLimit"><failure message="expected: 1.0 but was: 1.2"/></testcase>
  <testcase classname="invented.LifterTest" name="later"><skipped/></testcase>
</testsuite>
"""
