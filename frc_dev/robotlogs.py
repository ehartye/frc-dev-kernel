"""Copy data logs off a robot over SFTP, reading only, then summarize each one.

WPILib's own log download tool connects over SFTP as `lvuser` with a blank password and reads `.wpilog` files from
`/home/lvuser/logs`, or `/u/logs` when a USB drive is plugged in. Those are the defaults here; each can be changed for
another robot. Nothing on the robot is written, renamed or deleted, and no password is stored or printed.

This is the only module that imports paramiko, an optional extra: `pip install "frc-dev-kernel[robot] @ git+..."`.
"""
import socket
import stat
from pathlib import Path, PurePosixPath

from frc_dev import drivelog, wpilog
from frc_dev.version import generator

USER = "lvuser"
FOLDERS = ("/u/logs", "/home/lvuser/logs")
PORT = 22
FORMAT = "frc-dev/robot-receipt@1"


class NoExtra(Exception):
    """paramiko, the optional extra this feature needs, is not installed."""


def connect(address, user=USER, port=PORT, timeout=10):
    """An SFTP session on the robot. Tries 'none' authentication, then an empty password, as a blank account allows."""
    try:
        import paramiko
    except ImportError as missing:
        raise NoExtra("reading logs off a robot needs the optional extra: pip install \"frc-dev-kernel[robot]\"") from missing
    sock = socket.create_connection((address, port), timeout=timeout)
    transport = paramiko.Transport(sock)
    transport.connect()
    try:
        transport.auth_none(user)
    except paramiko.AuthenticationException:   # the server wants a password: the blank one
        transport.auth_password(user, "")
    return paramiko.SFTPClient.from_transport(transport), transport


def listing(sftp, folders):
    """Every .wpilog in the folders that exist: [{remote, size, modified}], newest first."""
    found = []
    for folder in folders:
        try:
            entries = sftp.listdir_attr(folder)
        except OSError:
            continue
        for entry in entries:
            if entry.filename.endswith(".wpilog") and not stat.S_ISDIR(entry.st_mode or 0):
                found.append({"remote": str(PurePosixPath(folder) / entry.filename), "size": entry.st_size,
                              "modified": entry.st_mtime})
    return sorted(found, key=lambda item: -(item["modified"] or 0))


def copy(sftp, logs, destination):
    """Copy each log into the destination folder; a file already there with the same size is kept, not copied again."""
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    copied = []
    for log in logs:
        local = destination / PurePosixPath(log["remote"]).name
        fresh = not (local.is_file() and local.stat().st_size == log["size"])
        if fresh:
            sftp.get(log["remote"], str(local))
        copied.append({**log, "local": local.as_posix(), "copied": fresh})
    return copied


def summarize(copied):
    """Each copied log's drive summary, or the problem reading it."""
    for item in copied:
        try:
            item["summary"] = drivelog.summary(item["local"])
        except (OSError, wpilog.NotALog) as problem:
            item["summary"] = {"problem": str(problem)}
    return copied


def pull(address, destination, newest=None, user=USER, folders=FOLDERS, port=PORT, session=None):
    """Copy the robot's data logs (the newest N, or all) to a local folder; return frc-dev/robot-receipt@1.

    'session' lets a caller pass an open SFTP client (used by the tests); otherwise one is opened and closed here.
    """
    record = {"format": FORMAT, "generator": generator(), "action": "pull-logs",
              "requested": {"address": address, "user": user, "folders": list(folders), "newest": newest,
                            "destination": Path(destination).as_posix()}}
    transport = None
    try:
        sftp = session
        if sftp is None:
            try:
                sftp, transport = connect(address, user=user, port=port)
            except NoExtra:
                raise
            except Exception as problem:   # network and SSH errors come in many types; all mean "could not connect"
                return {**record, "outcome": "failed", "problem": f"could not connect: {type(problem).__name__}: {problem}"}
        logs = listing(sftp, folders)
        chosen = logs[:newest] if newest else logs
        copied = summarize(copy(sftp, chosen, destination))
    except NoExtra as problem:
        return {**record, "outcome": "error", "problem": str(problem)}
    except OSError as problem:
        return {**record, "outcome": "failed", "problem": f"{type(problem).__name__}: {problem}"}
    finally:
        if transport is not None:
            transport.close()
    return {**record, "outcome": "pulled", "onRobot": len(logs), "logs": copied, "verifiedOnRobot": False}
