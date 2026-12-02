# frc-dev-kernel

Build, test, simulate and inspect FRC robot code from the command line, for people and agents.

It works on a WPILib robot project (Java, GradleRIO) and gives back structured results instead of an editor window. It is
season-neutral: the robot project supplies its own WPILib year, image and team number.

**Status: settling.** `doctor`, `build` and `test` exist so far. See [DESIGN.md](DESIGN.md) for the plan.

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
```

`doctor` prints a JSON report (`frc-dev/doctor@1`): the Python and Java a build would use, whether Docker is available, and
what the folder holds of a GradleRIO project. It installs and changes nothing.

`build` and `test` run the project's own Gradle wrapper and print a JSON receipt (`frc-dev/build-receipt@1`): the outcome,
compile errors with file and line, warnings, and test totals with each failing test. Set `JAVA_HOME` to the JDK the project
needs.

## Contributing

Read [AGENTS.md](AGENTS.md) before changing anything.
