"""Bluetooth Classic SPP receiver for the Pi-Health sensor stream.

The Pi (bluetooth_operation/bt_transmit.py) advertises as "Pi-Health" on
RFCOMM channel 1 and sends one JSON line per second:
    {"time": "19:31:02", "ambient_c": 24.4, "human_c": 23.1,
     "human_f": 73.6, "status": "Low", "spo2": 98, "hr": 72}

Future Pi keys (respiratory_rate, humidity_rh) are parsed and carried when
present; unknown keys are preserved untouched under payload["extra"].

Transport selection (chosen at connect time, all duck-typed
connect()/recv(n)/close()):
  - Windows:  pybluez2 (guarded import); ctypes AF_BTH as experimental
              stdlib-only fallback.
  - Linux:    direct socket.AF_BLUETOOTH when the interpreter supports it
              (distro Pythons do; PyInstaller CI builds do NOT —
              python-build-standalone excludes BlueZ headers), otherwise
              the /dev/rfcomm0 read path. The app never spawns `sudo`
              (a GUI has no TTY) — the tab shows the command hint instead.

The receiver runs in a daemon thread (launched via News2App._launch_sensor
so it shares the app's shutdown_event and thread bookkeeping). The UI
thread polls snapshot() at 1 Hz — no cross-thread Tk calls here.
"""

import json
import os
import re
import select
import socket
import threading
import time
from collections import deque

from app.config.settings import (
    BT_CONNECT_RETRIES, BT_HISTORY_MAX, BT_RETRY_CYCLE_S, BT_RETRY_DELAY_S,
    BT_RFCOMM_CHAN, BT_RFCOMM_DEV, BT_PI_MAC,
)

STATE_DISCONNECTED = "disconnected"
STATE_CONNECTING = "connecting"
STATE_CONNECTED = "connected"
STATE_ERROR = "error"

_MAC_RE = re.compile(r"^([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$")
_STATUS_VALUES = {"Low", "Normal", "Mild Fever", "High Fever"}
# Keys the parser handles explicitly — anything else lands in payload["extra"]
_FIXED_KEYS = {"time", "ambient_c", "human_c", "human_f", "status",
               "spo2", "hr", "respiratory_rate", "humidity_rh"}


# ---------------------------------------------------------------- transports

class _Pybluez2Transport:
    """Windows alternative: pybluez2, used only when the probe in
    _make_transport shows its RFCOMM sockets actually work."""
    name = "pybluez2"
    hint = ("Pair 'Pi-Health' once in Windows Settings > Bluetooth & "
            "devices > Add device (no PIN), with bt_transmit.py running "
            "on the Pi.")

    def __init__(self, mac, channel):
        self._mac, self._channel = mac, channel
        self._sock = None

    def connect(self):
        import bluetooth
        sock = bluetooth.BluetoothSocket(bluetooth.RFCOMM)
        sock.settimeout(5)          # connect step only
        sock.connect((self._mac, self._channel))
        sock.settimeout(1)          # stream recv — keeps shutdown snappy
        self._sock = sock

    def recv(self, n):
        return self._sock.recv(n)

    def close(self):
        if self._sock is not None:
            try:
                self._sock.close()
            except Exception:
                pass
            self._sock = None


