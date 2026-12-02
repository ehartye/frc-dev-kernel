"""Command line: python -m frc_dev."""
import argparse
import json

from frc_dev import __version__
from frc_dev.doctor import report
from frc_dev.version import commit


def parser():
    top = argparse.ArgumentParser(prog="frc_dev", description=__doc__)
    top.add_argument("--version", action="store_true", help="print the library version and commit, then stop")
    sub = top.add_subparsers(dest="command")
    doctor = sub.add_parser("doctor", help="report what a robot project needs from this machine; changes nothing")
    doctor.add_argument("project", nargs="?", default=".", help="the robot project folder (default: here)")
    return top


def main(argv=None):
    args = parser().parse_args(argv)
    if args.version:
        print(f"frc-dev-kernel {__version__} {commit() or 'no-commit'}")
        return 0
    if args.command == "doctor":
        print(json.dumps(report(args.project), indent=2))
        return 0
    parser().print_help()
    return 2
