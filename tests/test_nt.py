"""NetworkTables: reading topics and choosing on a SendableChooser, against a real NetworkTables server in this process
that behaves like a robot's chooser (it publishes options and active, and takes a dashboard's choice on selected)."""
import socket
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from frc_dev import nt

try:
    import ntcore
except ImportError:
    ntcore = None

CHOOSER = "/SmartDashboard/Auto Chooser"
OPTIONS = ["Do Nothing", "Two Piece", "Three Piece"]


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


class FakeRobot:
    """A NetworkTables server with one chooser, answering a choice the way WPILib's SendableChooser does."""

    def __init__(self, folder):
        self.port = free_port()
        self.server = ntcore.NetworkTableInstance.create()
        self.server.startServer(str(Path(folder) / "persist.json"), "127.0.0.1", free_port(), self.port)
        self.options = self.server.getStringArrayTopic(f"{CHOOSER}/options").publish()
        self.options.set(OPTIONS)
        self.active = self.server.getStringTopic(f"{CHOOSER}/active").publish()
        self.active.set("Do Nothing")
        self.speed = self.server.getDoubleTopic("/SmartDashboard/Speed").publish()
        self.speed.set(1.5)
        self.selected = self.server.getStringTopic(f"{CHOOSER}/selected").subscribe("")
        self.running = True
        self.thread = threading.Thread(target=self._answer, daemon=True)
        self.thread.start()

    def _answer(self):
        while self.running:
            choice = self.selected.get()
            if choice:
                self.active.set(choice)
            time.sleep(0.02)

    def close(self):
        self.running = False
        self.thread.join(timeout=2)
        self.server.stopServer()
        ntcore.NetworkTableInstance.destroy(self.server)


@unittest.skipIf(ntcore is None, "needs the optional extra nt (pyntcore)")
class Against(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.robot = FakeRobot(self.folder.name)

    def tearDown(self):
        self.robot.close()
        self.folder.cleanup()

    def client(self):
        made = nt.Client(port=self.robot.port, prefix="/SmartDashboard")
        self.assertTrue(made.connected(5))
        return made

    def test_choosing_an_option(self):
        """Catches a choice that never reaches the chooser, or one reported before the chooser says it."""
        with self.client() as client:
            made = client.choose("Auto Chooser", "Two Piece", timeout=5)
        self.assertEqual((made["chosen"], made["active"]), (True, "Two Piece"))
        self.assertEqual(made["options"], OPTIONS)

    def test_control_an_option_that_is_not_offered(self):
        """Control: a name the chooser does not offer is refused before anything is published."""
        with self.client() as client:
            made = client.choose(CHOOSER, "Four Piece", timeout=2)
            time.sleep(0.2)
        self.assertFalse(made["chosen"])
        self.assertIn("not one of", made["problem"])
        self.assertEqual(self.robot.selected.get(), "")

    def test_no_such_chooser(self):
        """Catches a missing chooser waited on forever or reported as chosen."""
        with self.client() as client:
            made = client.choose("Other Chooser", "Two Piece", timeout=1)
        self.assertFalse(made["chosen"])
        self.assertIn("never appeared", made["problem"])

    def test_reading_topics(self):
        """Catches topics or their values missing from a read."""
        made = nt.read(port=self.robot.port, prefix="/SmartDashboard", timeout=5, settle=0.5)
        self.assertEqual(made["outcome"], "read")
        self.assertEqual(made["topics"]["/SmartDashboard/Speed"], 1.5)
        self.assertEqual(made["topics"][f"{CHOOSER}/options"], OPTIONS)


class Offline(unittest.TestCase):
    @unittest.skipIf(ntcore is None, "needs the optional extra nt (pyntcore)")
    def test_no_server(self):
        """Catches a missing server reported as an empty read."""
        made = nt.read(port=free_port(), timeout=0.5, settle=0)
        self.assertEqual(made["outcome"], "not-connected")

    def test_chooser_paths(self):
        """Catches a bare SmartDashboard key not turned into its full path, or a full path changed."""
        self.assertEqual(nt.chooser_path("Auto Chooser"), CHOOSER)
        self.assertEqual(nt.chooser_path("/Shuffleboard/Auto/Chooser/"), "/Shuffleboard/Auto/Chooser")

    def test_without_the_extra(self):
        """Catches a missing optional extra crashing instead of saying how to install it."""
        with mock.patch.dict(sys.modules, {"ntcore": None}):
            made = nt.read(timeout=0.1)
        self.assertEqual(made["outcome"], "error")
        self.assertIn("frc-dev-kernel[nt]", made["problem"])


if __name__ == "__main__":
    unittest.main()
