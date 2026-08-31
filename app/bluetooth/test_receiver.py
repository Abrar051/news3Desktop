#!/usr/bin/env python3
"""Self-test for the Bluetooth receiver state machine (no hardware).

Run:  python -m app.bluetooth.test_receiver   (prints OK / FAILED)

Covers: JSON parsing + coercion, partial/malformed lines, mid-stream
errors -> retry -> error state, shutdown responsiveness, set_mac
validation + persistence callback, history cap, reconnect wake-up.
Uses an injected FakeTransport — no real Bluetooth involved.
"""

import socket
import threading
import time

from app.bluetooth.receiver import (
    BluetoothReceiver, STATE_CONNECTED, STATE_CONNECTING, STATE_ERROR,
    STATE_DISCONNECTED,
)

_FAILURES = 0


class FakeTransport:
    """Scripted transport. recv() pops from a scripted list
    (bytes | exception), then returns b"". connect() consumes
    connect_results per call — None = succeed, Exception = raise;
    the LAST entry repeats forever."""

    name = "fake"
    hint = "fake pairing hint"

    def __init__(self, script=(), connect_results=(None,), idle=False):
        self._script = list(script)
        self._connect_results = list(connect_results)
        self._connects = 0
        self._idle = idle      # True: script exhaustion = open link, no data
        self.connected = False
        self.closed = False

    def connect(self):
        outcome = self._connect_results[
            min(self._connects, len(self._connect_results) - 1)]
        self._connects += 1
        if isinstance(outcome, Exception):
            raise outcome
        self.connected = True

    def recv(self, n):
        if self._script:
            item = self._script.pop(0)
            if isinstance(item, Exception):
                raise item
            return item
        if self._idle:
            raise socket.timeout("idle")  # open link, no data this tick
        return b""  # EOF

    def close(self):
        self.closed = True


def wait_for(cond, timeout=3.0, tick=0.02):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(tick)
    return cond()


def _start(rx, shutdown):
    t = threading.Thread(target=rx.run, daemon=True)
    t.start()
    return t


def test_parsing_and_history():
    line = (b'{"time": "10:00:00", "ambient_c": 22.5, "human_c": 36.6, '
            b'"human_f": 97.9, "status": "Normal", "spo2": 98, "hr": 72}\n')
    # split one JSON line across two recv chunks (buffer reassembly)
    split = line.split(b'"spo2"', 1)
    transport = FakeTransport(script=[
        b'not json\n',
        b'[1, 2, 3]\n',                    # non-dict — skipped
        split[0],                          # first half of the line
        b'"spo2"' + split[1] + b"bad line with \xff\xfe\n" + line + line,
    ])
    received = []
    shutdown = threading.Event()
    rx = BluetoothReceiver(shutdown, transport=transport,
                           connect_retries=2, retry_delay_s=0.05,
                           retry_cycle_s=0.1, history_max=100,
                           on_payload=received.append)
    t = _start(rx, shutdown)
    ok = wait_for(lambda: len(rx.get_history()) >= 3)
    shutdown.set()
    t.join(2)
    assert ok, "expected 3 parsed lines"
    hist = rx.get_history()
    assert len(hist) == 3, f"history has {len(hist)} rows"
    last = hist[-1]
    assert last["time"] == "10:00:00"
    assert last["ambient_c"] == 22.5 and isinstance(last["ambient_c"], float)
    assert last["spo2"] == 98 and isinstance(last["spo2"], int)
    assert last["status"] == "Normal"
    assert last["hr"] == 72
    # malformed rows were skipped, not appended
    assert all(h["time"] == "10:00:00" for h in hist)
    # on_payload fired once per parsed line, with the same dicts
    assert len(received) == 3, f"on_payload fired {len(received)} times"
    assert received[-1]["hr"] == 72 and received[-1]["spo2"] == 98
    print("  OK parsing + coercion + partial-line reassembly + on_payload")


def test_midstream_error_retries_then_error():
    transport = FakeTransport(
        script=[b'{"time": "x", "spo2": 97, "hr": 60}\n', OSError("boom")],
        connect_results=(None, OSError("fake connect refused")))
    shutdown = threading.Event()
    rx = BluetoothReceiver(shutdown, transport=transport,
                           connect_retries=2, retry_delay_s=0.05,
                           retry_cycle_s=0.1)
    t = _start(rx, shutdown)
    ok = wait_for(lambda: rx.snapshot()["state"] == STATE_ERROR)
    shutdown.set()
    t.join(2)
    assert ok, "expected ERROR state after giving up"
    snap = rx.snapshot()
    assert snap["last_error"] == "boom", snap["last_error"]
    assert snap["hint"] == "fake pairing hint"
    assert transport.closed, "transport was closed after stream failure"
    print("  OK mid-stream error -> retries -> ERROR + hint + close")


def test_shutdown_during_backoff():
    transport = FakeTransport(connect_results=(OSError("nope"),))
    shutdown = threading.Event()
    rx = BluetoothReceiver(shutdown, transport=transport,
                           connect_retries=3, retry_delay_s=5,
                           retry_cycle_s=5)
    t = _start(rx, shutdown)
    time.sleep(0.2)
    shutdown.set()
    t.join(1.5)
    assert not t.is_alive(), "receiver did not exit within 1.5s of shutdown"
    print("  OK shutdown-responsive during backoff")


