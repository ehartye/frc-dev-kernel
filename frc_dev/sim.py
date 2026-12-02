"""Run a robot project's desktop simulation headless for a set time, and report what happened as data."""
import subprocess
import time
from pathlib import Path

from frc_dev import driverstation, drivelog, gradle, simlog, wpilog
from frc_dev.version import generator

TAIL = 60
DS_EXTENSION = "halsim_ds_socket"
LOG_FOLDER = "logs"   # where WPILib's DataLogManager writes during desktop simulation


def new_log(project, since):
    """The newest data log the robot program wrote during this run, or None."""
    folder = Path(project) / LOG_FOLDER
    fresh = [path for path in folder.glob("*.wpilog") if path.stat().st_mtime >= since - 1] if folder.is_dir() else []
    return max(fresh, key=lambda path: path.stat().st_mtime, default=None)


def read_log(project, since, pose):
    """The drive summary of this run's data log, or a note saying why there is none."""
    path = new_log(project, since)
    if path is None:
        return {"found": False, "note": f"no new .wpilog in {LOG_FOLDER}/; the robot program writes one when it calls "
                                         "DataLogManager.start() (or uses a logging library built on it)"}
    try:
        made = drivelog.summary(path, watch=pose)
    except (OSError, wpilog.NotALog) as problem:
        return {"found": False, "note": str(problem)}
    made["file"] = (path.relative_to(project) if path.is_relative_to(project) else path).as_posix()
    return {"found": True, **made}


def tracked_changes(project):
    """Git-tracked files that differ from the last commit, or None when the folder is not in a git checkout."""
    try:
        done = subprocess.run(["git", "-C", str(project), "status", "--porcelain=v1", "--untracked-files=no"],
                              capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    return sorted(line[3:] for line in done.stdout.splitlines() if line.strip())


def restore(project, paths):
    """Put files the simulation changed back as they were committed. Only files that were clean before the run are given."""
    if paths:
        subprocess.run(["git", "-C", str(project), "checkout", "--", *paths], capture_output=True, timeout=60)


class Watch:
    """Follows the robot program's output and decides when the run is over."""

    def __init__(self, seconds, startup_limit):
        self.seconds, self.startup_limit = seconds, startup_limit
        self.launched = time.monotonic()
        self.started_at = None
        self.crash = False

    def line(self, text):
        if self.started_at is None and simlog.started(text):
            self.started_at = time.monotonic()
        if simlog.crashed(text):
            self.crash = True
        return False

    def done(self):
        now = time.monotonic()
        if self.crash:
            return True
        if self.started_at is None:
            return now - self.launched > self.startup_limit
        return now - self.started_at >= self.seconds


def verdict(watch, ran):
    if watch.crash:
        return "crashed"
    if watch.started_at is not None:
        return "ran" if ran["stoppedEarly"] or ran["exitCode"] in (0, None) else "exited"
    if simlog.outcome_failed(ran["lines"]):
        return "build-failed"
    return "did-not-start"


def with_motion(outcome, log, expect_motion):
    """With expect_motion, a run where the watched robot pose never moved while enabled is a failure."""
    if outcome != "ran" or not expect_motion:
        return outcome
    if not log["found"]:
        return "no-data-log"
    motion = log.get("motion")
    if motion is None:
        return "no-pose"    # no Pose2d entry in the log, or not the one asked for
    return "stood-still" if motion["stoodStill"] else outcome


def receipt(project, seconds=20.0, mode="disabled", station="blue1", startup_limit=300.0, drive_station=True,
            restore_files=False, env=None, expect_motion=False, pose=None):
    """Simulate for 'seconds' after start-up in the given mode, then stop; return frc-dev/sim-receipt@1."""
    project = Path(project).resolve()
    record = {"format": "frc-dev/sim-receipt@1", "generator": generator(), "project": str(project),
              "requested": {"seconds": seconds, "mode": mode, "station": station, "driverStation": drive_station,
                            "expectMotion": expect_motion, "pose": pose}}
    began = time.time()
    before = tracked_changes(project)
    watch = Watch(seconds, startup_limit)
    stand_in = driverstation.StandIn(mode, station).start() if drive_station else None
    try:
        ran = gradle.run(project, ["simulateJava", "--no-daemon"], env=env, on_line=watch.line, until=watch.done,
                         timeout=startup_limit + seconds + 120)
    except gradle.WrapperProblem as problem:
        return {**record, "outcome": "error", "problem": str(problem)}
    finally:
        if stand_in:
            stand_in.stop()
    lines = ran["lines"]
    loaded = simlog.extensions(lines)
    after = tracked_changes(project)
    changed = None if after is None else sorted(set(after) - set(before or []))
    if restore_files and changed:
        restore(project, changed)
    log = read_log(project, began, pose)
    return {
        **record,
        "command": ran["command"],
        "outcome": with_motion(verdict(watch, ran), log, expect_motion),
        "startupSeconds": None if watch.started_at is None else round(watch.started_at - watch.launched, 1),
        "seconds": ran["seconds"],
        "extensions": loaded,
        "driverStation": {"controlled": bool(stand_in) and any(DS_EXTENSION in name for name in loaded),
                          "packetsSent": stand_in.sent if stand_in else 0},
        "errors": simlog.errors(lines),
        "loopOverruns": simlog.overruns(lines),
        "warnings": simlog.warnings(lines),
        "trackedFilesChanged": changed,
        "restored": bool(restore_files and changed),
        "dataLog": log,
        "logTail": lines[-TAIL:],
    }
