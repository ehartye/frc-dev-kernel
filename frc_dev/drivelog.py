"""Summarize what a robot did, from its WPILib data log: the Driver Station modes it was in, and how far each logged
robot pose moved.

Times are seconds on the robot program's clock, as the log records them (zero is about when the program started).
A pose that jumps is counted as a reset (the program put the robot somewhere), not as driving: it moved faster than a
robot can drive, or it moved far after a quiet stretch. NetworkTables logs a value only when it changes, so a still robot
leaves no samples, and a moving robot's pose is logged many times a second.
"""
import math
from pathlib import Path

from frc_dev import wpilog
from frc_dev.version import generator

POSE_TYPE = "struct:Pose2d"
RESET_SPEED = 10.0     # meters per second; no robot drives this fast, so a faster step is a pose reset
RESET_STEP = 0.5       # meters; small steps are never counted as resets
QUIET = 0.5            # seconds; a pose not logged for this long was not moving
STILL = 0.01           # meters; a smaller change from the last counted position is not movement
SAME_MOMENT = 0.02     # seconds; Driver Station entries that change this close together changed together
STILL_ROBOT = 0.1      # meters; a robot that moved less than this while enabled stood still
POSES_SHOWN = 8
STATIONS = {1, 2, 3}


def modes(log):
    """The Driver Station mode over time, from WPILib's own DS: entries: [{"at": seconds, "mode": ...}]."""
    changes = []
    for name in ("DS:enabled", "DS:autonomous", "DS:test", "DS:estop"):
        changes += [(seconds, name, value) for seconds, value in log.values(name)]
    state = {"DS:enabled": False, "DS:autonomous": False, "DS:test": False, "DS:estop": False}
    timeline = []
    for seconds, name, value in sorted(changes, key=lambda item: item[0]):
        state[name] = bool(value)
        mode = ("estop" if state["DS:estop"] else "disabled" if not state["DS:enabled"]
                else "test" if state["DS:test"] else "auto" if state["DS:autonomous"] else "teleop")
        if timeline and seconds - timeline[-1]["at"] < SAME_MOMENT:
            timeline[-1]["mode"] = mode    # several entries change at the same moment: keep the final state
        elif not timeline or timeline[-1]["mode"] != mode:
            timeline.append({"at": seconds, "mode": mode})
    merged = []
    for step in timeline:
        if not merged or merged[-1]["mode"] != step["mode"]:
            merged.append({"at": round(step["at"], 2), "mode": step["mode"]})
    return merged


def enabled_spans(timeline, end):
    """[(start, stop)] seconds while the robot was enabled."""
    spans, since = [], None
    for step in timeline:
        on = step["mode"] in ("auto", "teleop", "test")
        if on and since is None:
            since = step["at"]
        elif not on and since is not None:
            spans.append((since, step["at"]))
            since = None
    if since is not None:
        spans.append((since, end))
    return spans


def alliance(log):
    """The alliance station the robot program saw, from the FMSInfo values it published, or None."""
    red = log.values("NT:/FMSInfo/IsRedAlliance")
    number = log.values("NT:/FMSInfo/StationNumber")
    if not red or not number or number[-1][1] not in STATIONS:
        return None
    return ("red" if red[-1][1] else "blue") + str(number[-1][1])


def pose(name, samples, spans):
    """How one logged pose moved: distance driven (resets left out), resets, and when it last moved."""
    driven = enabled_driven = 0.0
    resets, last_moved = 0, None
    anchor = samples[0][1]   # the last position counted; many tiny steps still add up
    for (t0, a), (t1, b) in zip(samples, samples[1:]):
        step = math.dist(a[:2], b[:2])
        if step > RESET_STEP and (t1 - t0 >= QUIET or step / max(t1 - t0, 1e-3) > RESET_SPEED):
            resets += 1
            anchor = b
            continue
        moved = math.dist(anchor[:2], b[:2])
        if moved < STILL:
            continue
        anchor = b
        driven += moved
        last_moved = t1
        if any(start <= t1 <= stop for start, stop in spans):
            enabled_driven += moved
    first, last = samples[0][1], samples[-1][1]
    return {"entry": name, "samples": len(samples),
            "first": [round(first[0], 2), round(first[1], 2), round(math.degrees(first[2]), 1)],
            "last": [round(last[0], 2), round(last[1], 2), round(math.degrees(last[2]), 1)],
            "meters": round(driven, 2), "metersWhileEnabled": round(enabled_driven, 2),
            "resets": resets, "lastMovedAt": None if last_moved is None else round(last_moved, 2)}


def summary(path, watch=None):
    """frc-dev drive summary of one log. 'watch' names the pose entry that is the robot; by default, the busiest one."""
    log = wpilog.Log(path)
    timeline = modes(log)
    end = max((records[-1][0] for records in log.records.values() if records), default=0.0)
    spans = enabled_spans(timeline, end)
    poses = []
    for name in dict.fromkeys(entry.name for entry in log.entries if entry.type == POSE_TYPE):
        samples = log.values(name)
        if samples:
            poses.append(pose(name, samples, spans))
    poses.sort(key=lambda item: (-item["samples"], item["entry"]))
    chosen = next((item for item in poses if item["entry"] == watch), None) if watch else (poses[0] if poses else None)
    motion = None
    if chosen:
        motion = {"entry": chosen["entry"], "metersWhileEnabled": chosen["metersWhileEnabled"],
                  "resets": chosen["resets"], "lastMovedAt": chosen["lastMovedAt"],
                  "stoodStill": chosen["metersWhileEnabled"] < STILL_ROBOT}
    return {"file": Path(path).as_posix(), "truncated": log.truncated, "endsAt": round(end, 2), "modes": timeline,
            "station": alliance(log), "poses": poses[:POSES_SHOWN], "motion": motion,
            "watched": watch, "watchedFound": None if watch is None else chosen is not None}


def newest(target):
    """The log to read: the file itself, or the newest .wpilog in a folder; None if there is none."""
    path = Path(target)
    if path.is_dir():
        return max(path.glob("*.wpilog"), key=lambda found: found.stat().st_mtime, default=None)
    return path if path.is_file() else None


def report(target, watch=None):
    """frc-dev/log-summary@1 for a data log, or a folder of them (the newest is read)."""
    record = {"format": "frc-dev/log-summary@1", "generator": generator(), "requested": {"target": str(target), "pose": watch}}
    path = newest(target)
    if path is None:
        return {**record, "outcome": "error", "problem": f"no .wpilog file at {target}"}
    try:
        return {**record, "outcome": "read", **summary(path, watch=watch)}
    except (OSError, wpilog.NotALog) as problem:
        return {**record, "outcome": "error", "problem": str(problem)}