def test_set_mac_validation_and_save():
    saved = []
    shutdown = threading.Event()
    rx = BluetoothReceiver(shutdown, mac="98:fe:54:09:5f:90",
                           save_mac=saved.append)
    assert rx.set_mac("12:34:56:78:9a:bc") is True
    assert saved == ["12:34:56:78:9A:BC"], saved
    assert rx.set_mac("not-a-mac") is False
    assert rx.set_mac("") is False
    assert saved == ["12:34:56:78:9A:BC"]  # unchanged
    assert rx.snapshot()["mac"] == "12:34:56:78:9A:BC"
    print("  OK set_mac validation + uppercase + save callback")


def test_future_payload_keys_tolerated():
    """The Pi will add respiratory_rate/humidity_rh later — the parser
    must carry them when present and yield None when absent, with any
    unknown keys preserved under 'extra'."""
    shutdown = threading.Event()
    rx = BluetoothReceiver(shutdown, transport=FakeTransport(
        connect_results=(OSError("nope"),)), history_max=10)
    rx._feed_line(b'{"time": "x", "spo2": 97, "hr": 60, '
                  b'"respiratory_rate": 14.5, "humidity_rh": 61.2, '
                  b'"bogus_key": 1}\n')
    latest = rx.get_latest()
    assert latest["respiratory_rate"] == 14.5, latest["respiratory_rate"]
    assert isinstance(latest["respiratory_rate"], float)
    assert latest["humidity_rh"] == 61.2, latest["humidity_rh"]
    assert latest["extra"] == {"bogus_key": 1}, latest["extra"]
    rx._feed_line(b'{"time": "y", "spo2": 96, "hr": 61}\n')
    latest = rx.get_latest()
    assert latest["respiratory_rate"] is None
    assert latest["humidity_rh"] is None
    assert latest["extra"] == {}, latest["extra"]
    print("  OK future payload keys tolerated (respiratory_rate/humidity_rh/extra)")


def test_history_cap():
    shutdown = threading.Event()
    rx = BluetoothReceiver(shutdown, transport=FakeTransport(
        connect_results=(OSError("nope"),)), history_max=5)
    for i in range(20):
        rx._feed_line(f'{{"time": "{i}", "spo2": 99, "hr": {i}}}'.encode())
    hist = rx.get_history()
    assert len(hist) == 5, f"cap failed: {len(hist)}"
    assert hist[-1]["time"] == "19" and hist[0]["time"] == "15"
    print("  OK history capped at 5")


def test_request_reconnect_wakes_cycle_wait():
    transport = FakeTransport(connect_results=(OSError("nope"),))
    shutdown = threading.Event()
    rx = BluetoothReceiver(shutdown, transport=transport,
                           connect_retries=1, retry_delay_s=0.05,
                           retry_cycle_s=10)
    t = _start(rx, shutdown)
    ok = wait_for(lambda: rx.snapshot()["state"] == STATE_ERROR)
    assert ok, "expected ERROR state"
    connects_before = transport._connects
    rx.request_reconnect()
    # A new connect attempt within 1s proves the 10s cycle wait was
    # woken (CONNECTING itself lasts microseconds with an instant-fail
    # transport and cannot be polled reliably).
    ok = wait_for(lambda: transport._connects > connects_before, timeout=1.0)
    shutdown.set()
    t.join(2)
    assert ok, "reconnect request did not wake the 10s cycle wait"
    print("  OK request_reconnect wakes the retry-cycle wait")


def test_connected_state_reported():
    transport = FakeTransport(
        script=[b'{"time": "1", "spo2": 99, "hr": 1}\n'], idle=True)
    shutdown = threading.Event()
    rx = BluetoothReceiver(shutdown, transport=transport,
                           connect_retries=2, retry_delay_s=0.05,
                           retry_cycle_s=0.1)
    t = _start(rx, shutdown)
    ok = wait_for(lambda: rx.snapshot()["state"] == STATE_CONNECTED)
    shutdown.set()
    t.join(2)
    assert ok, "expected CONNECTED state"
    assert transport.connected
    print("  OK connected state reported")


def test_pause_and_resume():
    transport = FakeTransport(idle=True)
    shutdown = threading.Event()
    rx = BluetoothReceiver(shutdown, transport=transport,
                           connect_retries=1, retry_delay_s=0.05,
                           retry_cycle_s=0.1)
    t = _start(rx, shutdown)
    ok = wait_for(lambda: rx.snapshot()["state"] == STATE_CONNECTED)
    assert ok, "expected CONNECTED before pause"
    rx.set_paused(True)
    ok = wait_for(lambda: rx.snapshot()["state"] == STATE_DISCONNECTED)
    assert ok, "expected DISCONNECTED after pause"
    assert "Paused" in rx.snapshot()["hint"]
    connects = transport._connects
    time.sleep(0.3)  # paused — no new connect attempts
    assert transport._connects == connects, "paused receiver kept connecting"
    rx.set_paused(False)
    ok = wait_for(lambda: transport._connects > connects, timeout=1.0)
    shutdown.set()
    t.join(2)
    assert ok, "resume did not restart the connect cycle"
    print("  OK pause/resume stops and restarts the connect loop")


if __name__ == "__main__":
    print("BluetoothReceiver self-test:")
    test_parsing_and_history()
    test_midstream_error_retries_then_error()
    test_shutdown_during_backoff()
    test_set_mac_validation_and_save()
    test_future_payload_keys_tolerated()
    test_history_cap()
    test_request_reconnect_wakes_cycle_wait()
    test_connected_state_reported()
    test_pause_and_resume()
    print("OK — all BluetoothReceiver tests passed")
