# frc-dev-kernel

Build, test, simulate and inspect FRC robot code from the command line, for people and agents.

It works on a WPILib robot project (Java, GradleRIO) and gives back structured results instead of an editor window. It is
season-neutral: the robot project supplies its own WPILib year, image and team number.

**Status: settling.** `doctor`, `build`, `test`, `sim` and `log` exist so far. See [DESIGN.md](DESIGN.md) for the plan.

## Install

Python 3.14 or newer.

```sh
pip install --upgrade git+https://github.com/ehartye/frc-dev-kernel
```

## Use

```sh
python -m frc_dev --version
python -m frc_dev doctor path/to/robot-project
python -m frc_dev build path/to/robot-project --timeout 600
python -m frc_dev test path/to/robot-project --rerun
python -m frc_dev sim path/to/robot-project --seconds 20 --mode teleop --station red2 --restore
python -m frc_dev sim path/to/robot-project --mode auto --station blue1 --restore --expect-motion
python -m frc_dev log path/to/robot-project/logs
```

`doctor` prints a JSON report (`frc-dev/doctor@1`): the Python a build would use; the JDK (its `java` and `javac`, their
versions, and the Java version the project's build file asks for, or `--expect-java N`); whether Docker is available; and
what the folder holds of a GradleRIO project. Its `warnings` name setups that build wrongly without failing, such as Java
sources with non-ASCII text compiled by a JDK older than 18 with no source encoding set. It installs and changes nothing.

`build` and `test` run the project's own Gradle wrapper and print a JSON receipt (`frc-dev/build-receipt@1`): the outcome,
compile errors with file and line, warnings, and test totals with each failing test. Set `JAVA_HOME` to the JDK the project
needs.

`sim` runs the project's desktop simulation with no window for a set time after start-up, standing in for the Driver Station
(mode and alliance) through WPILib's Driver Station simulation extension. It prints a JSON receipt (`frc-dev/sim-receipt@1`):
whether the program started, crashed or ran, its errors with stack frames, loop overruns and the slowest part of the loop,
grouped warnings, and any git-tracked files the simulation changed (`--restore` puts back the ones that were clean before).

If the robot program writes a WPILib data log (`DataLogManager.start()`, or a logging library built on it), the receipt also
says what the robot did: its Driver Station modes over time, its alliance station, and how far each logged robot pose moved
while enabled. `--expect-motion` makes a run fail as `stood-still` when the robot's pose never moved while enabled, which
catches an autonomous routine that loads but never drives. `--pose` names the pose entry to watch; by default it is the
busiest `Pose2d` in the log.

`log` summarizes a WPILib data log (a file, or the newest `.wpilog` in a folder) from a simulation or a robot, and prints
JSON (`frc-dev/log-summary@1`): the Driver Station modes, the alliance station, and how far each robot pose moved.

## Contributing

Read [AGENTS.md](AGENTS.md) before changing anything.
