"""Read a WPILib data log (.wpilog) with the standard library only.

The format is WPILib's own, version 1.0: the text WPILOG, a 2-byte version, then an extra header, then records. Each
record starts with one byte that says how many bytes the next three numbers take: the entry id (1 to 4 bytes), the payload
size (1 to 4) and the timestamp in microseconds (1 to 8). Entry id 0 is a control record that starts, finishes or describes
an entry; every other id is data for an entry started earlier.

A robot program that is stopped mid-run can leave a half-written last record. The reader stops there and says so.
"""
import struct
from pathlib import Path

MAGIC = b"WPILOG"
START, FINISH, METADATA = 0, 1, 2


class NotALog(Exception):
    """The file is not a WPILib data log this reader understands."""


class Entry:
    """One named, typed series in the log."""

    def __init__(self, ident, name, kind, metadata):
        self.id, self.name, self.type, self.metadata = ident, name, kind, metadata


class Log:
    """A data log read into memory: its entries and, for each, its (timestamp in seconds, raw payload) records."""

    def __init__(self, path):
        data = Path(path).read_bytes()
        if data[:6] != MAGIC or len(data) < 12:
            raise NotALog(f"{path} does not start with {MAGIC.decode()}")
        self.version = struct.unpack_from("<H", data, 6)[0]
        if self.version >> 8 != 1:
            raise NotALog(f"{path} is data log version {self.version >> 8}.{self.version & 0xFF}; this reader knows 1.x")
        extra = struct.unpack_from("<I", data, 8)[0]
        self.header = data[12:12 + extra].decode("utf-8", "replace")
        self.entries = []          # every entry ever started, in order
        self.records = {}          # Entry -> [(seconds, payload bytes)]
        self.truncated = False
        self._read(data, 12 + extra)

    def _read(self, data, at):
        live = {}
        end = len(data)
        while at < end:
            bits = data[at]
            id_len, size_len, time_len = (bits & 0x3) + 1, ((bits >> 2) & 0x3) + 1, ((bits >> 4) & 0x7) + 1
            head = 1 + id_len + size_len + time_len
            if at + head > end:
                self.truncated = True
                return
            ident = int.from_bytes(data[at + 1:at + 1 + id_len], "little")
            size = int.from_bytes(data[at + 1 + id_len:at + 1 + id_len + size_len], "little")
            micros = int.from_bytes(data[at + 1 + id_len + size_len:at + head], "little")
            if at + head + size > end:
                self.truncated = True
                return
            payload = data[at + head:at + head + size]
            at += head + size
            if ident == 0:
                self._control(payload, live)
            elif ident in live:
                self.records[live[ident]].append((micros / 1e6, payload))

    def _control(self, payload, live):
        if not payload:
            return
        if payload[0] == START and len(payload) >= 9:
            ident = struct.unpack_from("<I", payload, 1)[0]
            at, texts = 5, []
            for _ in range(3):
                if at + 4 > len(payload):
                    return
                length = struct.unpack_from("<I", payload, at)[0]
                texts.append(payload[at + 4:at + 4 + length].decode("utf-8", "replace"))
                at += 4 + length
            entry = Entry(ident, *texts)
            live[ident] = entry
            self.entries.append(entry)
            self.records[entry] = []
        elif payload[0] == FINISH and len(payload) >= 5:
            live.pop(struct.unpack_from("<I", payload, 1)[0], None)
        elif payload[0] == METADATA and len(payload) >= 9:
            ident = struct.unpack_from("<I", payload, 1)[0]
            if ident in live:
                length = struct.unpack_from("<I", payload, 5)[0]
                live[ident].metadata = payload[9:9 + length].decode("utf-8", "replace")

    def named(self, name):
        """The entries with this name (a name can be started again after it finishes)."""
        return [entry for entry in self.entries if entry.name == name]

    def values(self, name):
        """(seconds, value) for every record of every entry with this name, decoded by its type, in time order."""
        found = []
        for entry in self.named(name):
            found += [(seconds, value) for seconds, payload in self.records[entry]
                      if (value := decode(entry.type, payload)) is not None]
        return sorted(found, key=lambda item: item[0])


def decode(kind, payload):
    """A record's value for the types the summaries use, or None for a type it does not read or a short payload."""
    try:
        if kind == "boolean":
            return payload[0] != 0
        if kind == "int64":
            return struct.unpack("<q", payload[:8])[0]
        if kind == "double":
            return struct.unpack("<d", payload[:8])[0]
        if kind == "float":
            return struct.unpack("<f", payload[:4])[0]
        if kind in ("string", "json"):
            return payload.decode("utf-8", "replace")
        if kind == "struct:Pose2d":
            return struct.unpack("<ddd", payload[:24])  # x and y in meters, heading in radians
    except (struct.error, IndexError):
        return None
    return None
