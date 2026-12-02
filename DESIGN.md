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
| Doctor | Report what a robot project needs from this machine (Python, Java, Docker, the project's Gradle files), and warn about setups that misbuild (Java source encoding). Changes nothing. | Here now |
| Build and test | Run the project's Gradle wrapper; return pass or fail, the failing tests and compile errors as data | Here now |
| Simulate | Run the project's desktop simulation headless for a set time and mode; return exceptions, loop overruns, whether git-tracked files changed, and what the robot did according to its data log | Here now |
| Inspect | Summarize any WPILib data log on its own (`log`) | Here now |
| Inspect live | Read NetworkTables from a running simulation or robot, and choose a routine on a SendableChooser (optional extra `nt`) | Here now |
| Reach a robot | Find a robot, pull its logs (read only), deploy with a confirmed team number | Here now, not yet verified on a robot |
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
| `frc-dev/sim-receipt@1` | `sim` |
| `frc-dev/log-summary@1` | `log` |
| `frc-dev/nt@1` | `nt` |
| `frc-dev/robot-receipt@1` | `robot discover`, `robot pull-logs`, `robot deploy` |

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

## 6. Simulation receipts

`sim` runs the project's own `simulateJava` task (without a Gradle daemon, so stopping the run stops the robot program
too). It waits for the robot program's start-up line, lets it run for the time asked, then stops everything it started.

- **Driver Station stand-in.** Unless told not to, `sim` sends the Driver Station's UDP control packet (mode and alliance
  station) to port 1110, 50 times a second. WPILib's Driver Station simulation extension (`halsim_ds_socket`) reads it; the
  project turns that extension on in its build. Packet layout, from WPILib's own parser: sequence (2 bytes), protocol version,
  control bits (test 0x01, autonomous 0x02, enabled 0x04), request (any bit in 0xF0 means a Driver Station is attached),
  station (0 to 2 red, 3 to 5 blue). No joystick data is sent. The receipt says whether the extension loaded.
- **Outcome:** `ran`, `crashed` (an unhandled exception or the program quit), `exited`, `build-failed`, `did-not-start`
  (no start-up line within the limit) or `error` (no usable wrapper). With `--expect-motion`, a run that would be `ran` is
  instead `stood-still` (the watched pose never moved while enabled), `no-data-log` or `no-pose` (motion could not be
  checked). With `--choose`, a choice that fails gives `not-chosen`. The command exits 0 for `ran`, 1 for a failure, 4 for an error and 5 for `did-not-start`.
- **What the program printed:** each `Error at` report with its stack frames; warnings grouped by message with counts; loop
  overruns with the slowest time seen for each part of the loop WPILib timed; the simulation extensions it loaded.
- **What the robot did.** WPILib's `DataLogManager` writes a data log (`.wpilog`) into `logs/` during desktop simulation.
  The newest log written during the run is read with the standard library (`wpilog.py`, WPILib's data log format 1.0; a
  half-written last record is tolerated) and summarized under `dataLog`: Driver Station modes over time (from the `DS:`
  entries), the alliance station (from the published `FMSInfo`), and for each `Pose2d` entry its first and last pose, the
  meters it moved in all and while enabled, and when it last moved. A jump is a reset, not driving: faster than 10 m/s, or
  over 0.5 m after the pose was not logged for 0.5 s (NetworkTables logs only changes, so a still robot leaves no samples).
  `motion` is the watched pose: `--pose`, or the entry with the most samples. Without a data log the receipt says why.
- **Tracked files.** Some robot programs write into the project while simulating. The receipt lists git-tracked files that
  changed during the run. `--restore` puts them back, but only files that were clean before the run, so a person's own
  edits are never thrown away.

- **Choosing a routine.** `--choose CHOOSER=OPTION` holds the Driver Station stand-in disabled, waits for the program's
  start-up line, then acts as a dashboard over NetworkTables: it reads the chooser's `options`, refuses an option that is
  not offered, publishes the option to `selected` and waits until `active` says it (WPILib's `SendableChooser` topics,
  2026.2.1). Only then does the stand-in switch to the mode asked, and the time asked counts from that moment. A failed
  choice stops the run as `not-chosen` (exit 1) with the robot never enabled. The receipt's `choice` holds the chooser,
  the option, the options offered and what `active` said. Needs the optional extra `nt` (pyntcore); only
  `frc_dev/nt.py` imports it.

## 6a. Log summaries

