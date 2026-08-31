"""SocketIO event handlers — real-time dashboard data push.

A background thread polls the database every 3 seconds and emits
a consolidated ``dashboard_update`` event to all connected clients.
"""

import time
import threading
import json
import urllib.request
from datetime import datetime, timezone

REGISTRY_URL = "http://127.0.0.1:5001"


def _fetch_registry_snapshot():
    """Fetch live sensor data from the Tkinter app's registry endpoint."""
    try:
        req = urllib.request.urlopen(REGISTRY_URL, timeout=1)
        return json.loads(req.read())
    except Exception:
        return None


def _extract_registry_vitals(reg):
    """Pull vitals from a registry snapshot dict.

    Returns None for values when the sensor has an error or the value
    is nonsensical (e.g. HR=0 means no finger on MAX30102).
    """
    if not reg:
        return None
    bme = reg.get("bme280", {}) or {}
    mlx = reg.get("mlx90614", {}) or {}
    max3 = reg.get("max30102", {}) or {}
    mbp = reg.get("manual_bp", {}) or {}
    mox = reg.get("manual_oxygen", {}) or {}
    acv = reg.get("acvpu", {}) or {}

    def safe(sensor_dict, key, allow_zero=True):
        if not sensor_dict or sensor_dict.get("error"):
            return None
        val = sensor_dict.get(key)
        if val is None:
            return None
        if not allow_zero and val == 0:
            return None
        return val

    hr = safe(max3, "heart_rate", allow_zero=False)
    spo2 = safe(max3, "spo2", allow_zero=False)
    temp = safe(mlx, "temperature_c")
    if temp is None:
        temp = safe(bme, "temperature_c")
    rr = safe(bme, "respiratory_rate")
    bp = safe(mbp, "value")
    acvpu_code = safe(acv, "value")
    acvpu_label = safe(acv, "label")
    o2 = safe(mox, "value")

    return {
        "heart_rate": hr, "spo2": spo2,
        "temperature_c": temp, "respiratory_rate": rr,
        "systolic_bp": bp,
        "acvpu_code": acvpu_code, "acvpu_label": acvpu_label,
        "air_or_oxygen": o2,
    }


def start_broadcast_loop(socketio, db, shutdown_event, interval_s=5.0):
    """Start a daemon thread that polls the DB and broadcasts updates."""

    def _loop():
        last_snapshot = None
        while not shutdown_event.is_set():
            try:
                snapshot = _build_snapshot(db)
                if snapshot and snapshot != last_snapshot:
                    last_snapshot = snapshot
                    socketio.emit("dashboard_update", snapshot)
            except Exception as e:
                print(f"[socketio] broadcast error: {e}")
            for _ in range(int(interval_s * 10)):
                if shutdown_event.is_set():
                    break
                time.sleep(0.1)

    t = threading.Thread(target=_loop, name="socketio_broadcast", daemon=True)
    t.start()
    return t


def _build_snapshot(db):
    # --- Try live registry first ---
    live = _fetch_registry_snapshot()
    readings = db.query_readings(limit=1)
    latest = readings[0] if readings else None
    risk_rows = db.query_risk_scores(limit=1)
    risk = risk_rows[0] if risk_rows else None
    ppg_rows = db.query_ppg_features(limit=1)
    ppg = ppg_rows[0] if ppg_rows else None
    adherence = db.get_todays_medicine_stats()

    # Merge: live registry wins. DB only used when registry is down.
    registry_up = live is not None
    def v(key, live_dict=None, db_row=None):
        lv = (live_dict or {}).get(key)
        if lv is not None:
            return lv
        if not registry_up:
            return (db_row or {}).get(key) if db_row else None
        return None  # registry up but value missing

    live_v = _extract_registry_vitals(live) if live else None
    db_row = dict(latest) if latest else {}

    return {
        "vitals": {
            "heart_rate": v("heart_rate", live_v, db_row),
            "spo2": v("spo2", live_v, db_row),
            "temperature_c": v("temperature_c", live_v, db_row),
            "respiratory_rate": v("respiratory_rate", live_v, db_row),
            "systolic_bp": v("systolic_bp", live_v, db_row),
            "acvpu_code": v("acvpu_code", live_v, db_row),
            "acvpu_label": v("acvpu_label", live_v, db_row),
            "air_or_oxygen": v("air_or_oxygen", live_v, db_row),
            "source": "live" if live_v else ("db" if db_row else "none"),
        },
        "news2": {
            "total": latest.get("news2_total"),
            "clinical_risk": latest.get("clinical_risk"),
            "sub_scores": {
                "rr": latest.get("rr_score"),
                "spo2": latest.get("spo2_score"),
                "temp": latest.get("temp_score"),
                "hr": latest.get("hr_score"),
                "bp": latest.get("bp_score"),
                "acvpu": latest.get("acvpu_score"),
            },
        },
        "risk": {
            "score": risk.get("score") if risk else None,
            "risk_band": risk.get("risk_band") if risk else None,
            "chronic_multiplier": risk.get("chronic_multiplier") if risk else None,
            "driver_summary": risk.get("driver_summary") if risk else None,
            "timestamp": risk.get("timestamp") if risk else None,
        } if risk else None,
        "ppg": {
            "hr_ppg_mean": ppg.get("hr_ppg_mean"),
            "sdnn_mean": ppg.get("sdnn_mean"),
            "rmssd_mean": ppg.get("rmssd_mean"),
            "pnn50_mean": ppg.get("pnn50_mean"),
            "pi_mean": ppg.get("pi_mean"),
            "pi_trend": ppg.get("pi_trend"),
            "quality_mean": ppg.get("quality_mean"),
            "motion_artifact_pct": ppg.get("motion_artifact_pct"),
            "ppg_rr_mean": ppg.get("ppg_rr_mean"),
            "source": ppg.get("source"),
        } if ppg else None,
        "adherence": {
            "taken": adherence.get("taken", 0),
            "late": adherence.get("late", 0),
            "missed": adherence.get("missed", 0),
            "pending": adherence.get("pending", 0),
            "total": adherence.get("total", 0),
        },
        "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    }
