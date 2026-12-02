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
| Build and test | Run the project's Gradle wrapper; return pass or fail, the failing tests and compile errors as data | Planned |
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

## 5. Module map

| Module | Job |
|---|---|
| `frc_dev/cli.py` | The command line |
| `frc_dev/version.py` | Version and commit for the `generator` block |
| `frc_dev/doctor.py` | The machine and project report |
