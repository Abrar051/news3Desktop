"""Bluetooth Pi-Health SPP payload -> standard SensorRegistry keys.

In Bluetooth mode the desktop has no local sensors; the bridge translates
the receiver's per-second payload into the same registry dicts the I2C
sensors would produce — max30102 (HR/SpO2), mlx90614 (body/ambient temp),
bme280 (humidity/RR placeholders) — so every downstream consumer (logging,
dashboard, graphs, Telegram, Baymax, PPG agent, web API) keeps reading the
standard keys unchanged. bluetooth_spp is also written for the dashboard
"• BT" markers and the /live API.

Pure functions only: no threads, no Tk. The caller (app.py's 1 Hz tick on
the main thread) applies the returned dicts with registry.update().
"""

import time

from app.bluetooth.receiver import STATE_CONNECTED
from app.config.settings import BT_STALE_S

_STALE_ERROR = "Bluetooth SPP link down — awaiting reconnect"


def _vital(v):
    """Match local-sensor semantics: 0/None -> None (no valid reading)."""
    return v if isinstance(v, (int, float)) and v > 0 else None


def map_payload(payload, now=None):
    """Map a fresh receiver payload dict to {registry_key: sensor_dict}.

    Missing/None values become None in the sensor dicts (error stays None
    — data is flowing, the value is just absent).
    """
    now = time.time() if now is None else now
    hr = _vital(payload.get("hr"))
    spo2 = _vital(payload.get("spo2"))
    human_c = payload.get("human_c")
    rr = payload.get("respiratory_rate")
    return {
        "max30102": {"heart_rate": hr, "spo2": spo2,
                     "error": None, "timestamp": now},
        "mlx90614": {"temperature_c": human_c,
                     "ambient_temp_c": payload.get("ambient_c"),
                     "error": None, "timestamp": now},
        "bme280": {"temperature_c": None,          # not in the stream
                   "humidity_rh": payload.get("humidity_rh"),
                   "pressure_hpa": None,
                   "respiratory_rate": rr,
                   "breath_detected": rr is not None,
                   "breath_state": "breathing" if rr else None,
                   "error": None, "timestamp": now},
        "bluetooth_spp": {"heart_rate": hr, "spo2": spo2,
                          "temperature_c": human_c,
                          "status": payload.get("status"),
                          "extra": payload.get("extra"),
                          "error": None, "timestamp": now},
    }


def stale_updates(now=None):
    """All-None dicts with a non-None error — clears cards on disconnect."""
    now = time.time() if now is None else now
    err = {"error": _STALE_ERROR, "timestamp": now}
    return {
        "max30102": {"heart_rate": None, "spo2": None, **err},
        "mlx90614": {"temperature_c": None, "ambient_temp_c": None, **err},
        "bme280": {"temperature_c": None, "humidity_rh": None,
                   "pressure_hpa": None, "respiratory_rate": None,
                   "breath_detected": False, "breath_state": None, **err},
        "bluetooth_spp": {"heart_rate": None, "spo2": None,
                          "temperature_c": None, "status": None,
                          "extra": None, **err},
    }


def bridge_updates(payload, state, last_good_ts, had_data, now=None):
    """Decide what to publish for this tick.

    Args:
        payload:      latest parsed payload dict, or None.
        state:        receiver state string (STATE_CONNECTED etc.).
        last_good_ts: epoch float of last parsed line, or None.
        had_data:     True once at least one payload has been published.
        now:          epoch float (default: time.time()).

    Returns:
        (updates, had_data) — updates is {registry_key: sensor_dict}
        (possibly empty); had_data is the flag to carry into the next
        tick. Publishes nothing before the first payload (no error spam
        during the initial connect phase); after data has flowed,
        disconnected/stale ticks publish stale_updates() so cards clear
        and registry.error_count() climbs.
    """
    now = time.time() if now is None else now
    fresh = (state == STATE_CONNECTED and last_good_ts is not None
             and (now - last_good_ts) <= BT_STALE_S)
    if fresh and payload:
        return map_payload(payload, now=now), True
    if had_data:
        return stale_updates(now=now), True
    return {}, False
