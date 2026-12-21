"""UDP monitor: receives the tracking packets (<6d: x, y, z, epoch, 0, 0) and
reports them to the UI - checks whether/what arrives at the receiver
(Unity).

Note: on Windows only one program can bind the same port - if the receiver is
already running, binding fails.
"""

import socket
import struct
import threading
import time
from collections import deque

PACKET = struct.Struct("<6d")
PUBLISH_HZ = 30.0


class UdpMonitor:
    def __init__(self, publish):
        self._publish = publish   # Callback(dict) -> UI
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self.ip = None
        self.port = None
        self._reset_stats()

    def _reset_stats(self):
        self.count = 0
        self.invalid = 0
        self.last = None
        self.error = None
        self._times: deque[float] = deque()

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self, ip: str, port: int) -> None:
        self.stop()
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.bind((ip, port))
        except OSError as exc:
            sock.close()
            raise OSError(f"cannot listen on {ip}:{port} - is another program (e.g. the game) "
                          f"already using this port? ({exc.strerror or exc})") from exc
        sock.settimeout(0.2)
        with self._lock:
            self._reset_stats()
            self.ip, self.port = ip, port
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, args=(sock, self._stop), name="udp-monitor", daemon=True)
        self._thread.start()
        self._publish_status()

    def stop(self) -> None:
        thread = self._thread
        if thread is None:
            return
        self._stop.set()
        thread.join(timeout=2)
        self._thread = None
        self._publish_status()

    def _run(self, sock, stop):
        next_publish = 0.0
        try:
            while not stop.is_set():
                try:
                    data, addr = sock.recvfrom(1024)
                except socket.timeout:
                    data = None
                except OSError as exc:  # e.g. ICMP "port unreachable" on Windows - keep listening
                    with self._lock:
                        self.error = str(exc)
                    data = None
                now = time.time()
                with self._lock:
                    if data is not None:
                        self.count += 1
                        self._times.append(now)
                        if len(data) == PACKET.size:
                            x, y, z, epoch, a, b = PACKET.unpack(data)
                            self.last = {"x": x, "y": y, "z": z, "epoch": epoch, "extra": [a, b],
                                         "latency_ms": (now - epoch) * 1000.0, "received": now,
                                         "source": f"{addr[0]}:{addr[1]}"}
                        else:
                            self.invalid += 1
                    while self._times and self._times[0] < now - 1.0:
                        self._times.popleft()
                if now >= next_publish:
                    next_publish = now + 1.0 / PUBLISH_HZ
                    self._publish_status()
        finally:
            sock.close()

    def status(self) -> dict:
        with self._lock:
            return {
                "running": self.running and not self._stop.is_set(), "ip": self.ip, "port": self.port,
                "count": self.count, "invalid": self.invalid, "rate_hz": float(len(self._times)),
                "last": self.last, "error": self.error,
            }

    def _publish_status(self):
        self._publish({"type": "udp", **self.status()})
