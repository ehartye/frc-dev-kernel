"""Write small, invented WPILib data logs for the tests, following WPILib's data log format 1.0."""
import struct


class Writer:
    """Builds a log in memory. Field widths can be forced, to exercise every width the format allows."""

    def __init__(self, extra=""):
        header = extra.encode()
        self.data = bytearray(b"WPILOG" + struct.pack("<HI", 0x0100, len(header)) + header)
        self.next_id = 1

    def record(self, ident, micros, payload, widths=None):
        id_len, size_len, time_len = widths or (self._width(ident, 4), self._width(len(payload), 4), self._width(micros, 8))
        bits = (id_len - 1) | ((size_len - 1) << 2) | ((time_len - 1) << 4)
        self.data += bytes([bits]) + ident.to_bytes(id_len, "little") + len(payload).to_bytes(size_len, "little")
        self.data += micros.to_bytes(time_len, "little") + payload

    @staticmethod
    def _width(number, most):
        return next(width for width in range(1, most + 1) if number < 1 << (8 * width))

    def start(self, name, kind, metadata="", micros=0, ident=None):
        ident = ident or self.next_id
        self.next_id = max(self.next_id, ident + 1)
        body = struct.pack("<BI", 0, ident)
        for text in (name, kind, metadata):
            body += struct.pack("<I", len(text.encode())) + text.encode()
        self.record(0, micros, body)
        return ident

    def finish(self, ident, micros=0):
        self.record(0, micros, struct.pack("<BI", 1, ident))

    def metadata(self, ident, text, micros=0):
        self.record(0, micros, struct.pack("<BII", 2, ident, len(text.encode())) + text.encode())

    def boolean(self, ident, seconds, value):
        self.record(ident, round(seconds * 1e6), bytes([1 if value else 0]))

    def int64(self, ident, seconds, value):
        self.record(ident, round(seconds * 1e6), struct.pack("<q", value))

    def double(self, ident, seconds, value):
        self.record(ident, round(seconds * 1e6), struct.pack("<d", value))

    def pose(self, ident, seconds, x, y, heading=0.0):
        self.record(ident, round(seconds * 1e6), struct.pack("<ddd", x, y, heading))

    def bytes(self):
        return bytes(self.data)


def drive(writer, ident, start, end, a, b, rate=250):
    """Pose samples moving in a straight line from a to b between two times, at 'rate' samples a second."""
    count = max(1, round((end - start) * rate))
    for step in range(count + 1):
        share = step / count
        writer.pose(ident, start + (end - start) * share, a[0] + (b[0] - a[0]) * share, a[1] + (b[1] - a[1]) * share)


def match(driven=True, station=("blue", 3)):
    """An invented auto run: disabled, then enabled in auto at 1 s; the pose is reset at 1 s, then drives 4 m if asked."""
    log = Writer()
    enabled, auto = log.start("DS:enabled", "boolean"), log.start("DS:autonomous", "boolean")
    red, number = log.start("NT:/FMSInfo/IsRedAlliance", "boolean"), log.start("NT:/FMSInfo/StationNumber", "int64")
    pose = log.start("Drive/Pose", "struct:Pose2d")
    log.boolean(red, 0.01, station[0] == "red")
    log.int64(number, 0.01, station[1])
    log.boolean(enabled, 0.5, False)
    log.boolean(auto, 0.5, False)
    log.pose(pose, 0.02, 0.0, 0.0)          # logged once at start-up, then unchanged until the reset
    log.boolean(enabled, 1.0, True)
    log.boolean(auto, 1.0004, True)
    log.pose(pose, 1.01, 3.0, 2.0)          # a reset to the starting position, not driving
    if driven:
        drive(log, pose, 1.1, 3.1, (3.0, 2.0), (7.0, 2.0))
    return log
