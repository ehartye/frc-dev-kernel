"""Read NetworkTables from a running simulation or robot, and choose an option on a WPILib SendableChooser.

A SendableChooser at a path publishes `options` (the names), `default` and `active` (what it will return), and listens on
`selected` for a dashboard's choice (WPILib's SendableChooser, 2026.2.1). Choosing here is what a dashboard does: check
the option exists, publish it to `selected`, and wait until `active` says it.

This is the only module that imports ntcore (pyntcore), the optional extra `nt`.
"""
import time

from frc_dev.version import generator

ADDRESS = "127.0.0.1"   # a desktop simulation serves NetworkTables on this machine
PORT = 5810             # NetworkTables 4
DASHBOARD = "/SmartDashboard/"


class NoExtra(Exception):
    """pyntcore, the optional extra this feature needs, is not installed."""


def _ntcore():
    try:
        import ntcore
    except ImportError as missing:
        raise NoExtra("NetworkTables needs the optional extra: pip install \"frc-dev-kernel[nt]\"") from missing
    return ntcore


def chooser_path(name):
    """A chooser's full path: a bare SmartDashboard key ('Auto Chooser') or a path ('/Shuffleboard/Auto/Chooser')."""
    name = name.rstrip("/")
    return name if name.startswith("/") else DASHBOARD + name


def plain(value):
    """A NetworkTables value as JSON-friendly Python: bytes become hex text."""
    found = value.value()
    return found.hex() if isinstance(found, (bytes, bytearray)) else found


class Client:
    """A NetworkTables 4 client that subscribes to everything under a prefix. Use with 'with'."""

    def __init__(self, address=ADDRESS, port=PORT, prefix="/", name="frc-dev"):
        ntcore = _ntcore()
        self.instance = ntcore.NetworkTableInstance.create()
        self.instance.startClient4(name)
        self.instance.setServer(address, port)
        self.subscription = ntcore.MultiSubscriber(self.instance, [prefix])
        self.publishers = []

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def close(self):
        self.publishers.clear()
        self.instance.stopClient()
        type(self.instance).destroy(self.instance)

    def connected(self, timeout):
        """Wait up to 'timeout' seconds for the connection; True once connected."""
        return self._until(self.instance.isConnected, timeout)

    @staticmethod
    def _until(check, timeout, step=0.05):
        end = time.monotonic() + timeout
        while True:
            found = check()
            if found or time.monotonic() >= end:
                return found
            time.sleep(step)

    def value(self, name):
        """The current value of one topic, or None if it has none yet."""
        found = self.instance.getEntry(name).getValue()
        return plain(found) if found.isValid() else None

    def values(self, prefix="/", settle=1.0):
        """Every topic under the prefix with its value, after giving announcements 'settle' seconds to arrive."""
        time.sleep(settle)
        names = sorted(info.name for info in self.instance.getTopicInfo(prefix))
        return {name: self.value(name) for name in names}

    def choose(self, path, option, timeout=15.0):
        """Choose 'option' on the chooser at 'path'; return {chosen, options, active, problem}."""
        path = chooser_path(path)
        options = self._until(lambda: self.value(f"{path}/options"), timeout)
        if not options:
            return {"chosen": False, "options": None, "active": None,
                    "problem": f"no chooser at {path}: its options never appeared"}
        if option not in options:
            return {"chosen": False, "options": list(options), "active": self.value(f"{path}/active"),
                    "problem": f"{option!r} is not one of the chooser's options"}
        publisher = self.instance.getStringTopic(f"{path}/selected").publish()
        publisher.set(option)
        self.publishers.append(publisher)   # kept until close, so the robot keeps seeing the choice
        self.instance.flush()
        active = self._until(lambda: self.value(f"{path}/active") == option, timeout)
        now = self.value(f"{path}/active")
        return {"chosen": bool(active), "options": list(options), "active": now,
                "problem": None if active else f"the chooser still says {now!r} after {timeout:g} s"}


def read(address=ADDRESS, port=PORT, prefix="/", timeout=10.0, settle=1.0):
    """Connect and read every topic under the prefix; return frc-dev/nt@1."""
    record = {"format": "frc-dev/nt@1", "generator": generator(), "requested": {"address": address, "port": port, "prefix": prefix}}
    try:
        with Client(address, port, prefix) as client:
            if not client.connected(timeout):
                return {**record, "outcome": "not-connected", "problem": f"no NetworkTables server at {address}:{port}"}
            return {**record, "outcome": "read", "topics": client.values(prefix, settle)}
    except NoExtra as problem:
        return {**record, "outcome": "error", "problem": str(problem)}
