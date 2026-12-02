"""Run a robot project's own Gradle wrapper and capture what it prints, with a time limit."""
import os
import queue
import signal
import subprocess
import threading
import time
from pathlib import Path


class WrapperProblem(Exception):
    """The project's Gradle wrapper is missing or cannot run on this system."""


def wrapper(project):
    """The command that starts the project's wrapper on this system.

    On Linux and macOS the wrapper is a shell script. A checkout made on Windows can give it Windows line endings, which the
    shell cannot run; that is reported plainly instead of as the shell's own puzzling error.
    """
    root = Path(project)
    if os.name == "nt":
        bat = root / "gradlew.bat"
        if not bat.is_file():
            raise WrapperProblem(f"no gradlew.bat in {root}")
        return [str(bat)]
    script = root / "gradlew"
    if not script.is_file():
        raise WrapperProblem(f"no gradlew in {root}")
    if b"\r\n" in script.read_bytes()[:400]:
        raise WrapperProblem("gradlew has Windows line endings; clone with LF endings or add 'gradlew text eol=lf' to .gitattributes")
    return ["sh", str(script)]


def _read(stream, arrived):
    """Pass each printed line to the queue, then None when the stream ends."""
    for line in stream:
        arrived.put(line.rstrip("\r\n"))
    stream.close()
    arrived.put(None)


def _stop(process):
    """Stop the wrapper and everything it started, such as a simulated robot program."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True)
    else:
        try:
            os.killpg(process.pid, signal.SIGTERM)
            process.wait(timeout=10)
        except (ProcessLookupError, subprocess.TimeoutExpired):
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass


def run(project, arguments, timeout=None, env=None, on_line=None, until=None):
    """Run the wrapper with the given arguments in the project folder.

    Returns a dictionary: the command, its exit code (None if it was stopped), whether the time limit stopped it, the
    seconds it took, and every line it printed. on_line, when given, sees each line as it arrives and may return True to
    stop the run early. until, when given, is asked about twice a second, printed lines or not, and may return True to stop.
    """
    project = Path(project).resolve()  # the wrapper runs inside the project, so its path must not be relative
    command = [*wrapper(project), "--console=plain", *arguments]
    started = time.monotonic()
    lines, timed_out, stopped = [], False, False
    process = subprocess.Popen(command, cwd=project, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                               encoding="utf-8", errors="replace", start_new_session=(os.name != "nt"))
    arrived = queue.Queue()
    reader = threading.Thread(target=_read, args=(process.stdout, arrived), daemon=True)
    reader.start()
    try:
        while True:
            left = None if timeout is None else timeout - (time.monotonic() - started)
            if left is not None and left <= 0:
                timed_out = True
                break
            if until and until():
                stopped = True
                break
            try:
                line = arrived.get(timeout=0.5 if left is None else min(0.5, left))
            except queue.Empty:
                continue
            if line is None:
                break
            lines.append(line)
            if on_line and on_line(line):
                stopped = True
                break
    except BaseException:
        _stop(process)
        raise
    if timed_out or stopped:
        _stop(process)
    code = process.wait()
    reader.join(timeout=5)
    while not arrived.empty():
        line = arrived.get_nowait()
        if line is not None:
            lines.append(line)
    return {
        "command": command,
        "exitCode": None if (timed_out or stopped) else code,
        "timedOut": timed_out,
        "stoppedEarly": stopped,
        "seconds": round(time.monotonic() - started, 1),
        "lines": lines,
    }
