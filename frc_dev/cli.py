"""Command line: python -m frc_dev."""
import argparse
import json

from frc_dev import __version__, drivelog, driverstation, nt, robot, robotlogs
from frc_dev.build import receipt
from frc_dev.doctor import report
from frc_dev.sim import receipt as simulate
from frc_dev.version import commit

EXIT = {"passed": 0, "failed": 1, "timeout": 3, "error": 4}
ROBOT_EXIT = {"found": 0, "deployed": 0, "pulled": 0, "not-found": 1, "failed": 1, "refused": 2, "timeout": 3, "error": 4}
SIM_EXIT = {"ran": 0, "crashed": 1, "exited": 1, "build-failed": 1, "stood-still": 1, "not-chosen": 1, "no-data-log": 1, "no-pose": 1, "error": 4,
            "did-not-start": 5}


def parser():
    top = argparse.ArgumentParser(prog="frc_dev", description=__doc__)
    top.add_argument("--version", action="store_true", help="print the library version and commit, then stop")
    sub = top.add_subparsers(dest="command")
    doctor = sub.add_parser("doctor", help="report what a robot project needs from this machine; changes nothing")
    doctor.add_argument("project", nargs="?", default=".", help="the robot project folder (default: here)")
    doctor.add_argument("--expect-java", type=int, default=None,
                        help="the Java major the project needs, when its build file does not say")
    for name, what in (("build", "compile and run the project's checks with its Gradle wrapper"),
                       ("test", "run the project's unit tests with its Gradle wrapper")):
        task = sub.add_parser(name, help=f"{what}; prints a JSON receipt")
        task.add_argument("project", nargs="?", default=".", help="the robot project folder (default: here)")
        task.add_argument("--offline", action="store_true", help="use only what Gradle has already downloaded")
        task.add_argument("--no-daemon", action="store_true", help="do not leave a Gradle daemon running afterwards")
        task.add_argument("--rerun", action="store_true", help="run the task even if Gradle thinks nothing changed")
        task.add_argument("--timeout", type=float, default=None, help="stop the run after this many seconds")
    sim = sub.add_parser("sim", help="run the desktop simulation headless for a set time; prints a JSON receipt")
    sim.add_argument("project", nargs="?", default=".", help="the robot project folder (default: here)")
    sim.add_argument("--seconds", type=float, default=20.0, help="how long to run after the robot program starts (default 20)")
    sim.add_argument("--mode", choices=sorted(driverstation.MODES), default="disabled", help="robot mode (default disabled)")
    sim.add_argument("--station", choices=sorted(driverstation.STATIONS), default="blue1", help="alliance station (default blue1)")
    sim.add_argument("--startup-limit", type=float, default=300.0, help="give up if the program has not started after this many seconds")
    sim.add_argument("--no-driver-station", action="store_true", help="do not stand in for the Driver Station")
    sim.add_argument("--restore", action="store_true", help="put back git-tracked files the simulation changed (only files clean before)")
    sim.add_argument("--expect-motion", action="store_true",
                     help="fail (stood-still) if the robot's logged pose never moved while enabled")
    sim.add_argument("--choose", default=None, metavar="CHOOSER=OPTION",
                     help="pick OPTION on a SendableChooser (a SmartDashboard key or a full path) before enabling")
    sim.add_argument("--pose", default=None, help="the data-log entry holding the robot's pose (default: the busiest Pose2d)")
    robot = sub.add_parser("robot", help="find a robot, copy its logs, or deploy to it (deploying needs --confirm TEAM)")
    acts = robot.add_subparsers(dest="action", required=True)
    find = acts.add_parser("discover", help="find the robot with the project's own discover task; prints JSON")
    find.add_argument("project", nargs="?", default=".", help="the robot project folder (default: here)")
    find.add_argument("--target", default=None, help="the deploy target to find, when the project has several")
    put = acts.add_parser("deploy", help="deploy the project's code after the guardrail checks; prints JSON")
    put.add_argument("project", nargs="?", default=".", help="the robot project folder (default: here)")
    put.add_argument("--confirm", type=int, required=True, help="the project's team number, to confirm the deploy")
    put.add_argument("--allow-dirty", action="store_true", help="deploy even with uncommitted changes (recorded)")
    logs = acts.add_parser("pull-logs", help="copy data logs off the robot over SFTP, reading only; prints JSON")
    logs.add_argument("address", help="the robot's address, as robot discover found it")
    logs.add_argument("--to", required=True, help="the local folder to copy the logs into")
    logs.add_argument("--newest", type=int, default=None, help="copy only the newest N logs")
    logs.add_argument("--user", default=robotlogs.USER, help=f"the robot account (default {robotlogs.USER})")
    logs.add_argument("--folder", action="append", default=None,
                      help=f"a folder on the robot to read (repeatable; default {' and '.join(robotlogs.FOLDERS)})")
    tables = sub.add_parser("nt", help="read NetworkTables from a running simulation or robot; prints JSON")
    tables.add_argument("--address", default=nt.ADDRESS, help=f"the server (default {nt.ADDRESS}, a desktop simulation)")
    tables.add_argument("--prefix", default="/", help="read only topics under this prefix (default: all)")
    tables.add_argument("--timeout", type=float, default=10.0, help="seconds to wait for the connection (default 10)")
    log = sub.add_parser("log", help="summarize a WPILib data log: modes, alliance, and how far the robot moved; prints JSON")
    log.add_argument("target", help="a .wpilog file, or a folder (the newest .wpilog in it is read)")
    log.add_argument("--pose", default=None, help="the entry holding the robot's pose (default: the busiest Pose2d)")
    return top


