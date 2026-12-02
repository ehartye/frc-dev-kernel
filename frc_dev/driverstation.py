"""Stand in for the Driver Station: tell a simulated robot its mode and alliance, without a person or a window.

This speaks the Driver Station's own UDP control packet to WPILib's Driver Station simulation extension
(halsim_ds_socket), which a robot project turns on in its build. That extension listens on UDP port 1110 and disables the
robot if packets stop for about 100 ms, so packets go out 50 times a second for as long as the stand-in runs.

It sends no joystick data, so the robot sees no controllers.
"""
import socket
import threading

PORT = 1110
TEST, AUTONOMOUS, ENABLED = 0x01, 0x02, 0x04
ATTACHED = 0x10
MODES = {"disabled": 0, "teleop": ENABLED, "auto": ENABLED | AUTONOMOUS, "test": ENABLED | TEST}
STATIONS = {f"{colour}{n}": i * 3 + n - 1 for i, colour in enumerate(("red", "blue")) for n in (1, 2, 3)}


def packet(sequence, mode, station):
    """One control packet: sequence number, protocol version, control bits, 'attached' request, alliance station."""
    if mode not in MODES:
        raise ValueError(f"mode must be one of {sorted(MODES)}")
    if station not in STATIONS:
        raise ValueError(f"station must be one of {sorted(STATIONS)}")
    return bytes([(sequence >> 8) & 0xFF, sequence & 0xFF, 0x01, MODES[mode], ATTACHED, STATIONS[station]])


class StandIn:
    """Sends control packets on a background thread until stopped. The mode can change while it runs."""

    def __init__(self, mode="disabled", station="blue1", host="127.0.0.1", port=PORT, period=0.02):
        packet(0, mode, station)
        self.mode, self.station, self.host, self.port, self.period = mode, station, host, port, period
        self.sent = 0
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._send, daemon=True)

    def _send(self):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as out:
            while not self._stop.is_set():
                try:
                    out.sendto(packet(self.sent & 0xFFFF, self.mode, self.station), (self.host, self.port))
                except OSError:
                    pass
                self.sent += 1
                self._stop.wait(self.period)

    def start(self):
        self._thread.start()
        return self

    def stop(self):
        self._stop.set()
        self._thread.join(timeout=2)
