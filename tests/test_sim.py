"""The simulation receipt: the Driver Station stand-in, reading the robot program's output, stopping, and tracked files."""
import socket
import subprocess
import tempfile
import unittest
from pathlib import Path

from frc_dev import driverstation, sim, simlog
from frc_dev import cli
from tests import fake_log, fake_project

STARTED = "********** Robot program startup complete **********"
CRASH = ["Error at java.base/java.util.Optional.get(Optional.java:143): Unhandled exception instantiating robot invented.Robot",
         "\tat java.base/java.util.Optional.get(Optional.java:143)",
         "\tat invented.Targets.<clinit>(Targets.java:10)",
         "Error at edu.wpi.first.wpilibj.RobotBase.runRobot(RobotBase.java:400): The robot program quit unexpectedly."]
OVERRUN = ["Warning at edu.wpi.first.wpilibj.IterativeRobotBase.printLoopOverrunMessage(IterativeRobotBase.java:436): Loop time of 0.02s overrun",
           "Warning at edu.wpi.first.wpilibj.Tracer.lambda$printEpochs$0(Tracer.java:62): \tSmartDashboard.updateValues(): 0.000019s",
           "\trobotPeriodic(): 0.278195s",
           "\tdisabledPeriodic(): 0.000026s"]


class StandIn(unittest.TestCase):
    def test_packet_bytes(self):
        """Catches control bits or a station number the Driver Station extension would read differently."""
        self.assertEqual(driverstation.packet(258, "teleop", "red2"), bytes([1, 2, 1, 0x04, 0x10, 1]))
        self.assertEqual(driverstation.packet(0, "auto", "blue3")[3:], bytes([0x06, 0x10, 5]))

    def test_control_unknown_mode_is_refused(self):
        """Control: a mode the robot has no bit for is refused, not sent as something else."""
        with self.assertRaises(ValueError):
            driverstation.packet(0, "practice", "red1")

    def test_packets_arrive(self):
        """Catches a stand-in that never sends, or sends too seldom to keep a simulated robot enabled."""
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as listener:
            listener.bind(("127.0.0.1", 0))
            listener.settimeout(2)
            stand_in = driverstation.StandIn("auto", "blue1", port=listener.getsockname()[1]).start()
            try:
                first = listener.recv(64)
            finally:
                stand_in.stop()
        self.assertEqual(first[3:], bytes([0x06, 0x10, 3]))


class Reading(unittest.TestCase):
    def test_crash_with_its_stack(self):
        """Catches a start-up crash reported without where it happened."""
        found = simlog.errors(CRASH)
        self.assertIn("Unhandled exception", found[0]["message"])
        self.assertIn("invented.Targets.<clinit>(Targets.java:10)", found[0]["frames"])
        self.assertTrue(any(simlog.crashed(line) for line in CRASH))

    def test_control_healthy_output_is_not_a_crash(self):
        """Control: a normal start-up line is not read as a crash."""
        self.assertFalse(simlog.crashed(STARTED))
        self.assertEqual(simlog.errors([STARTED]), [])

    def test_overruns_name_the_slow_part(self):
        """Catches loop overruns counted without saying which part of the loop was slow."""
        found = simlog.overruns(OVERRUN)
        self.assertEqual(found["count"], 1)
        self.assertEqual(found["slowestParts"][0], {"part": "robotPeriodic()", "seconds": 0.278195})

    def test_repeated_warnings_are_grouped(self):
        """Catches one warning repeated every loop drowning out the others."""
        line = "Warning at edu.wpi.first.wpilibj.DriverStation.reportJoystickUnpluggedWarning(DriverStation.java:1345): Joystick Button 3"
        found = simlog.warnings([line] * 5 + ["Warning at a.B.c(B.java:1): something else"])
        self.assertEqual([w["count"] for w in found], [5, 1])


