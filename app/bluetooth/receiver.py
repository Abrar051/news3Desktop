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


_WSA_ERRORS = {
    10013: "permission denied — run as the user that paired the device",
    10048: "address in use — another app holds the RFCOMM channel",
    10049: "address not available — device not paired with Windows",
    10050: "Bluetooth network is down — check the adapter",
    10060: "connect timed out — is bt_transmit.py running on the Pi "
           "(and is the channel free)?",
    10061: "connection refused — the Pi's RFCOMM channel is busy with "
           "another client, or bt_transmit.py is not running",
    10064: "host down — the Pi is unreachable / not paired",
    10065: "no route to host — the Pi is out of range or powered off",
}

_FIONBIO = 0x8004667E          # ioctlsocket flag for non-blocking mode
_WSAEWOULDBLOCK = 10035        # expected while a non-blocking connect runs


class _CtypesBthTransport:
    """Windows transport: AF_BTH RFCOMM via ctypes Winsock (stdlib only).

    Used when pybluez2 is unavailable (the frozen bundle ships without it
    — PyPI has no cp313 wheels and its master RFCOMM socket is broken on
    Windows).  Connect is non-blocking with a 5 s wait so an unreachable
    Pi surfaces a real WSA error instead of hanging the receiver thread.
    """
    name = "ctypes-afbth"
    hint = ("Pair 'Pi-Health' once in Windows Bluetooth settings (with "
            "bt_transmit.py running on the Pi), and make sure no other "
            "machine is already connected to the Pi's channel.")

    def __init__(self, mac, channel):
        self._mac, self._channel = mac, channel
        self._sock = None

    def connect(self):
        import ctypes
        import select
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

        def _close():
            ws2.closesocket(fd)

        try:
            # Non-blocking connect so an unreachable Pi can't hang the
            # receiver thread forever (Winsock RFCOMM connects can block
            # for minutes in blocking mode).
            one = ctypes.c_ulong(1)
            zero = ctypes.c_ulong(0)
            if ws2.ioctlsocket(fd, ctypes.c_ulong(_FIONBIO),
                               ctypes.byref(one)) != 0:
                raise OSError("winsock ioctlsocket(FIONBIO) failed")
            rc = ws2.connect(fd, ctypes.byref(sa), ctypes.sizeof(sa))
            if rc != 0 and ws2.WSAGetLastError() != _WSAEWOULDBLOCK:
                code = ws2.WSAGetLastError()
                _maybe_authenticate(self._mac, code)
                raise OSError(_wsa_error_with_device(self._mac, code))

            sock = socket.socket(fileno=fd)
            try:
                if rc != 0:
                    # Connect in progress — wait up to 5 s for completion
                    _, writable, errored = select.select(
                        [], [sock], [sock], 5.0)
                    if not writable:
                        code = 10060
                        _maybe_authenticate(self._mac, code)
                        raise OSError(
                            _wsa_error_with_device(self._mac, code))
                    if errored:
                        try:
                            err = sock.getsockopt(socket.SOL_SOCKET,
                                                  socket.SO_ERROR)
                            if err:
                                code = err
                                _maybe_authenticate(self._mac, code)
                                raise OSError(
                                    _wsa_error_with_device(self._mac, code))
                        except OSError as e:
                            # getsockopt(SO_ERROR) raises with the WSA code
                            # as errno when a pending error exists
                            if e.errno:
                                code = e.errno
                                _maybe_authenticate(self._mac, code)
                                raise OSError(
                                    _wsa_error_with_device(self._mac, code)
                                ) from None
                            raise
                # Back to blocking mode for the stream reads
                if ws2.ioctlsocket(fd, ctypes.c_ulong(_FIONBIO),
                                   ctypes.byref(zero)) != 0:
                    raise OSError("winsock ioctlsocket(FIONBIO reset) failed")
            except Exception:
                sock.detach()          # keep _close() from double-closing
                raise
        except Exception:
            _close()
            raise

        sock.settimeout(1)             # stream recv — keeps shutdown snappy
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


def _wsa_error(code):
    """Human-readable message for a WSA error code."""
    msg = _WSA_ERRORS.get(code)
    if msg:
        return f"winsock: {msg} (WSA {code})"
    return f"winsock connect failed (WSA {code})"


# ---------------------------------------------------------------------
# Windows Bluetooth device info (bthprops.cpl) — used to diagnose why a
# connect failed and to pop the pairing dialog for unauthenticated
# devices.  All calls are guarded: any failure returns None and the
# caller falls back to the plain WSA message.
# ---------------------------------------------------------------------
_auth_attempted = {"flag": False}   # pop the pairing dialog at most once/run


