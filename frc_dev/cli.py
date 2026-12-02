"""Command line: python -m frc_dev."""
import argparse
import json

from frc_dev import __version__
from frc_dev.build import receipt
from frc_dev.doctor import report
from frc_dev.version import commit

EXIT = {"passed": 0, "failed": 1, "timeout": 3, "error": 4}


def parser():
    top = argparse.ArgumentParser(prog="frc_dev", description=__doc__)
    top.add_argument("--version", action="store_true", help="print the library version and commit, then stop")
    sub = top.add_subparsers(dest="command")
    doctor = sub.add_parser("doctor", help="report what a robot project needs from this machine; changes nothing")
    doctor.add_argument("project", nargs="?", default=".", help="the robot project folder (default: here)")
    for name, what in (("build", "compile and run the project's checks with its Gradle wrapper"),
                       ("test", "run the project's unit tests with its Gradle wrapper")):
        task = sub.add_parser(name, help=f"{what}; prints a JSON receipt")
        task.add_argument("project", nargs="?", default=".", help="the robot project folder (default: here)")
        task.add_argument("--offline", action="store_true", help="use only what Gradle has already downloaded")
        task.add_argument("--no-daemon", action="store_true", help="do not leave a Gradle daemon running afterwards")
        task.add_argument("--rerun", action="store_true", help="run the task even if Gradle thinks nothing changed")
        task.add_argument("--timeout", type=float, default=None, help="stop the run after this many seconds")
    return top


def main(argv=None):
    args = parser().parse_args(argv)
    if args.version:
        print(f"frc-dev-kernel {__version__} {commit() or 'no-commit'}")
        return 0
    if args.command == "doctor":
        print(json.dumps(report(args.project), indent=2))
        return 0
    if args.command in ("build", "test"):
        made = receipt(args.project, args.command, offline=args.offline, no_daemon=args.no_daemon, rerun=args.rerun,
                       timeout=args.timeout)
        print(json.dumps(made, indent=2))
        return EXIT[made["outcome"]]
    parser().print_help()
    return 2