class Runs(unittest.TestCase):
    def run_scenario(self, scenario, **options):
        with tempfile.TemporaryDirectory() as folder:
            root, env = fake_project.make(folder, scenario)
            return sim.receipt(root, drive_station=False, env=env, **options)

    def test_runs_for_the_time_asked_then_stops(self):
        """Catches a simulation that runs on forever, or stops before the time asked after start-up."""
        made = self.run_scenario({"lines": [STARTED], "sleep": 60}, seconds=2, startup_limit=30)
        self.assertEqual(made["format"], "frc-dev/sim-receipt@1")
        self.assertEqual(made["outcome"], "ran")
        self.assertGreaterEqual(made["seconds"], 2)
        self.assertLess(made["seconds"], 30)

    def test_crash_stops_the_run(self):
        """Catches a crashed robot program reported as a good run."""
        made = self.run_scenario({"lines": CRASH, "sleep": 60}, seconds=30, startup_limit=30)
        self.assertEqual(made["outcome"], "crashed")
        self.assertLess(made["seconds"], 30)

    def test_no_start_up_within_the_limit(self):
        """Catches a program that never starts being waited on forever."""
        made = self.run_scenario({"lines": ["> Task :simulateJava"], "sleep": 60}, seconds=5, startup_limit=2)
        self.assertEqual(made["outcome"], "did-not-start")

    def test_build_failure(self):
        """Catches a failed build reported as a program that did not start."""
        made = self.run_scenario({"lines": ["BUILD FAILED in 2s"], "exit": 1}, seconds=5, startup_limit=10)
        self.assertEqual(made["outcome"], "build-failed")


class Motion(unittest.TestCase):
    def run_with_log(self, log, **options):
        scenario = {"lines": [STARTED]}
        if log is not None:
            scenario["write_bytes"] = {"logs/FRC_invented.wpilog": log.bytes().hex()}
        with tempfile.TemporaryDirectory() as folder:
            root, env = fake_project.make(folder, scenario)
            return sim.receipt(root, seconds=1, drive_station=False, env=env, **options)

    def test_the_receipt_says_what_the_robot_did(self):
        """Catches a run reported only as 'ran' when its data log shows whether the robot drove."""
        made = self.run_with_log(fake_log.match(station=("red", 1)))
        self.assertTrue(made["dataLog"]["found"])
        self.assertEqual(made["dataLog"]["file"], "logs/FRC_invented.wpilog")
        self.assertEqual(made["dataLog"]["station"], "red1")
        self.assertAlmostEqual(made["dataLog"]["motion"]["metersWhileEnabled"], 4.0, delta=0.05)

    def test_a_robot_that_never_moved_fails_when_motion_is_expected(self):
        """Catches an auto that stands still reported as a good run, the gap that let a frozen auto look fine."""
        made = self.run_with_log(fake_log.match(driven=False), expect_motion=True)
        self.assertEqual(made["outcome"], "stood-still")
        self.assertEqual(cli.SIM_EXIT[made["outcome"]], 1)

    def test_control_a_robot_that_drove_passes(self):
        """Control: the same check passes a robot that drove, so 'stood-still' is not just always returned."""
        self.assertEqual(self.run_with_log(fake_log.match(), expect_motion=True)["outcome"], "ran")

    def test_no_log_or_no_pose(self):
        """Catches expected motion that cannot be checked passed as fine: no log, or no such pose in it."""
        self.assertEqual(self.run_with_log(None, expect_motion=True)["outcome"], "no-data-log")
        self.assertEqual(self.run_with_log(fake_log.match(), expect_motion=True, pose="Drive/Missing")["outcome"], "no-pose")
        self.assertEqual(self.run_with_log(None)["outcome"], "ran")   # without the flag a missing log is only a note

    def test_every_outcome_has_an_exit_code(self):
        """Catches a new outcome the command line cannot turn into an exit code."""
        for outcome in ("ran", "crashed", "exited", "build-failed", "did-not-start", "error", "stood-still",
                        "no-data-log", "no-pose", "not-chosen"):
            self.assertIn(outcome, cli.SIM_EXIT)