`log` reads one data log, or the newest `.wpilog` in a folder, and prints the same summary `sim` puts under `dataLog`
(section 6), with `outcome` `read`, or `error` and a `problem` when there is no readable log (exit 4). It reads logs from a
simulation or copied off a robot alike. `--pose` names the pose entry to watch.

## 6b. Doctor warnings

`doctor` adds `warnings`, plain sentences about setups that cannot build the project as asked, or build it wrongly without
failing.

**The JDK.** `java` and `javac` are found under `JAVA_HOME` when it is set (what Gradle uses), otherwise on `PATH`, and each
reports its version line and major version. The project's required major comes from its own build file: a toolchain
`languageVersion` first, then `targetCompatibility`, then `sourceCompatibility`; `--expect-java N` gives it when the build
says nothing. The library holds no table of WPILib years. A warning names a missing `java` or `javac`, a `java` and
`javac` from different JDKs, or a major other than the project asks for.

**Source encoding.** `project.sourceEncoding`. Before JDK 18 the Java compiler reads sources in the system's default encoding (on Windows,
windows-1252), so a source with any non-ASCII character compiles into different text and the program prints it garbled.
The project is at risk when its Java sources contain non-ASCII text, nothing sets UTF-8 (the build's `encoding`, or
`-Dfile.encoding=UTF-8` in `org.gradle.jvmargs`), and the Java found is older than 18 or unknown.

## 6c. Reach a robot

Built and tested against stand-ins (a replaying Gradle wrapper and an SFTP stand-in); **not yet verified on a robot**, and
every robot receipt says so with `verifiedOnRobot: false`.

- **Find.** GradleRIO names its tasks after the project's deploy target: `discover<target>` finds the robot. The library
  reads the targets from `gradlew tasks --all` and runs that task, so it holds no robot model, addresses or years: the
  project's build knows them. The receipt lists every address tried with its state and reason, and the address used
  (`Using <user> @ <address> for target <target>`, the deploy tool's own wording). Outcome `found`, `not-found`,
  `timeout` or `error`.
- **Copy logs.** Over SFTP, as WPILib's log download tool does: account `lvuser` with a blank password, folders `/u/logs`
  (a USB drive) and `/home/lvuser/logs`; each can be changed. Only listing and reading happen on the robot. A log already
  copied with the same size is not copied again. Each copy is summarized as `log` does. This feature alone needs the
  optional extra `robot` (paramiko), and only `frc_dev/robotlogs.py` imports it. Outcome `pulled`, `failed` or `error`.
- **Deploy.** Runs the project's own `deploy` task. Before it starts: `--confirm` must equal the project's team number
  (`.wpilib/wpilib_preferences.json`); the project must be a git checkout with no uncommitted changes, unless
  `--allow-dirty`, which the receipt records; then one sentence names the project, commit and team before anything moves.
  Outcome `deployed`, `refused` (nothing ran), `failed`, `timeout` or `error`.

The command exits 0 for `found`, `deployed` and `pulled`, 1 for `not-found` and `failed`, 2 for `refused`, 3 for
`timeout` and 4 for `error`.

## 7. Module map

| Module | Job |
|---|---|
| `frc_dev/cli.py` | The command line |
| `frc_dev/version.py` | Version and commit for the `generator` block |
| `frc_dev/doctor.py` | The machine and project report |
| `frc_dev/jdk.py` | The JDK: java and javac, their versions, and the version the project asks for |
| `frc_dev/nt.py` | Read NetworkTables, and choose on a SendableChooser (optional extra `nt`) |
| `frc_dev/robot.py` | Find a robot and deploy to it through the project's own GradleRIO tasks |
| `frc_dev/robotlogs.py` | Copy data logs off a robot over SFTP (optional extra `robot`) |
| `frc_dev/gradle.py` | Run the project's Gradle wrapper with a time limit; stop it and everything it started |
| `frc_dev/results.py` | Read Gradle's output (outcome, task states, compile errors, warnings) and the JUnit reports |
| `frc_dev/build.py` | The build and test receipts |
| `frc_dev/driverstation.py` | The Driver Station stand-in |
| `frc_dev/simlog.py` | Read a simulated robot program's output |
| `frc_dev/wpilog.py` | Read a WPILib data log with the standard library |
| `frc_dev/drivelog.py` | Summarize Driver Station modes and robot motion from a data log |
| `frc_dev/sim.py` | The simulation receipt, stopping rules and tracked-file guard |