def main(argv=None):
    args = parser().parse_args(argv)
    if args.version:
        print(f"frc-dev-kernel {__version__} {commit() or 'no-commit'}")
        return 0
    if args.command == "doctor":
        print(json.dumps(report(args.project, expect_java=args.expect_java), indent=2))
        return 0
    if args.command in ("build", "test"):
        made = receipt(args.project, args.command, offline=args.offline, no_daemon=args.no_daemon, rerun=args.rerun,
                       timeout=args.timeout)
        print(json.dumps(made, indent=2))
        return EXIT[made["outcome"]]
    if args.command == "sim":
        choose = None
        if args.choose is not None:
            if "=" not in args.choose:
                parser().error("--choose takes CHOOSER=OPTION, for example --choose \"Auto Chooser=Two Piece\"")
            choose = tuple(args.choose.split("=", 1))
        made = simulate(args.project, seconds=args.seconds, mode=args.mode, station=args.station,
                        startup_limit=args.startup_limit, drive_station=not args.no_driver_station, restore_files=args.restore,
                        expect_motion=args.expect_motion, pose=args.pose, choose=choose)
        print(json.dumps(made, indent=2))
        return SIM_EXIT[made["outcome"]]
    if args.command == "nt":
        made = nt.read(args.address, prefix=args.prefix, timeout=args.timeout)
        print(json.dumps(made, indent=2))
        return {"read": 0, "not-connected": 1, "error": 4}[made["outcome"]]
    if args.command == "robot":
        if args.action == "discover":
            made = robot.discover(args.project, target=args.target)
        elif args.action == "deploy":
            made = robot.deploy(args.project, args.confirm, allow_dirty=args.allow_dirty)
        else:
            made = robotlogs.pull(args.address, args.to, newest=args.newest, user=args.user,
                                  folders=tuple(args.folder) if args.folder else robotlogs.FOLDERS)
        print(json.dumps(made, indent=2))
        return ROBOT_EXIT[made["outcome"]]
    if args.command == "log":
        made = drivelog.report(args.target, watch=args.pose)
        print(json.dumps(made, indent=2))
        return 0 if made["outcome"] == "read" else 4
    parser().print_help()
    return 2
