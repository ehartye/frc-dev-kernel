"""Build or test a robot project and report the result as data."""
import time
from pathlib import Path

from frc_dev import gradle, results
from frc_dev.version import generator

TAIL = 40


def tests_for(project, lines, started):
    """The test results that belong to this run.

    When Gradle skipped the test task because nothing changed, the last reports on disk still describe this code, so they
    are returned and marked as coming from an earlier run. Otherwise only reports written during this run count.
    """
    state = results.task_state(lines, "test")
    if state in ("up-to-date", "from-cache"):
        return {"testTask": state, "fromEarlierRun": True, **results.junit(project)}
    return {"testTask": state, "fromEarlierRun": False, **results.junit(project, since=started - 1)}


def receipt(project, task, offline=False, no_daemon=False, rerun=False, timeout=None, env=None):
    """Run one Gradle task ('build' or 'test') and return the receipt (frc-dev/build-receipt@1)."""
    arguments = [task, *(["--rerun"] if rerun else []), *(["--offline"] if offline else []),
                 *(["--no-daemon"] if no_daemon else [])]
    started = time.time()
    record = {"format": "frc-dev/build-receipt@1", "generator": generator(), "project": str(Path(project).resolve()), "task": task}
    try:
        ran = gradle.run(project, arguments, timeout=timeout, env=env)
    except gradle.WrapperProblem as problem:
        return {**record, "outcome": "error", "problem": str(problem)}
    lines = ran["lines"]
    said = results.outcome(lines)
    if ran["timedOut"]:
        verdict = "timeout"
    elif said:
        verdict = said
    else:
        verdict = "passed" if ran["exitCode"] == 0 else "failed"
    return {
        **record,
        "command": ran["command"],
        "outcome": verdict,
        "exitCode": ran["exitCode"],
        "seconds": ran["seconds"],
        "compileErrors": results.compile_errors(lines, project),
        "warnings": results.warning_count(lines),
        "tests": tests_for(project, lines, started),
        "logTail": lines[-TAIL:],
    }
