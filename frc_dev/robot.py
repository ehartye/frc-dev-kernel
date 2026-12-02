"""Reach a robot: find it on the network and deploy robot code to it, through the project's own Gradle build.

GradleRIO names its tasks after the project's deploy target: `discover<target>` finds the robot, `deploy` puts the code
on it. Using those tasks keeps the library free of any robot model: the project's build knows whether it targets a
roboRIO or something newer, which addresses to try and how to deploy.

Deploying follows the guardrail: the caller confirms the project's team number, the target, team and commit are said
before anything moves, and a working tree with uncommitted changes is refused unless the caller allows it. This library
never enables or drives a robot, and never changes firmware or a robot's operating system.
"""
import json
import re
import subprocess
import sys
from pathlib import Path

from frc_dev import gradle
from frc_dev.version import generator

TASK = re.compile(r"^discover(?P<target>\S+) - ")
ATTEMPT = re.compile(r"^(?P<user>[\w.-]+) @ (?P<address>\S+): (?P<state>[^.]+)\.?$")
USING = re.compile(r"Using (?P<user>[\w.-]+) @ (?P<address>\S+) for target (?P<target>\S+)")
MISSING = re.compile(r"Target (?P<target>\S+) could not be found at any location")
TAIL = 40
FORMAT = "frc-dev/robot-receipt@1"


def _record(project, action, **requested):
    return {"format": FORMAT, "generator": generator(), "project": str(Path(project).resolve()), "action": action,
            "requested": requested}


def team_number(project):
    """The team number the project deploys to, from its WPILib preferences, or None."""
    path = Path(project) / ".wpilib" / "wpilib_preferences.json"
    try:
        number = json.loads(path.read_text(encoding="utf-8")).get("teamNumber")
    except (OSError, ValueError):
        return None
    return int(number) if isinstance(number, (int, str)) and str(number).isdigit() else None


def targets(project, env=None, timeout=300):
    """The deploy targets the project's build defines, from its discover tasks (for example ['roborio'])."""
    ran = gradle.run(project, ["tasks", "--all"], env=env, timeout=timeout)
    return sorted({match["target"] for line in ran["lines"] if (match := TASK.match(line))})


def attempts(lines):
    """Each address the deploy tool tried, with what happened: [{user, address, state, reason}]."""
    found = []
    for line in lines:
        match = ATTEMPT.match(line.strip())
        if match:
            found.append({"user": match["user"], "address": match["address"], "state": match["state"].lower(), "reason": None})
        elif found and line.strip().startswith("Reason:"):
            found[-1]["reason"] = line.strip()[len("Reason:"):].strip()
    return found


def located(lines):
    """Where the deploy tool found the target, from its 'Using ... for target ...' line, or None."""
    match = next((USING.search(line) for line in lines if USING.search(line)), None)
    return {"user": match["user"], "address": match["address"], "target": match["target"]} if match else None


def _pick(project, target, env):
    """The target to use: the one asked for, or the project's only one."""
    if target:
        return target, None
    found = targets(project, env=env)
    if len(found) == 1:
        return found[0], None
    return None, ("the project defines no deploy target (no discover task)" if not found
                  else f"the project defines several deploy targets ({', '.join(found)}); name one with --target")


def discover(project, target=None, env=None, timeout=120):
    """Find the robot with the project's own discover task; return frc-dev/robot-receipt@1."""
    record = _record(project, "discover", target=target)
    try:
        target, problem = _pick(project, target, env)
        if problem:
            return {**record, "outcome": "error", "problem": problem}
        ran = gradle.run(project, [f"discover{target}"], env=env, timeout=timeout)
    except gradle.WrapperProblem as problem:
        return {**record, "outcome": "error", "problem": str(problem)}
    lines = ran["lines"]
    found = located(lines)
    outcome = "found" if ran["exitCode"] == 0 and found else "timeout" if ran["timedOut"] else "not-found"
    return {**record, "target": target, "outcome": outcome, "found": found, "attempts": attempts(lines),
            "seconds": ran["seconds"], "verifiedOnRobot": False, "logTail": lines[-TAIL:]}


def _git(project, *args):
    try:
        done = subprocess.run(["git", "-C", str(project), *args], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.strip() if done.returncode == 0 else None


def source_state(project):
    """The commit being deployed and whether the working tree differs from it; commit None outside a git checkout."""
    commit = _git(project, "rev-parse", "HEAD")
    status = _git(project, "status", "--porcelain")
    return {"commit": commit, "uncommittedChanges": None if status is None else bool(status)}


def refusal(team, confirm, state, allow_dirty):
    """Why a deploy must not start, or None when it may."""
    if team is None:
        return "the project names no team number (.wpilib/wpilib_preferences.json)"
    if confirm != team:
        return f"--confirm {confirm} does not match the project's team number {team}"
    if not allow_dirty and state["commit"] is None:
        return "the project is not a git checkout, so the code deployed would match no commit; pass --allow-dirty to deploy anyway"
    if not allow_dirty and state["uncommittedChanges"]:
        return "the working tree has uncommitted changes, so the code deployed would match no commit; commit them, or pass --allow-dirty"
    return None


def deploy(project, confirm, allow_dirty=False, env=None, timeout=900, say=None):
    """Deploy with the project's own deploy task after the guardrail checks; return frc-dev/robot-receipt@1.

    'say' receives one plain sentence naming the target, team and commit before anything moves (default: standard error).
    """
    say = say or (lambda text: print(text, file=sys.stderr, flush=True))
    team, state = team_number(project), source_state(project)
    record = {**_record(project, "deploy", confirm=confirm, allowDirty=allow_dirty), "team": team, **state}
    why = refusal(team, confirm, state, allow_dirty)
    if why:
        return {**record, "outcome": "refused", "problem": why}
    changes = " with uncommitted changes" if state["uncommittedChanges"] else ""
    say(f"Deploying {Path(project).resolve().name} at commit {state['commit'] or 'none'}{changes} to team {team}'s robot.")
    try:
        ran = gradle.run(project, ["deploy"], env=env, timeout=timeout)
    except gradle.WrapperProblem as problem:
        return {**record, "outcome": "error", "problem": str(problem)}
    lines = ran["lines"]
    outcome = "deployed" if ran["exitCode"] == 0 else "timeout" if ran["timedOut"] else "failed"
    return {**record, "outcome": outcome, "found": located(lines), "attempts": attempts(lines),
            "missingTarget": next((m["target"] for line in lines if (m := MISSING.search(line))), None),
            "seconds": ran["seconds"], "verifiedOnRobot": False, "logTail": lines[-TAIL:]}
