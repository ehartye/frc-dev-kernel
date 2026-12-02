"""Reaching a robot: finding it, the deploy guardrail, and copying its logs. No robot is used: the project's Gradle
wrapper is a stand-in that replays what the deploy tool prints, and the robot's file server is a stand-in too."""
import ast
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from frc_dev import cli, robot, robotlogs
from tests import fake_log, fake_project

PACKAGE = Path(__file__).resolve().parent.parent / "frc_dev"
TASKS = ["DeployUtils tasks", "deploy - Deploy all artifacts on all targets",
         "discoverlifter - Determine the address(es) of target lifter"]
NOT_FOUND = ["admin @ lifter-1234-team.local: Failed resolution.", "  Reason: RuntimeException", "  Unknown Host",
             "admin @ 10.12.34.2: Resolved but not connected.", "  Reason: TimeoutException", "  Discovery timed out.",
             "> Task :discoverlifter FAILED", "Target lifter could not be found at any location! See above for more details."]
FOUND = ["Discovering Target lifter", "Using admin @ 10.12.34.2 for target lifter", "Target discovery succeeded in 812 ms"]


def project_with(folder, scenario, team=1234, git=True, dirty=False):
    root, env = fake_project.make(folder, scenario)
    (Path(root) / ".wpilib").mkdir()
    (Path(root) / ".wpilib" / "wpilib_preferences.json").write_text(json.dumps({"teamNumber": team}))
    if git:
        for command in (["init", "-q"], ["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "c"]):
            subprocess.run(["git", "-C", str(root), *command], check=True, capture_output=True)
    if dirty:
        (Path(root) / "build.gradle").write_text("plugins { id 'changed' }\n")
    return root, env


class Reading(unittest.TestCase):
    def test_attempts_and_where_it_was_found(self):
        """Catches the addresses tried, or the one the deploy tool chose, misread from its output."""
        tried = robot.attempts(NOT_FOUND)
        self.assertEqual([(a["address"], a["state"], a["reason"]) for a in tried],
                         [("lifter-1234-team.local", "failed resolution", "RuntimeException"),
                          ("10.12.34.2", "resolved but not connected", "TimeoutException")])
        self.assertEqual(robot.located(FOUND), {"user": "admin", "address": "10.12.34.2", "target": "lifter"})

    def test_control_nothing_found(self):
        """Control: output with no 'Using ... for target' line finds nothing, rather than a guessed address."""
        self.assertIsNone(robot.located(NOT_FOUND))


class Discover(unittest.TestCase):
    def test_found(self):
        """Catches a found robot reported as missing, or the target not taken from the project's own tasks."""
        with tempfile.TemporaryDirectory() as folder:
            root, env = fake_project.make(folder, {"lines": TASKS + FOUND})
            made = robot.discover(root, env=env)
        self.assertEqual((made["outcome"], made["target"]), ("found", "lifter"))
        self.assertEqual(made["found"]["address"], "10.12.34.2")

    def test_not_found(self):
        """Catches a robot that is not there reported as found."""
        with tempfile.TemporaryDirectory() as folder:
            root, env = fake_project.make(folder, {"lines": NOT_FOUND, "exit": 1})
            made = robot.discover(root, target="lifter", env=env)
        self.assertEqual(made["outcome"], "not-found")
        self.assertEqual(len(made["attempts"]), 2)

    def test_several_or_no_targets(self):
        """Catches a guess between several deploy targets, or a project with none run anyway."""
        with tempfile.TemporaryDirectory() as folder:
            root, env = fake_project.make(folder, {"lines": TASKS + ["discoverarm - Determine the address(es) of target arm"]})
            self.assertIn("several", robot.discover(root, env=env)["problem"])
        with tempfile.TemporaryDirectory() as folder:
            root, env = fake_project.make(folder, {"lines": ["Build tasks"]})
            self.assertIn("no deploy target", robot.discover(root, env=env)["problem"])


class Deploy(unittest.TestCase):
    def deploy(self, confirm=1234, allow_dirty=False, **options):
        with tempfile.TemporaryDirectory() as folder:
            root, env = project_with(folder, {"lines": FOUND + ["BUILD SUCCESSFUL"], "write": {"deployed.txt": "yes"}}, **options)
            said = []
            made = robot.deploy(root, confirm, allow_dirty=allow_dirty, env=env, say=said.append)
            return made, said, (Path(root) / "deployed.txt").exists()

    def test_refusals_stop_before_anything_moves(self):
        """Catches a deploy that runs without the right team number, a commit, or a clean tree."""
        cases = {"wrong team": dict(confirm=4321), "no team": dict(team=None), "not git": dict(git=False),
                 "uncommitted": dict(dirty=True)}
        for name, options in cases.items():
            with self.subTest(name):
                made, said, ran = self.deploy(**options)
                self.assertEqual(made["outcome"], "refused")
                self.assertFalse(ran, "the wrapper ran")
                self.assertEqual(said, [])

    def test_control_a_confirmed_clean_deploy(self):
        """Control: the right team on a clean commit deploys, after saying the target, team and commit."""
        made, said, ran = self.deploy()
        self.assertEqual(made["outcome"], "deployed")
        self.assertTrue(ran)
        self.assertIn("team 1234", said[0])
        self.assertIn(made["commit"], said[0])

    def test_allow_dirty_is_recorded(self):
        """Catches --allow-dirty deploying without the receipt saying the code matches no commit."""
        made, said, ran = self.deploy(dirty=True, allow_dirty=True)
        self.assertTrue(ran)
        self.assertTrue(made["uncommittedChanges"])
        self.assertIn("uncommitted changes", said[0])


class FakeFiles:
    """A stand-in for the robot's SFTP server that can only list and read, and records every call."""

    def __init__(self, folders):
        self.folders, self.calls = folders, []

    def listdir_attr(self, folder):
        self.calls.append(("list", folder))
        if folder not in self.folders:
            raise FileNotFoundError(folder)
        return [SimpleNamespace(filename=name, st_size=len(data), st_mtime=when, st_mode=0o100644)
                for name, (data, when) in self.folders[folder].items()]

    def get(self, remote, local):
        self.calls.append(("get", remote))
        folder, name = remote.rsplit("/", 1)
        Path(local).write_bytes(self.folders[folder][name][0])


class PullLogs(unittest.TestCase):
    def robot_files(self):
        log = fake_log.match().bytes()
        return FakeFiles({"/home/lvuser/logs": {"FRC_old.wpilog": (log, 100), "FRC_new.wpilog": (log, 300),
                                                "notes.txt": (b"x", 400)}})

    def test_newest_logs_are_copied_and_summarized(self):
        """Catches older logs copied instead of the newest, a non-log copied, or the copies left unread."""
        files = self.robot_files()
        with tempfile.TemporaryDirectory() as folder:
            made = robotlogs.pull("10.12.34.2", folder, newest=1, session=files)
        self.assertEqual(made["outcome"], "pulled")
        self.assertEqual(made["onRobot"], 2)
        self.assertEqual([log["remote"] for log in made["logs"]], ["/home/lvuser/logs/FRC_new.wpilog"])
        self.assertFalse(made["logs"][0]["summary"]["motion"]["stoodStill"])

    def test_reads_only(self):
        """Catches anything but listing and reading on the robot, and a missing folder treated as a failure."""
        files = self.robot_files()
        with tempfile.TemporaryDirectory() as folder:
            robotlogs.pull("10.12.34.2", folder, session=files)
            again = robotlogs.pull("10.12.34.2", folder, session=files)
        self.assertEqual({kind for kind, _ in files.calls}, {"list", "get"})
        self.assertIn(("list", "/u/logs"), files.calls)            # no USB drive: skipped, not an error
        self.assertEqual([log["copied"] for log in again["logs"]], [False, False])   # same size already here

    def test_without_the_extra(self):
        """Catches a missing optional extra crashing instead of saying how to install it."""
        with mock.patch.dict(sys.modules, {"paramiko": None}), tempfile.TemporaryDirectory() as folder:
            made = robotlogs.pull("10.12.34.2", folder)
        self.assertEqual(made["outcome"], "error")
        self.assertIn("frc-dev-kernel[robot]", made["problem"])


class Rules(unittest.TestCase):
    def test_only_robotlogs_imports_the_extra(self):
        """Catches the optional extra imported by the core, or at the top of its own module (which would need it to load)."""
        for path in PACKAGE.rglob("*.py"):
            text = path.read_text(encoding="utf-8")
            if path.name != "robotlogs.py":
                self.assertNotIn("paramiko", text.replace("paramiko, an optional", ""), path.name)
        tree = ast.parse((PACKAGE / "robotlogs.py").read_text(encoding="utf-8"))
        top = [alias.name for node in tree.body if isinstance(node, (ast.Import, ast.ImportFrom)) for alias in node.names]
        self.assertNotIn("paramiko", top)

    def test_every_outcome_has_an_exit_code(self):
        """Catches an outcome the command line cannot turn into an exit code."""
        for outcome in ("found", "not-found", "deployed", "refused", "failed", "pulled", "timeout", "error"):
            self.assertIn(outcome, cli.ROBOT_EXIT)


if __name__ == "__main__":
    unittest.main()
