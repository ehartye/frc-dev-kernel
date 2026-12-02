"""Run a robot project's desktop simulation headless for a set time, and report what happened as data."""
import subprocess
import threading
import time
from pathlib import Path

from frc_dev import driverstation, drivelog, gradle, nt, simlog, wpilog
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


def network_chooser(path, option, timeout):
    """Choose an option on the simulation's chooser over NetworkTables."""
    with nt.Client() as client:
        if not client.connected(timeout):
            return {"chosen": False, "problem": "could not connect to the simulation's NetworkTables"}
        return client.choose(path, option, timeout)


class Choice:
    """Once the program starts, choose an option on a SendableChooser, and only then enable the robot.

    The Driver Station stand-in starts disabled, so the robot cannot begin a routine before the choice is made.
    """

    def __init__(self, path, option, mode, stand_in, chooser=network_chooser, timeout=15.0):
        self.path, self.option, self.mode, self.stand_in = path, option, mode, stand_in
        self.chooser, self.timeout = chooser, timeout
        self.result, self.enabled_at = None, None

    def begin(self):
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        try:
            result = self.chooser(self.path, self.option, self.timeout)
        except Exception as problem:   # a failed choice is reported, never left to hang the run
            result = {"chosen": False, "problem": f"{type(problem).__name__}: {problem}"}
        if result.get("chosen"):
            if self.stand_in:
                self.stand_in.mode = self.mode
            self.enabled_at = time.monotonic()
        self.result = result

    @property
    def failed(self):
        return self.result is not None and not self.result.get("chosen")

    def report(self):
        return {"chooser": nt.chooser_path(self.path), "option": self.option, **(self.result or {"chosen": False,
                "problem": "the program never started, so nothing was chosen"})}


class Watch:
    """Follows the robot program's output and decides when the run is over."""

    def __init__(self, seconds, startup_limit, choice=None):
        self.seconds, self.startup_limit, self.choice = seconds, startup_limit, choice
        self.launched = time.monotonic()
        self.started_at = None
        self.crash = False

    def line(self, text):
        if self.started_at is None and simlog.started(text):
            self.started_at = time.monotonic()
            if self.choice:
                self.choice.begin()
        if simlog.crashed(text):
            self.crash = True
        return False

    def done(self):
        now = time.monotonic()
        if self.crash or (self.choice and self.choice.failed):
            return True
        if self.started_at is None:
            return now - self.launched > self.startup_limit
        if self.choice:   # the time asked counts from when the robot was enabled
            return self.choice.enabled_at is not None and now - self.choice.enabled_at >= self.seconds
        return now - self.started_at >= self.seconds


def verdict(watch, ran):
    if watch.crash:
        return "crashed"
    if watch.choice and watch.choice.failed:
        return "not-chosen"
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
            restore_files=False, env=None, expect_motion=False, pose=None, choose=None, chooser=None):
    """Simulate for 'seconds' after start-up in the given mode, then stop; return frc-dev/sim-receipt@1.

    'choose' is (chooser, option): pick that option on a SendableChooser before the robot is enabled, so the run uses it.
    """
    project = Path(project).resolve()
    record = {"format": "frc-dev/sim-receipt@1", "generator": generator(), "project": str(project),
              "requested": {"seconds": seconds, "mode": mode, "station": station, "driverStation": drive_station,
                            "expectMotion": expect_motion, "pose": pose, "choose": list(choose) if choose else None}}
    if choose and chooser is None:
        try:
            nt._ntcore()   # the extra is checked before anything starts
        except nt.NoExtra as problem:
            return {**record, "outcome": "error", "problem": str(problem)}
    began = time.time()
    before = tracked_changes(project)
    stand_in = driverstation.StandIn("disabled" if choose else mode, station).start() if drive_station else None
    choice = Choice(*choose, mode, stand_in, chooser=chooser or network_chooser) if choose else None
    watch = Watch(seconds, startup_limit, choice)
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
        "choice": choice.report() if choice else None,
        "logTail": lines[-TAIL:],
    }
