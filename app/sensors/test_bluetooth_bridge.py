#!/usr/bin/env python3
"""Self-test for the Bluetooth -> SensorRegistry bridge (no hardware).

Run:  python -m app.sensors.test_bluetooth_bridge   (prints OK / FAILED)

Covers: payload mapping to the standard registry keys (max30102 /
mlx90614 / bme280 / bluetooth_spp), 0 -> None vital normalization,
future-key carrying, staleness clearing after data has flowed, the
no-publish-before-first-payload gate, freshness boundaries, and an
end-to-end publish through a real SensorRegistry.
"""

import time

from app.bluetooth.receiver import (
    STATE_CONNECTED, STATE_CONNECTING, STATE_DISCONNECTED,
)
from app.config.settings import BT_STALE_S
from app.sensors.bluetooth_bridge import (
    bridge_updates, map_payload, stale_updates,
)
from app.sensors.registry import SensorRegistry


class _FakeRoot:
    """Stand-in for tk.Tk — the registry only needs after()."""
    def after(self, *args, **kwargs):
        pass


FULL_PAYLOAD = {
    "time": "10:00:00", "ambient_c": 24.4, "human_c": 36.6,
    "human_f": 97.9, "status": "Normal", "spo2": 98, "hr": 72,
    "respiratory_rate": None, "humidity_rh": None, "extra": {},
}


def test_fresh_payload_maps_to_standard_keys():
    t = time.time()
    updates = map_payload(FULL_PAYLOAD, now=t)
    assert set(updates) == {"max30102", "mlx90614", "bme280", "bluetooth_spp"}
    m3 = updates["max30102"]
    assert m3["heart_rate"] == 72 and m3["spo2"] == 98 and m3["error"] is None
    assert m3["timestamp"] == t
    mlx = updates["mlx90614"]
    assert mlx["temperature_c"] == 36.6 and mlx["ambient_temp_c"] == 24.4
    bme = updates["bme280"]
    assert bme["respiratory_rate"] is None
    assert bme["temperature_c"] is None      # never ambient (Telegram fallback)
    assert bme["humidity_rh"] is None and bme["pressure_hpa"] is None
    spp = updates["bluetooth_spp"]
    assert spp["heart_rate"] == 72 and spp["temperature_c"] == 36.6
    assert spp["status"] == "Normal" and spp["error"] is None
    print("  OK fresh payload maps to standard registry keys")


def test_zero_means_no_reading():
    updates = map_payload({**FULL_PAYLOAD, "spo2": 0, "hr": 0})
    assert updates["max30102"]["heart_rate"] is None
    assert updates["max30102"]["spo2"] is None
    assert updates["max30102"]["error"] is None   # data flows, value absent
    assert updates["bluetooth_spp"]["heart_rate"] is None
    print("  OK zero vitals normalized to None (local-sensor semantics)")


def test_future_keys_carried():
    updates = map_payload({**FULL_PAYLOAD, "respiratory_rate": 14.0,
                           "humidity_rh": 61.2, "extra": {"foo": 1}})
    bme = updates["bme280"]
    assert bme["respiratory_rate"] == 14.0
    assert bme["breath_detected"] is True
    assert bme["breath_state"] == "breathing"
    assert bme["humidity_rh"] == 61.2
    assert updates["bluetooth_spp"]["extra"] == {"foo": 1}
    print("  OK future keys (respiratory_rate/humidity_rh/extra) carried")


def test_stale_after_data_clears():
    t = time.time()
    updates, had_data = bridge_updates(
        payload=None, state=STATE_DISCONNECTED, last_good_ts=None,
        had_data=True, now=t)
    assert had_data is True
    assert set(updates) == {"max30102", "mlx90614", "bme280", "bluetooth_spp"}
    for data in updates.values():
        assert data["error"] is not None, data
        assert all(v is None or isinstance(v, bool)
                   for k, v in data.items() if k not in ("error", "timestamp")), data
    assert updates["max30102"]["heart_rate"] is None
    print("  OK stale-after-data clears all four keys with error")


def test_no_publish_before_first_payload():
    updates, had_data = bridge_updates(
        payload=None, state=STATE_CONNECTING, last_good_ts=None,
        had_data=False)
    assert updates == {} and had_data is False
    # connected but no payload ever parsed yet — still silent
    updates, had_data = bridge_updates(
        payload=None, state=STATE_CONNECTED, last_good_ts=None,
        had_data=False)
    assert updates == {} and had_data is False
    print("  OK nothing published before the first payload")


def test_connected_but_stale():
    t = time.time()
    updates, had_data = bridge_updates(
        payload=FULL_PAYLOAD, state=STATE_CONNECTED,
        last_good_ts=t - BT_STALE_S - 1, had_data=True, now=t)
    assert had_data is True
    assert updates["max30102"]["error"] is not None, "expected stale-clear"
    assert updates["max30102"]["heart_rate"] is None
    print("  OK connected-but-stale clears values")


def test_fresh_boundary():
    t = time.time()
    updates, had_data = bridge_updates(
        payload=FULL_PAYLOAD, state=STATE_CONNECTED,
        last_good_ts=t - 1, had_data=True, now=t)
    assert had_data is True
    assert updates["max30102"]["error"] is None
    assert updates["max30102"]["heart_rate"] == 72
    print("  OK fresh payload inside the staleness window maps normally")


def test_end_to_end_registry_publish():
    reg = SensorRegistry(_FakeRoot())
    t = time.time()
    updates, had_data = bridge_updates(
        payload=FULL_PAYLOAD, state=STATE_CONNECTED,
        last_good_ts=t, had_data=False, now=t)
    assert had_data is True
    for key, data in updates.items():
        reg.update(key, data)
    snap = reg.read_all()
    assert snap["max30102"]["heart_rate"] == 72
    assert snap["mlx90614"]["temperature_c"] == 36.6
    assert reg.error_count("max30102") == 0
    # stale tick -> error counts climb
    updates, had_data = bridge_updates(
        payload=None, state=STATE_DISCONNECTED, last_good_ts=t,
        had_data=True, now=t + BT_STALE_S + 1)
    for key, data in updates.items():
        reg.update(key, data)
    assert reg.error_count("max30102") == 1
    assert reg.read("max30102")["heart_rate"] is None
    print("  OK end-to-end publish through SensorRegistry + error counting")


if __name__ == "__main__":
    print("bluetooth_bridge self-test:")
    test_fresh_payload_maps_to_standard_keys()
    test_zero_means_no_reading()
    test_future_keys_carried()
    test_stale_after_data_clears()
    test_no_publish_before_first_payload()
    test_connected_but_stale()
    test_fresh_boundary()
    test_end_to_end_registry_publish()
    print("OK — all bluetooth_bridge tests passed")
