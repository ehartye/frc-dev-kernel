# Design

This document is the plan the code follows. If the code and this document disagree, one of them has a bug.

**Current period: settling.**

## 1. The two periods

### Settling (now)

There is **no compatibility promise**. Commands, outputs and the Java test kit may change without a migration path. A
consumer that breaks fixes its use, or raises the problem here. Tests protect correctness, not sameness.

### Stable (later)

The owner declares it when the first consumer projects use the library for a full season. This section is then edited to say so.

## 2. Scope

The library lets a person or an agent work on WPILib robot code without an editor. It runs the project's own build and
simulation, reads what the robot program reports, and gives back structured results.

| Layer | Job | State |
|---|---|---|
| Doctor | Report what a robot project needs from this machine (Python, Java, Docker, the project's Gradle files). Changes nothing. | Here now |
| Build and test | Run the project's Gradle wrapper; return pass or fail, the failing tests and compile errors as data | Here now |
| Simulate | Run the project's desktop simulation headless for a set time and mode; return exceptions, loop overruns and whether git-tracked files changed | Planned |
| Inspect | Read NetworkTables from a running simulation or robot; summarize a WPILib data log | Planned (optional extras) |
| Reach a robot | Find a robot, pull its logs (read only), deploy with a confirmed team number | Planned |
| Java test kit | Base tests a robot project can extend: every autonomous routine loads, its named commands and markers are bound, the robot container builds | Planned (Gradle artifact) |

Out of scope, for good: measuring or judging a robot's mechanical design, game rules, review pages, publishing and CI policy.
Other tools own those. This library reports what the robot code did; it does not decide whether a robot is ready.

## 3. Independence

The library is season-neutral and self-standing. It holds no game, season, team or project names, and no paths from any
machine. It does not import or mention any agent plugin. A robot project uses it like any other library, and keeps
working if any tool that calls it goes away.

The robot project owns its WPILib year, its container image tag and its team number. The library reads them from the
project (for example `.wpilib/wpilib_preferences.json`) or takes them as arguments.

## 4. Outputs

Every output is JSON with a `format` name and a `generator` block (library name, version, commit). Version and commit are
information only.

| Format | Made by |
|---|---|
| `frc-dev/doctor@1` | `doctor` |
| `frc-dev/build-receipt@1` | `build`, `test` |

## 5. Build and test receipts

`build` and `test` run the project's own Gradle wrapper (`gradlew.bat` on Windows, `gradlew` elsewhere) in the project
folder, with plain console output. The receipt holds:
- `outcome`: `passed`, `failed`, `timeout` (the time limit stopped it) or `error` (no usable wrapper). The command exits with
  0, 1, 3 or 4 to match.
- `compileErrors` (file, line, message), the number of compiler `warnings`, and the last 40 printed lines.
- `tests`: totals and each failing test from the JUnit reports. Only reports written during the run count, except when Gradle
  skipped the test task because nothing changed: then the reports on disk still describe the code, and are returned with
  `fromEarlierRun: true`. `--rerun` makes Gradle run the task anyway.

A wrapper with Windows line endings cannot run on Linux; that is reported in plain words instead of the shell's error.

## 6. Module map

| Module | Job |
|---|---|
| `frc_dev/cli.py` | The command line |
| `frc_dev/version.py` | Version and commit for the `generator` block |
| `frc_dev/doctor.py` | The machine and project report |
| `frc_dev/gradle.py` | Run the project's Gradle wrapper with a time limit; stop it and everything it started |
| `frc_dev/results.py` | Read Gradle's output (outcome, task states, compile errors, warnings) and the JUnit reports |
| `frc_dev/build.py` | The build and test receipts |