def _find_bt_device(mac):
    """Look up a paired device in Windows' Bluetooth cache by MAC.

    Returns {"name", "connected", "remembered", "authenticated"} or None.
    """
    import ctypes
    from ctypes import wintypes

    class _SYSTEMTIME(ctypes.Structure):
        _fields_ = [("wYear", wintypes.WORD), ("wMonth", wintypes.WORD),
                    ("wDayOfWeek", wintypes.WORD), ("wDay", wintypes.WORD),
                    ("wHour", wintypes.WORD), ("wMinute", wintypes.WORD),
                    ("wSecond", wintypes.WORD),
                    ("wMilliseconds", wintypes.WORD)]

    class _BTH_DEVICE_INFO(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD),
            ("Address", ctypes.c_ulonglong),
            ("ulClassofDevice", wintypes.ULONG),
            ("fConnected", wintypes.BOOL),
            ("fRemembered", wintypes.BOOL),
            ("fAuthenticated", wintypes.BOOL),
            ("stLastSeen", _SYSTEMTIME),
            ("stLastUsed", _SYSTEMTIME),
            ("szName", wintypes.WCHAR * 248),
        ]

    class _BTH_SEARCH_PARAMS(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD),
            ("fReturnAuthenticated", wintypes.BOOL),
            ("fReturnRemembered", wintypes.BOOL),
            ("fReturnUnknown", wintypes.BOOL),
            ("fReturnConnected", wintypes.BOOL),
            ("fIssueInquiry", wintypes.BOOL),
            ("cTimeoutMultiplier", wintypes.UCHAR),
            ("hRadio", ctypes.c_void_p),
        ]

    bthprops = ctypes.windll.bthprops
    bthprops.BluetoothFindFirstDevice.restype = ctypes.c_void_p
    bthprops.BluetoothFindNextDevice.restype = wintypes.BOOL
    bthprops.BluetoothFindDeviceClose.restype = wintypes.BOOL

    params = _BTH_SEARCH_PARAMS()
    params.dwSize = ctypes.sizeof(params)
    params.fReturnAuthenticated = True
    params.fReturnRemembered = True
    params.fReturnUnknown = True
    params.fReturnConnected = True
    params.fIssueInquiry = False
    params.cTimeoutMultiplier = 0

    info = _BTH_DEVICE_INFO()
    info.dwSize = ctypes.sizeof(info)

    target = int(mac.replace(":", ""), 16)
    handle = bthprops.BluetoothFindFirstDevice(ctypes.byref(params),
                                               ctypes.byref(info))
    if not handle:
        return None
    try:
        while True:
            if info.Address == target:
                return {"name": info.szName,
                        "connected": bool(info.fConnected),
                        "remembered": bool(info.fRemembered),
                        "authenticated": bool(info.fAuthenticated)}
            if not bthprops.BluetoothFindNextDevice(handle, ctypes.byref(info)):
                return None
    finally:
        bthprops.BluetoothFindDeviceClose(handle)


def _authenticate_bt_device(mac):
    """Pop Windows' pairing dialog for an unauthenticated paired device.

    Called at most once per app run so the receiver's retry loops can't
    spam dialogs.  Returns True if the dialog was shown.
    """
    if _auth_attempted["flag"]:
        return False
    _auth_attempted["flag"] = True

    import ctypes
    from ctypes import wintypes

    class _SYSTEMTIME(ctypes.Structure):
        _fields_ = [("wYear", wintypes.WORD), ("wMonth", wintypes.WORD),
                    ("wDayOfWeek", wintypes.WORD), ("wDay", wintypes.WORD),
                    ("wHour", wintypes.WORD), ("wMinute", wintypes.WORD),
                    ("wSecond", wintypes.WORD),
                    ("wMilliseconds", wintypes.WORD)]

    class _BTH_DEVICE_INFO(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD),
            ("Address", ctypes.c_ulonglong),
            ("ulClassofDevice", wintypes.ULONG),
            ("fConnected", wintypes.BOOL),
            ("fRemembered", wintypes.BOOL),
            ("fAuthenticated", wintypes.BOOL),
            ("stLastSeen", _SYSTEMTIME),
            ("stLastUsed", _SYSTEMTIME),
            ("szName", wintypes.WCHAR * 248),
        ]

    bthprops = ctypes.windll.bthprops
    bthprops.BluetoothGetDeviceInfo.restype = wintypes.DWORD

    info = _BTH_DEVICE_INFO()
    info.dwSize = ctypes.sizeof(info)
    info.Address = int(mac.replace(":", ""), 16)
    if bthprops.BluetoothGetDeviceInfo(None, ctypes.byref(info)) != 0:
        return False
    if info.fAuthenticated:
        return False
    bthprops.BluetoothAuthenticateDevice.restype = wintypes.DWORD
    bthprops.BluetoothAuthenticateDevice(
        None, None, ctypes.byref(info), ctypes.c_wchar_p("0000"), 4)
    return True


def _maybe_authenticate(mac, code):
    """On an unauthenticated-device error, pop Windows' pairing dialog
    once (best-effort — failures are silent)."""
    if code != 10049:
        return
    try:
        _authenticate_bt_device(mac)
    except Exception:
        pass


def _wsa_error_with_device(mac, code):
    """WSA error message enriched with Windows' view of the pairing."""
    base = _wsa_error(code)
    if code not in (10049, 10060, 10064, 10065):
        return base
    try:
        dev = _find_bt_device(mac)
    except Exception:
        dev = None
    if dev is None:
        return (f"{base} — device not found in Windows' Bluetooth list "
                f"(wrong MAC? pair 'Pi-Health' first)")
    if not dev["authenticated"]:
        return (f"{base} — Windows knows '{dev['name']}' but the pairing "
                f"is NOT authenticated: re-pair it, or accept the pairing "
                f"dialog the app is opening")
    if not dev["remembered"]:
        return (f"{base} — '{dev['name']}' is not remembered/paired on "
                f"this Windows account (app running as a different user?)")
    return f"{base} — '{dev['name']}' is paired and authenticated"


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