class Choosing(unittest.TestCase):
    def run_choosing(self, result, seconds=1):
        chooser = lambda path, option, timeout: dict(result)
        with tempfile.TemporaryDirectory() as folder:
            root, env = fake_project.make(folder, {"lines": [STARTED], "sleep": 60})
            return sim.receipt(root, seconds=seconds, drive_station=False, env=env, startup_limit=30,
                               choose=("Auto Chooser", "Two Piece"), chooser=chooser)

    def test_a_choice_that_takes(self):
        """Catches a chosen routine not reported, or the run timed from start-up instead of from enabling."""
        made = self.run_choosing({"chosen": True, "active": "Two Piece"})
        self.assertEqual(made["outcome"], "ran")
        self.assertEqual(made["choice"]["chooser"], "/SmartDashboard/Auto Chooser")
        self.assertTrue(made["choice"]["chosen"])

    def test_a_choice_that_fails_stops_the_run(self):
        """Catches a run that goes on (with the default routine) after the choice failed."""
        made = self.run_choosing({"chosen": False, "problem": "'Two Piece' is not one of the chooser's options"}, seconds=30)
        self.assertEqual(made["outcome"], "not-chosen")
        self.assertEqual(cli.SIM_EXIT[made["outcome"]], 1)
        self.assertLess(made["seconds"], 30)

    def test_enabled_only_after_the_choice(self):
        """Catches the robot enabled before its routine is chosen, which would start the default routine."""
        stand_in = type("StandIn", (), {"mode": "disabled"})()
        seen = []
        def chooser(path, option, timeout):
            seen.append(stand_in.mode)
            return {"chosen": True}
        choice = sim.Choice("Auto Chooser", "Two Piece", "auto", stand_in, chooser=chooser)
        choice._run()
        self.assertEqual((seen, stand_in.mode), (["disabled"], "auto"))

    def test_control_a_failed_choice_never_enables(self):
        """Control: when the choice fails the robot stays disabled."""
        stand_in = type("StandIn", (), {"mode": "disabled"})()
        choice = sim.Choice("Auto Chooser", "Nope", "auto", stand_in, chooser=lambda *_: {"chosen": False, "problem": "x"})
        choice._run()
        self.assertEqual(stand_in.mode, "disabled")
        self.assertTrue(choice.failed)

    def test_choose_needs_the_extra(self):
        """Catches a missing NetworkTables extra found only after the simulation was started."""
        import sys
        from unittest import mock
        with mock.patch.dict(sys.modules, {"ntcore": None}), tempfile.TemporaryDirectory() as folder:
            root, env = fake_project.make(folder, {"lines": [STARTED]})
            made = sim.receipt(root, seconds=1, drive_station=False, env=env, choose=("Auto Chooser", "Two Piece"))
        self.assertEqual(made["outcome"], "error")
        self.assertIn("frc-dev-kernel[nt]", made["problem"])
        self.assertNotIn("command", made)

    def test_choose_needs_an_option(self):
        """Catches --choose without '=' run with a guessed option."""
        with self.assertRaises(SystemExit):
            cli.main(["sim", ".", "--choose", "Auto Chooser"])


class TrackedFiles(unittest.TestCase):
    def project_in_git(self, folder, scenario):
        root, env = fake_project.make(folder, scenario)
        (Path(root) / "sim_output.json").write_text("committed\n")
        (Path(root) / "notes.txt").write_text("committed\n")
        for command in (["init", "-q"], ["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "c"]):
            subprocess.run(["git", "-C", str(root), *command], check=True, capture_output=True)
        return root, env

    def test_changed_tracked_files_are_listed_and_restored(self):
        """Catches a simulation that rewrites committed files without the receipt saying so, or a restore that misses them."""
        with tempfile.TemporaryDirectory() as folder:
            root, env = self.project_in_git(folder, {"lines": [STARTED], "write": {"sim_output.json": "rewritten\n"}})
            made = sim.receipt(root, seconds=1, drive_station=False, restore_files=True, env=env)
            text = (Path(root) / "sim_output.json").read_text()
        self.assertEqual(made["trackedFilesChanged"], ["sim_output.json"])
        self.assertTrue(made["restored"])
        self.assertEqual(text, "committed\n")

    def test_control_files_dirty_before_are_left_alone(self):
        """Control: a file the user had already changed is not listed or restored, so their work is never thrown away."""
        with tempfile.TemporaryDirectory() as folder:
            root, env = self.project_in_git(folder, {"lines": [STARTED]})
            (Path(root) / "notes.txt").write_text("my own edit\n")
            made = sim.receipt(root, seconds=1, drive_station=False, restore_files=True, env=env)
            text = (Path(root) / "notes.txt").read_text()
        self.assertEqual(made["trackedFilesChanged"], [])
        self.assertEqual(text, "my own edit\n")


if __name__ == "__main__":
    unittest.main()