class _CtypesBthTransport:
    """Windows fallback (experimental): AF_BTH RFCOMM via ctypes Winsock.

    Only reached if pybluez2 failed to import in the frozen bundle — the
    CI build makes pybluez2 import a hard gate, so this is insurance.
    """
    name = "ctypes-afbth (experimental)"
    hint = ("pybluez2 unavailable — using the experimental ctypes "
            "transport. Pair 'Pi-Health' once in Windows Bluetooth "
            "settings first.")

    def __init__(self, mac, channel):
        self._mac, self._channel = mac, channel
        self._sock = None

    def connect(self):
        import ctypes
        from ctypes import wintypes
        ws2 = ctypes.windll.ws2_32

        class SOCKADDR_BTH(ctypes.Structure):
            _fields_ = [
                ("addressFamily", wintypes.USHORT),
                ("btAddr", ctypes.c_uint64),
                ("serviceClassId", ctypes.c_ubyte * 16),
                ("port", wintypes.ULONG),
            ]

        # btAddr = MAC bytes in reverse order
        parts = [int(x, 16) for x in self._mac.split(":")]
        bt_addr = 0
        for b in reversed(parts):
            bt_addr = (bt_addr << 8) | b

        sa = SOCKADDR_BTH()
        sa.addressFamily = 32          # AF_BTH
        sa.btAddr = bt_addr
        sa.port = self._channel        # channel as port; GUID zeroed

        fd = ws2.socket(32, 1, 3)      # AF_BTH, SOCK_STREAM, BTHPROTO_RFCOMM
        if fd == -1:
            raise OSError("winsock socket() failed for AF_BTH")
        try:
            rc = ws2.connect(fd, ctypes.byref(sa), ctypes.sizeof(sa))
            if rc != 0:
                raise OSError(f"winsock connect failed (rc={rc})")
        except Exception:
            ws2.closesocket(fd)
            raise
        sock = socket.socket(fileno=fd)
        sock.settimeout(1)
        self._sock = sock

    def recv(self, n):
        return self._sock.recv(n)

    def close(self):
        if self._sock is not None:
            try:
                self._sock.close()
            except Exception:
                pass
            self._sock = None


class _AfBluetoothTransport:
    """Linux: direct RFCOMM socket — needs a Python built with BlueZ
    support (distro Pythons have it; CI/frozen builds usually do not)."""
    name = "socket"
    hint = ("Pair the Pi once with: bluetoothctl pair <MAC> && "
            "bluetoothctl trust <MAC>")

    def __init__(self, mac, channel):
        self._mac, self._channel = mac, channel
        self._sock = None

    def connect(self):
        sock = socket.socket(socket.AF_BLUETOOTH, socket.SOCK_STREAM,
                             socket.BTPROTO_RFCOMM)
        sock.settimeout(5)
        sock.connect((self._mac, self._channel))
        sock.settimeout(1)
        self._sock = sock

    def recv(self, n):
        return self._sock.recv(n)

    def close(self):
        if self._sock is not None:
            try:
                self._sock.close()
            except Exception:
                pass
            self._sock = None


class _RfcommDevTransport:
    """Linux fallback: read the BlueZ rfcomm serial device.

    Used by the frozen Linux bundle (its Python has no AF_BLUETOOTH).
    The user runs `sudo rfcomm connect hci0 <MAC> 1` once in a terminal —
    the hint carries the exact command.
    """
    name = "rfcomm"

    def __init__(self, mac, channel, device):
        self._mac, self._channel, self._dev = mac, channel, device
        self._file = None

    @property
    def hint(self):
        return (f"Run once in a terminal, then press Connect: "
                f"sudo rfcomm connect hci0 {self._mac} {self._channel}")

    def connect(self):
        if not os.path.exists(self._dev):
            raise OSError(f"{self._dev} not present — see the hint above")
        self._file = open(self._dev, "rb", buffering=0)

    def recv(self, n):
        readable, _, _ = select.select([self._file], [], [], 1.0)
        if not readable:
            # No data this tick — raise timeout (same convention as
            # socket transports) so the stream loop keeps polling.
            raise socket.timeout("no data on rfcomm device")
        return self._file.read(n)

    def close(self):
        if self._file is not None:
            try:
                self._file.close()
            except Exception:
                pass
            self._file = None


# ------------------------------------------------------------------ receiver

