"""Reading WPILib data logs, and summarizing what the robot did from them."""
import struct
import tempfile
import unittest
from pathlib import Path

import json
import os
from contextlib import redirect_stdout
from io import StringIO

from frc_dev import cli, drivelog, wpilog
from tests import fake_log


def saved(writer, folder, name="run.wpilog"):
    path = Path(folder) / name
    path.write_bytes(writer if isinstance(writer, bytes) else writer.bytes())
    return path


class Reading(unittest.TestCase):
    def test_every_field_width(self):
        """Catches the record header's bit fields read with the wrong widths: values then come from the wrong bytes."""
        log = fake_log.Writer("invented header")
        ident = log.start("Lift/Height", "double")
        for widths in ((1, 1, 1), (2, 2, 3), (4, 4, 8), (1, 4, 5)):
            log.record(ident, 200, struct.pack("<d", 1.5), widths=widths)
        with tempfile.TemporaryDirectory() as folder:
            read = wpilog.Log(saved(log, folder))
        self.assertEqual(read.header, "invented header")
        self.assertEqual(read.values("Lift/Height"), [(0.0002, 1.5)] * 4)

    def test_half_written_last_record(self):
        """Catches a log cut off by stopping the program, which must keep everything before the cut."""
        log = fake_log.Writer()
        ident = log.start("Lift/Height", "double")
        log.double(ident, 1.0, 2.0)
        log.double(ident, 2.0, 3.0)
        with tempfile.TemporaryDirectory() as folder:
            read = wpilog.Log(saved(log.bytes()[:-3], folder))
        self.assertTrue(read.truncated)
        self.assertEqual(read.values("Lift/Height"), [(1.0, 2.0)])

    def test_finished_entry_id_used_again(self):
        """Catches records of a new entry filed under an old entry that used the same id."""
        log = fake_log.Writer()
        first = log.start("Old/Value", "int64", ident=7)
        log.int64(first, 1.0, 5)
        log.finish(first)
        log.start("New/Value", "boolean", ident=7)
        log.boolean(7, 2.0, True)
        log.metadata(7, '{"source":"invented"}')
        with tempfile.TemporaryDirectory() as folder:
            read = wpilog.Log(saved(log, folder))
        self.assertEqual(read.values("Old/Value"), [(1.0, 5)])
        self.assertEqual(read.values("New/Value"), [(2.0, True)])
        self.assertEqual(read.named("New/Value")[0].metadata, '{"source":"invented"}')

    def test_control_not_a_log(self):
        """Control: a file that is not a data log is refused, not read as an empty one."""
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "notes.wpilog"
            path.write_bytes(b"just some text, not a log")
            with self.assertRaises(wpilog.NotALog):
                wpilog.Log(path)


class Summary(unittest.TestCase):
    def summarize(self, writer, watch=None):
        with tempfile.TemporaryDirectory() as folder:
            return drivelog.summary(saved(writer, folder), watch=watch)

    def test_driving_is_measured(self):
        """Catches driving lost to sampling: at 250 samples a second each step is under a centimeter, but they add up."""
        made = self.summarize(fake_log.match())
        self.assertAlmostEqual(made["motion"]["metersWhileEnabled"], 4.0, delta=0.05)
        self.assertFalse(made["motion"]["stoodStill"])
        self.assertAlmostEqual(made["motion"]["lastMovedAt"], 3.1, delta=0.01)

    def test_a_pose_reset_is_not_driving(self):
        """Catches the program moving the robot to its start pose counted as the robot driving there."""
        made = self.summarize(fake_log.match(driven=False))
        self.assertEqual(made["motion"]["resets"], 1)
        self.assertEqual(made["motion"]["metersWhileEnabled"], 0.0)
        self.assertTrue(made["motion"]["stoodStill"])

    def test_modes_and_station(self):
        """Catches enable and auto, logged a moment apart, read as a short teleop before auto; and a wrong alliance."""
        made = self.summarize(fake_log.match(station=("red", 2)))
        self.assertEqual(made["modes"], [{"at": 0.5, "mode": "disabled"}, {"at": 1.0, "mode": "auto"}])
        self.assertEqual(made["station"], "red2")

    def test_driving_while_disabled_does_not_count(self):
        """Catches movement while disabled (a robot pushed by hand, a pose replayed) counted as the program driving."""
        log = fake_log.Writer()
        enabled, pose = log.start("DS:enabled", "boolean"), log.start("Drive/Pose", "struct:Pose2d")
        log.boolean(enabled, 0.5, False)
        fake_log.drive(log, pose, 1.0, 2.0, (0.0, 0.0), (1.0, 0.0))
        made = self.summarize(log)
        self.assertAlmostEqual(made["poses"][0]["meters"], 1.0, delta=0.05)
        self.assertEqual(made["motion"]["metersWhileEnabled"], 0.0)

    def test_the_watched_pose(self):
        """Catches --pose ignored, or a missing entry silently swapped for another."""
        log = fake_log.match()
        target = log.start("Drive/TargetPose", "struct:Pose2d")
        log.pose(target, 1.5, 8.0, 4.0)
        self.assertEqual(self.summarize(log, watch="Drive/TargetPose")["motion"]["metersWhileEnabled"], 0.0)
        missing = self.summarize(log, watch="Drive/Missing")
        self.assertIsNone(missing["motion"])
        self.assertFalse(missing["watchedFound"])


class LogCommand(unittest.TestCase):
    def run_cli(self, *args):
        out = StringIO()
        with redirect_stdout(out):
            code = cli.main(["log", *args])
        return code, json.loads(out.getvalue())

    def test_a_folder_reads_its_newest_log(self):
        """Catches an older log summarized when given a folder, so the answer describes the wrong run."""
        with tempfile.TemporaryDirectory() as folder:
            old = saved(fake_log.match(driven=False), folder, "older.wpilog")
            new = saved(fake_log.match(), folder, "newer.wpilog")
            os.utime(old, (1_000_000, 1_000_000))
            code, made = self.run_cli(folder)
        self.assertEqual(code, 0)
        self.assertEqual(made["format"], "frc-dev/log-summary@1")
        self.assertTrue(made["file"].endswith("newer.wpilog"))
        self.assertFalse(made["motion"]["stoodStill"])

    def test_control_missing_or_not_a_log(self):
        """Control: no log, or a file that is not one, is an error with exit 4, not an empty summary."""
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(self.run_cli(str(Path(folder) / "none.wpilog"))[0], 4)
            bad = Path(folder) / "bad.wpilog"
            bad.write_text("not a log")
            code, made = self.run_cli(str(bad))
        self.assertEqual((code, made["outcome"]), (4, "error"))


if __name__ == "__main__":
    unittest.main()
