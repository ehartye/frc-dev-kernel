"""Read what a simulated WPILib robot program printed: start-up, crashes, loop overruns, warnings and extensions."""
import re
from collections import Counter

STARTED = "Robot program startup complete"
CRASH = re.compile(r"Unhandled exception|The robot program quit unexpectedly|Exception in thread \"main\"")
ERROR = re.compile(r"^Error at (?P<at>[^:]+(?:\([^)]*\))?): (?P<message>.+)$")
WARNING = re.compile(r"^Warning at (?P<at>[^:]+(?:\([^)]*\))?): (?P<message>.+)$")
OVERRUN = "Loop time of"
EPOCH = re.compile(r"^\s*(?P<name>[\w.$<>]+\(\)): (?P<seconds>\d+(?:\.\d+)?)s$")
EXTENSION = re.compile(r"HAL Extensions: Attempting to load: (?P<name>\S+)")
FRAME = re.compile(r"^\s+at (?P<frame>\S+)")


def outcome_failed(lines):
    """True when Gradle reported a failed build, so the simulation never got as far as starting."""
    return any(line.startswith("BUILD FAILED") for line in lines)


def started(line):
    return STARTED in line


def crashed(line):
    return bool(CRASH.search(line))


def errors(lines, frames=8):
    """Each 'Error at' report with the stack frames printed under it."""
    found = []
    for line in lines:
        match = ERROR.match(line)
        if match:
            found.append({"at": match["at"], "message": match["message"][:500], "frames": []})
        elif found and FRAME.match(line) and len(found[-1]["frames"]) < frames:
            found[-1]["frames"].append(FRAME.match(line)["frame"])
    return found


def warnings(lines, limit=20):
    """Warnings grouped by message, most frequent first, so one repeated warning does not hide the rest."""
    counted = Counter(WARNING.match(line)["message"][:300] for line in lines if WARNING.match(line))
    return [{"message": message, "count": count} for message, count in counted.most_common(limit)]


def overruns(lines):
    """How many loop overruns were reported, and the slowest time seen for each part of the loop WPILib timed."""
    count, slowest = 0, {}
    for line in lines:
        if OVERRUN in line:
            count += 1
        text = line.split("): ", 1)[-1] if line.startswith("Warning at") and "Tracer" in line else line
        match = EPOCH.match(text)
        if match:
            name, seconds = match["name"], float(match["seconds"])
            slowest[name] = max(seconds, slowest.get(name, 0.0))
    ranked = sorted(slowest.items(), key=lambda item: -item[1])
    return {"count": count, "slowestParts": [{"part": name, "seconds": seconds} for name, seconds in ranked[:8]]}


def extensions(lines):
    """The simulation extensions the robot program tried to load, by library name."""
    return sorted({match["name"] for line in lines if (match := EXTENSION.search(line))})
