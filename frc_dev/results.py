"""Read what a Gradle build printed and the JUnit reports it wrote."""
import re
import xml.etree.ElementTree as ET
from pathlib import Path

COMPILE_ERROR = re.compile(r"^(?P<file>.+\.java):(?P<line>\d+): error: (?P<message>.+)$")
WARNING = re.compile(r"^.+\.java:\d+: warning: ")


def outcome(lines):
    """'passed' or 'failed' from Gradle's own last word, or None when it never said."""
    for line in reversed(lines):
        if line.startswith("BUILD SUCCESSFUL"):
            return "passed"
        if line.startswith("BUILD FAILED"):
            return "failed"
    return None


def task_state(lines, task="test"):
    """What Gradle did with one task: 'ran', 'up-to-date', 'from-cache', 'no-source', 'skipped', or None if it never appeared."""
    states = {"UP-TO-DATE": "up-to-date", "FROM-CACHE": "from-cache", "NO-SOURCE": "no-source", "SKIPPED": "skipped"}
    for line in lines:
        words = line.strip().split()
        if words[:2] == [">", "Task"] and len(words) >= 3 and words[2].rsplit(":", 1)[-1] == task:
            return states.get(words[3], "ran") if len(words) > 3 else "ran"
    return None


def compile_errors(lines, project=None):
    """Each Java compile error as file, line and message. Files are made relative to the project when they are inside it."""
    found = []
    for line in lines:
        match = COMPILE_ERROR.match(line.strip())
        if match:
            file = match["file"]
            if project:
                try:
                    file = Path(file).resolve().relative_to(Path(project).resolve()).as_posix()
                except ValueError:
                    pass
            found.append({"file": file, "line": int(match["line"]), "message": match["message"]})
    return found


def warning_count(lines):
    """How many Java compiler warnings the build printed."""
    return sum(1 for line in lines if WARNING.match(line.strip()))


def junit(project, since=0.0):
    """Totals and failures from the JUnit XML reports written at or after 'since' (a file time).

    Older reports are left out, so a run that wrote none does not show an earlier run's results.
    """
    totals = {"total": 0, "failures": 0, "errors": 0, "skipped": 0, "failed": [], "reports": 0}
    folder = Path(project) / "build" / "test-results"
    for report in sorted(folder.rglob("TEST-*.xml")) if folder.is_dir() else []:
        if report.stat().st_mtime < since:
            continue
        suite = ET.parse(report).getroot()
        totals["reports"] += 1
        for key, attribute in (("total", "tests"), ("failures", "failures"), ("errors", "errors"), ("skipped", "skipped")):
            totals[key] += int(suite.get(attribute, 0))
        for case in suite.iter("testcase"):
            problem = case.find("failure")
            if problem is None:
                problem = case.find("error")
            if problem is not None:
                totals["failed"].append({"class": case.get("classname"), "name": case.get("name"),
                                         "message": (problem.get("message") or "").strip()[:500]})
    return totals