class BluetoothReceiver:
    """Threaded SPP receiver with a connect state machine and a
    thread-safe snapshot for the UI thread.

    Thread entry: run() — started via News2App._launch_sensor (daemon
    thread, joined on shutdown). Public API below is all lock-guarded.
    """

    name = "bluetooth_receiver"

    def __init__(self, shutdown_event, mac=None, save_mac=None,
                 transport=None, connect_retries=BT_CONNECT_RETRIES,
                 retry_delay_s=BT_RETRY_DELAY_S,
                 retry_cycle_s=BT_RETRY_CYCLE_S,
                 history_max=BT_HISTORY_MAX, rfcomm_dev=BT_RFCOMM_DEV,
                 channel=BT_RFCOMM_CHAN, on_payload=None):
        self.shutdown_event = shutdown_event
        self._mac = (mac or BT_PI_MAC).upper()
        self._save_mac = save_mac
        self._on_payload = on_payload  # called per parsed line (any thread)
        self._injected_transport = transport
        self._connect_retries = connect_retries
        self._retry_delay_s = retry_delay_s
        self._retry_cycle_s = retry_cycle_s
        self._history_max = history_max
        self._rfcomm_dev = rfcomm_dev
        self._channel = channel

        self._lock = threading.Lock()
        self._wake_event = threading.Event()   # reconnect requests
        self._paused = False                   # user hit Disconnect
        self._state = STATE_DISCONNECTED
        self._transport_name = None
        self._attempt = 0
        self._last_error = None
        self._stream_error = None   # why the last stream dropped
        self._hint = None
        self._last_good_ts = None
        self._payload = None
        self._history = deque(maxlen=self._history_max)

    # ---- thread loop ----------------------------------------------------

    def _make_transport(self):
        if self._injected_transport is not None:
            return self._injected_transport
        mac = self._mac
        import sys
        if sys.platform.startswith("win"):
            # Primary: stdlib ctypes AF_BTH (no third-party dependency).
            # pybluez2 (if installed) is probed — its master RFCOMM socket
            # raises KeyError on Windows, so the probe decides, not the
            # import (which succeeds even when sockets are unusable).
            try:
                import bluetooth
                bluetooth.BluetoothSocket(bluetooth.RFCOMM)
                return _Pybluez2Transport(mac, self._channel)
            except Exception:
                return _CtypesBthTransport(mac, self._channel)
        if hasattr(socket, "AF_BLUETOOTH"):
            return _AfBluetoothTransport(mac, self._channel)
        return _RfcommDevTransport(mac, self._channel, self._rfcomm_dev)

    def _wait(self, seconds):
        """Shutdown- and wake-aware sleep. Returns True on shutdown."""
        end = time.monotonic() + seconds
        while True:
            if self.shutdown_event.is_set():
                return True
            if self._wake_event.is_set():
                self._wake_event.clear()
                return False  # reconnect requested — try now
            remaining = end - time.monotonic()
            if remaining <= 0:
                return False
            time.sleep(min(0.2, remaining))

    def run(self):
        while not self.shutdown_event.is_set():
            if self._paused:
                with self._lock:
                    self._state = STATE_DISCONNECTED
                    self._hint = "Paused — press Connect to resume"
                if self._wait(0.5):
                    return
                continue
            transport = self._make_transport()
            with self._lock:
                self._state = STATE_CONNECTING
                self._transport_name = transport.name
                self._attempt = 1
                self._last_error = None
                self._hint = transport.hint

            conn = None
            attempt = 1
            while attempt <= self._connect_retries \
                    and not self.shutdown_event.is_set():
                with self._lock:
                    self._attempt = attempt
                try:
                    transport.connect()
                    conn = transport
                    break
                except Exception as e:   # OSError, ImportError, ...
                    attempt += 1
                    with self._lock:
                        self._last_error = str(e)
                    if attempt > self._connect_retries:
                        break
                    print(f"[bluetooth] connect failed "
                          f"({attempt - 1}/{self._connect_retries}): {e}")
                    if self._wait(self._retry_delay_s):
                        return

            if self.shutdown_event.is_set():
                if conn is not None:
                    conn.close()
                return

            if conn is None:
                with self._lock:
                    self._state = STATE_ERROR
                    # Prefer the stream-drop reason over the last connect
                    # refusal — it explains WHY we ended up here.
                    if self._stream_error:
                        self._last_error = self._stream_error
                print(f"[bluetooth] giving up after {self._connect_retries} "
                      "attempts — auto-retrying later")
                if self._wait(self._retry_cycle_s):
                    return
                continue

            # Connected — persist the MAC and stream
            if self._save_mac is not None:
                try:
                    self._save_mac(self._mac)
                except Exception:
                    pass
            with self._lock:
                self._state = STATE_CONNECTED
                self._last_error = None
                self._stream_error = None
            print(f"[bluetooth] connected via {transport.name}")

            buffer = b""
            while not self.shutdown_event.is_set():
                if self._paused:
                    break  # user hit Disconnect — drop the link
                try:
                    data = conn.recv(1024)
                except socket.timeout:
                    continue  # 1s idle tick — keep the link, retry
                except OSError as e:
                    with self._lock:
                        self._last_error = str(e)
                        self._stream_error = str(e)
                    break
                if not data:
                    # b"" = EOF: the Pi closed the link
                    with self._lock:
                        self._last_error = "link closed by the Pi"
                        self._stream_error = "link closed by the Pi"
                    break
                buffer += data
                while b"\n" in buffer:
                    line, buffer = buffer.split(b"\n", 1)
                    self._feed_line(line)

            conn.close()
            with self._lock:
                self._state = STATE_DISCONNECTED
            print("[bluetooth] disconnected — restarting connect cycle")
            # Brief pause so an instantly-closing peer can't spin the loop
            if self._wait(0.5):
                return

    # ---- parsing --------------------------------------------------------

    def _feed_line(self, line_bytes):
        try:
            raw = json.loads(line_bytes.decode("utf-8", "replace"))
        except Exception:
            return
        if not isinstance(raw, dict):
            return
        payload = {
            "time": raw.get("time"),
            "ambient_c": _to_float(raw.get("ambient_c")),
            "human_c": _to_float(raw.get("human_c")),
            "human_f": _to_float(raw.get("human_f")),
            "status": raw.get("status")
                      if raw.get("status") in _STATUS_VALUES else None,
            "spo2": _to_int(raw.get("spo2")),
            "hr": _to_int(raw.get("hr")),
            # Future Pi keys — carried today so the Pi can add them with no
            # receiver change (mirrors bt_receive.py's tolerant extraction).
            "respiratory_rate": _to_float(raw.get("respiratory_rate")),
            "humidity_rh": _to_float(raw.get("humidity_rh")),
            # Unknown future keys ride along untouched (tolerance/carrying).
            "extra": {k: v for k, v in raw.items() if k not in _FIXED_KEYS},
        }
        with self._lock:
            self._payload = payload
            self._history.append(payload)
            self._last_good_ts = time.time()
        if self._on_payload is not None:
            try:
                self._on_payload(payload)
            except Exception:
                pass  # display-side callbacks must never kill the stream

    # ---- public API -----------------------------------------------------

    def snapshot(self):
        """Thread-safe copy of the receiver state for the UI thread."""
        with self._lock:
            return {
                "state": self._state,
                "transport": self._transport_name,
                "mac": self._mac,
                "attempt": self._attempt,
                "last_error": self._last_error,
                "hint": self._hint,
                "last_good_ts": self._last_good_ts,
                "payload": dict(self._payload) if self._payload else None,
                "history": list(self._history),
            }

    def get_latest(self):
        with self._lock:
            return dict(self._payload) if self._payload else None

    def get_history(self):
        with self._lock:
            return list(self._history)

    def set_mac(self, mac):
        """Validate and store a new target MAC. Takes effect on the next
        connect attempt. Returns True when accepted."""
        mac = (mac or "").strip().upper()
        if not _MAC_RE.match(mac):
            return False
        with self._lock:
            self._mac = mac
        if self._save_mac is not None:
            try:
                self._save_mac(mac)
            except Exception:
                pass
        self._wake_event.set()
        return True

    def request_reconnect(self):
        """Restart the connect cycle now."""
        self._paused = False
        self._wake_event.set()

    def set_paused(self, paused):
        """Disconnect (pause) / resume the auto-connect loop."""
        self._paused = bool(paused)
        self._wake_event.set()


def _to_float(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _to_int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None
