"""REST API routes for the NEWS2+ web dashboard.

All endpoints are prefixed with /api/v1/ and return JSON.
Reads live sensor data from the Tkinter app's registry API (127.0.0.1:5001),
falling back to the SQLite database if the registry is unavailable.
"""

from flask import Blueprint, request, jsonify
from datetime import datetime, timezone, timedelta
import urllib.request
import json
import os
import random
import time

from app.config.settings import (
    TELEGRAM_DEVICE_ROLES,
    TELEGRAM_MESSAGE_CATEGORIES,
    TELEGRAM_DEFAULT_MESSAGE_ROUTES,
    normalize_message_routes,
)

api_bp = Blueprint("api", __name__, url_prefix="/api/v1")

_db = None
_registry_url = "http://127.0.0.1:5001"


def init_api(db_instance):
    global _db
    _db = db_instance


def _get_db():
    if _db is None:
        raise RuntimeError("Database not initialised — call init_api(db) first.")
    return _db


def _fetch_registry():
    """Fetch live sensor registry snapshot from the Tkinter app.
    Returns a dict or None if the registry API is unreachable.
    """
    try:
        req = urllib.request.urlopen(_registry_url, timeout=1)
        return json.loads(req.read())
    except Exception:
        return None


def _extract_live_vitals(reg):
    """Extract vitals from a registry snapshot.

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

    # Helper: return None if sensor has error or value is zero (invalid)
    def safe_val(sensor_dict, key, allow_zero=True):
        if not sensor_dict:
            return None
        if sensor_dict.get("error"):
            return None  # sensor reporting error → don't trust values
        val = sensor_dict.get(key)
        if val is None:
            return None
        if not allow_zero and val == 0:
            return None  # zero means "no reading" for this parameter
        return val

    hr = safe_val(max3, "heart_rate", allow_zero=False)
    spo2 = safe_val(max3, "spo2", allow_zero=False)

    # Temperature: prefer MLX90614 (body temp), fall back to BME280 (ambient)
    temp = safe_val(mlx, "temperature_c")
    if temp is None:
        temp = safe_val(bme, "temperature_c")

    # If BME280 has error, don't trust its RR
    rr = safe_val(bme, "respiratory_rate")

    bp = safe_val(mbp, "value")

    acvpu_code = safe_val(acv, "value")
    acvpu_label = safe_val(acv, "label")

    o2 = safe_val(mox, "value")

    return {
        "heart_rate": hr,
        "spo2": spo2,
        "temperature_c": temp,
        "respiratory_rate": rr,
        "systolic_bp": bp,
        "acvpu_code": acvpu_code,
        "acvpu_label": acvpu_label,
        "air_or_oxygen": o2,
        "source": "live_registry",
        "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    }


# ---------------------------------------------------------------------------
# Dashboard — aggregated snapshot (everything needed for the main screen)
# ---------------------------------------------------------------------------

@api_bp.route("/dashboard")
def dashboard():
    db = _get_db()

    # --- Live vitals from registry (preferred) ---
    reg = _fetch_registry()
    live_vitals = _extract_live_vitals(reg)

    # --- DB fallback for vitals (if registry unavailable) ---
    readings = db.query_readings(limit=1)
    latest = readings[0] if readings else None
    db_vitals = _format_vitals(latest)

    # Merge: live registry wins. DB is ONLY a fallback when registry is
    # completely unreachable — never mix stale DB values with live data.
    registry_up = live_vitals is not None

    def pick(live_val, db_val):
        if live_val is not None:
            return live_val
        # Only use DB if the registry is entirely down
        if not registry_up and db_val is not None:
            return db_val
        return None  # registry up but value missing → show Missing

    vitals = {
        "heart_rate": pick(
            live_vitals.get("heart_rate") if live_vitals else None,
            db_vitals.get("heart_rate") if db_vitals else None,
        ),
        "spo2": pick(
            live_vitals.get("spo2") if live_vitals else None,
            db_vitals.get("spo2") if db_vitals else None,
        ),
        "temperature_c": pick(
            live_vitals.get("temperature_c") if live_vitals else None,
            db_vitals.get("temperature_c") if db_vitals else None,
        ),
        "respiratory_rate": pick(
            live_vitals.get("respiratory_rate") if live_vitals else None,
            db_vitals.get("respiratory_rate") if db_vitals else None,
        ),
        "systolic_bp": pick(
            live_vitals.get("systolic_bp") if live_vitals else None,
            db_vitals.get("systolic_bp") if db_vitals else None,
        ),
        "acvpu_code": pick(
            live_vitals.get("acvpu_code") if live_vitals else None,
            db_vitals.get("acvpu_code") if db_vitals else None,
        ),
        "acvpu_label": pick(
            live_vitals.get("acvpu_label") if live_vitals else None,
            db_vitals.get("acvpu_label") if db_vitals else None,
        ),
        "air_or_oxygen": pick(
            live_vitals.get("air_or_oxygen") if live_vitals else None,
            db_vitals.get("air_or_oxygen") if db_vitals else None,
        ),
        "source": "live" if registry_up else ("db" if db_vitals else "none"),
        "timestamp": (live_vitals or {}).get("timestamp") or (
            db_vitals.get("timestamp") if db_vitals else None
        ),
    }

    # --- Rest from DB ---
    risk_rows = db.query_risk_scores(limit=1)
    risk = risk_rows[0] if risk_rows else None
    ppg_rows = db.query_ppg_features(limit=1)
    ppg = ppg_rows[0] if ppg_rows else None
    profile = db.get_latest_patient_profile()
    adherence = db.get_todays_medicine_stats()

    # Compute NEWS2 from live vitals if possible
    news2 = _compute_news2_from_vitals(vitals, latest)

    return jsonify({
        "vitals": vitals,
        "news2": news2,
        "risk": _format_risk(risk),
        "ppg": _format_ppg(ppg),
        "profile": _clean_profile(profile),
        "adherence": {
            "taken": adherence.get("taken", 0),
            "late": adherence.get("late", 0),
            "missed": adherence.get("missed", 0),
            "pending": adherence.get("pending", 0),
            "total": adherence.get("total", 0),
        },
        "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    })


# ---------------------------------------------------------------------------
# Readings & Graph Data
# ---------------------------------------------------------------------------

@api_bp.route("/readings")
def readings():
    db = _get_db()
    limit = request.args.get("limit", 100, type=int)
    offset = request.args.get("offset", 0, type=int)
    since = request.args.get("since")
    until = request.args.get("until")
    rows = db.query_readings(limit=limit, offset=offset, since=since, until=until)
    return jsonify(_clean_rows(rows))


@api_bp.route("/readings/latest")
def latest_reading():
    db = _get_db()
    rows = db.query_readings(limit=1)
    return jsonify(_clean_rows(rows)[0] if rows else None)


@api_bp.route("/graph-data")
def graph_data():
    db = _get_db()
    minutes = request.args.get("minutes", 60, type=int)
    minutes = min(max(minutes, 5), 1440)
    fields_str = request.args.get("fields",
        "heart_rate,spo2,respiratory_rate,temperature_c,systolic_bp,news2_total")
    fields = [f.strip() for f in fields_str.split(",") if f.strip()]

    since = (datetime.now(timezone.utc) - timedelta(minutes=minutes))\
        .isoformat().replace("+00:00", "Z")
    rows = db.query_readings(limit=2000, since=since)

    if not rows:
        return jsonify({"timestamps": [], "series": {}})

    timestamps = [r.get("timestamp", "") for r in rows]
    series = {}
    for field in fields:
        series[field] = [r.get(field) for r in rows]

    return jsonify({"timestamps": timestamps, "series": series, "count": len(rows)})


# ---------------------------------------------------------------------------
# PPG Features & Risk Scores
# ---------------------------------------------------------------------------

@api_bp.route("/ppg-features")
def ppg_features():
    db = _get_db()
    limit = request.args.get("limit", 50, type=int)
    since = request.args.get("since")
    until = request.args.get("until")
    rows = db.query_ppg_features(limit=limit, since=since, until=until)
    return jsonify(_clean_rows(rows))


@api_bp.route("/risk-scores")
def risk_scores():
    db = _get_db()
    limit = request.args.get("limit", 30, type=int)
    since = request.args.get("since")
    until = request.args.get("until")
    rows = db.query_risk_scores(limit=limit, since=since, until=until)
    return jsonify(_clean_rows(rows))


# ---------------------------------------------------------------------------
# Clinical Events
# ---------------------------------------------------------------------------

@api_bp.route("/clinical-events")
def clinical_events():
    db = _get_db()
    limit = request.args.get("limit", 50, type=int)
    since = request.args.get("since")
    until = request.args.get("until")
    rows = db.query_clinical_events(limit=limit, since=since, until=until)
    return jsonify(_clean_rows(rows))


@api_bp.route("/clinical-events", methods=["POST"])
def create_clinical_event():
    db = _get_db()
    body = request.get_json(silent=True) or {}
    now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    try:
        row_id = db.insert_clinical_event(
            timestamp=body.get("timestamp", now),
            event_type=body.get("event_type", "manual_flag"),
            event_label=body.get("event_label"),
            notes=body.get("notes"),
            confidence=body.get("confidence", 1.0),
            recorded_by=body.get("recorded_by", "web_user"),
            created_at=now,
            risk_score_at_event=body.get("risk_score_at_event"),
            risk_band_at_event=body.get("risk_band_at_event"),
            risk_drivers_at_event=body.get("risk_drivers_at_event"),
        )
        return jsonify({"id": row_id, "status": "ok"}), 201
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@api_bp.route("/clinical-events/<int:event_id>", methods=["DELETE"])
def delete_clinical_event(event_id):
    db = _get_db()
    try:
        db.delete_clinical_event(event_id)
        return jsonify({"status": "ok"})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ---------------------------------------------------------------------------
# Patient Profile
# ---------------------------------------------------------------------------

@api_bp.route("/patient-profile")
def patient_profile():
    db = _get_db()
    profile = db.get_latest_patient_profile()
    return jsonify(_clean_profile(profile))


@api_bp.route("/patient-profile", methods=["POST"])
def save_patient_profile():
    db = _get_db()
    body = request.get_json(silent=True) or {}
    now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    try:
        row_id = db.insert_patient_profile(
            timestamp=now, age=body.get("age"), sex=body.get("sex"),
            height_cm=body.get("height_cm"), weight_kg=body.get("weight_kg"),
            bmi=body.get("bmi"), waist_cm=body.get("waist_cm"),
            total_cholesterol=body.get("total_cholesterol"),
            ldl_cholesterol=body.get("ldl_cholesterol"),
            hdl_cholesterol=body.get("hdl_cholesterol"),
            triglycerides=body.get("triglycerides"),
            fasting_glucose=body.get("fasting_glucose"),
            hba1c=body.get("hba1c"),
            smoking_status=body.get("smoking_status"),
            alcohol_consumption=body.get("alcohol_consumption"),
            exercise_days_per_week=body.get("exercise_days_per_week"),
            medical_conditions=body.get("medical_conditions"),
            notes=body.get("notes"),
        )
        return jsonify({"id": row_id, "status": "ok"}), 201
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@api_bp.route("/patient-profiles")
def patient_profiles():
    db = _get_db()
    limit = request.args.get("limit", 50, type=int)
    rows = db.get_all_patient_profiles(limit=limit)
    return jsonify([_clean_profile(r) for r in rows])


# ---------------------------------------------------------------------------
# Food Log
# ---------------------------------------------------------------------------

@api_bp.route("/food-log")
def food_log():
    db = _get_db()
    limit = request.args.get("limit", 100, type=int)
    since = request.args.get("since")
    until = request.args.get("until")
    rows = db.query_food_log(limit=limit, since=since, until=until)
    return jsonify(_clean_rows(rows))


@api_bp.route("/food-log", methods=["POST"])
def create_food_log():
    db = _get_db()
    body = request.get_json(silent=True) or {}
    now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    try:
        row_id = db.insert_food_log(
            timestamp=now,
            meal_date=body.get("meal_date", now[:10]),
            meal_type=body.get("meal_type", "Snack"),
            food_description=body.get("food_description"),
            scheduled_time=body.get("scheduled_time"),
            actual_time=body.get("actual_time"),
            calories=body.get("calories"),
            notes=body.get("notes"),
        )
        return jsonify({"id": row_id, "status": "ok"}), 201
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ---------------------------------------------------------------------------
# Medicine Log
# ---------------------------------------------------------------------------

@api_bp.route("/medicine-log")
def medicine_log():
    db = _get_db()
    limit = request.args.get("limit", 100, type=int)
    since = request.args.get("since")
    until = request.args.get("until")
    rows = db.query_medicine_log(limit=limit, since=since, until=until)
    return jsonify(_clean_rows(rows))


@api_bp.route("/medicine-log", methods=["POST"])
def create_medicine_log():
    db = _get_db()
    body = request.get_json(silent=True) or {}
    now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    try:
        row_id = db.insert_medicine_log(
            timestamp=now,
            medicine_date=body.get("medicine_date", now[:10]),
            medicine_name=body.get("medicine_name", ""),
            dosage=body.get("dosage"),
            scheduled_time=body.get("scheduled_time", ""),
            actual_time=body.get("actual_time"),
            status=body.get("status", "pending"),
            notes=body.get("notes"),
        )
        return jsonify({"id": row_id, "status": "ok"}), 201
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ---------------------------------------------------------------------------
# Adherence & Assessments & Settings
# ---------------------------------------------------------------------------

@api_bp.route("/adherence")
def adherence():
    db = _get_db()
    return jsonify(db.get_todays_medicine_stats())


@api_bp.route("/assessments")
def assessments():
    db = _get_db()
    limit = request.args.get("limit", 20, type=int)
    rows = db.query_assessments(limit=limit)
    return jsonify(_clean_rows(rows))


@api_bp.route("/settings/<key>")
def get_setting(key):
    db = _get_db()
    value = db.get_setting(key)
    return jsonify({"key": key, "value": value})


# ---------------------------------------------------------------------------
# Telegram Devices — chats registered with the bot (merged view)
# ---------------------------------------------------------------------------

# Canonical device roles. Stored verbatim in the settings DB — frontends
# render these exact strings, so treat renames as a migration.
# Single source of truth: app/config/settings.py.
DEVICE_ROLES = TELEGRAM_DEVICE_ROLES


@api_bp.route("/telegram/devices")
def telegram_devices():
    """List chats registered with the Telegram bot.

    Merges the legacy telegram_registered_chats list (ints) with the
    per-chat metadata in telegram_connected_devices (dict keyed by str
    chat_id). Chats lacking metadata appear with a placeholder entry.
    """
    db = _get_db()
    chat_ids = []
    try:
        raw = db.get_setting("telegram_registered_chats")
        chat_ids = json.loads(raw) if raw else []
        if not isinstance(chat_ids, list):
            chat_ids = []
    except (json.JSONDecodeError, TypeError):
        chat_ids = []

    meta = {}
    try:
        raw = db.get_setting("telegram_connected_devices")
        meta = json.loads(raw) if raw else {}
        if not isinstance(meta, dict):
            meta = {}
    except (json.JSONDecodeError, TypeError):
        meta = {}

    roles = {}
    try:
        raw = db.get_setting("telegram_device_roles")
        roles = json.loads(raw) if raw else {}
        if not isinstance(roles, dict):
            roles = {}
    except (json.JSONDecodeError, TypeError):
        roles = {}

    devices = []
    for cid in chat_ids:
        key = str(cid)
        m = meta.get(key)
        if not isinstance(m, dict):
            m = {}
        role = roles.get(key)  # may be non-string junk; `in` handles it
        devices.append({
            "chat_id": key,
            "name": m.get("first_name") or m.get("username") or "Unknown",
            "first_name": m.get("first_name"),
            "username": m.get("username"),
            "registered_at": m.get("registered_at"),
            "last_seen_at": m.get("last_seen_at"),
            "role": role if role in DEVICE_ROLES else None,
        })

    # Newest registration first; missing timestamps sort last
    devices.sort(key=lambda d: d["registered_at"] or "", reverse=True)
    return jsonify(devices)


def _telegram_send_text(chat_id, text):
    """Send one text message via the Bot API. Returns (ok, error_or_None).

    Sends directly through api.telegram.org (same approach as
    news2plus-web/startup.sh), so this works even when the desktop app
    is not running — only a valid bot token is required.
    """
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        try:
            from app.config.settings import TELEGRAM_BOT_TOKEN
            token = TELEGRAM_BOT_TOKEN
        except Exception:
            token = None
    if not token:
        return False, "No Telegram bot token configured"
    try:
        payload = json.dumps({"chat_id": chat_id, "text": text}).encode("utf-8")
        req = urllib.request.Request(
            f"https://api.telegram.org/bot{token}/sendMessage",
            data=payload,
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        if not body.get("ok"):
            return False, body.get("description", "Telegram API error")
        return True, None
    except Exception as e:
        return False, str(e)


@api_bp.route("/telegram/devices/<chat_id>/send", methods=["POST"])
def telegram_send_message(chat_id):
    """Send a text message to a single registered chat via the Bot API.

    Sends directly through api.telegram.org (same approach as
    news2plus-web/startup.sh), so this works even when the desktop app
    is not running — only a valid bot token is required.
    """
    db = _get_db()

    # Only allow sending to chats the bot knows about
    try:
        raw = db.get_setting("telegram_registered_chats")
        registered = json.loads(raw) if raw else []
        if not isinstance(registered, list) or str(chat_id) not in [str(c) for c in registered]:
            return jsonify({"error": "This chat is not registered with the bot"}), 404
    except (json.JSONDecodeError, TypeError):
        return jsonify({"error": "This chat is not registered with the bot"}), 404

    data = request.get_json(silent=True) or {}
    text = (data.get("text") or "").strip()
    if not text:
        return jsonify({"error": "Message text is required"}), 400
    if len(text) > 4096:
        return jsonify({"error": "Message too long (max 4096 characters)"}), 400

    ok, err = _telegram_send_text(chat_id, text)
    if err == "No Telegram bot token configured":
        return jsonify({"error": err}), 500
    if not ok:
        return jsonify({"error": err}), 502
    return jsonify({"status": "ok"})


@api_bp.route("/telegram/devices/<chat_id>/role", methods=["POST"])
def telegram_set_device_role(chat_id):
    """Set the role for a single registered chat.

    Roles live in their own settings key (telegram_device_roles, JSON dict
    of str(chat_id) -> role). The bot never reads or writes this key, so
    roles survive every bot interaction and there is no cross-process
    write race — only this process writes it.
    """
    db = _get_db()

    # Same registration gate as /send
    try:
        raw = db.get_setting("telegram_registered_chats")
        registered = json.loads(raw) if raw else []
        if not isinstance(registered, list) or str(chat_id) not in [str(c) for c in registered]:
            return jsonify({"error": "This chat is not registered with the bot"}), 404
    except (json.JSONDecodeError, TypeError):
        return jsonify({"error": "This chat is not registered with the bot"}), 404

    data = request.get_json(silent=True) or {}
    role = data.get("role")
    if role not in DEVICE_ROLES:  # doubles as type check — non-str never matches
        return jsonify({"error": "Role must be one of: Clinician, Relative, Patient"}), 400

    # Defensive read-modify-write, self-heals malformed JSON
    roles = {}
    try:
        raw = db.get_setting("telegram_device_roles")
        roles = json.loads(raw) if raw else {}
        if not isinstance(roles, dict):
            roles = {}
    except (json.JSONDecodeError, TypeError):
        roles = {}

    roles[str(chat_id)] = role
    db.set_setting("telegram_device_roles", json.dumps(roles))
    return jsonify({"status": "ok", "chat_id": str(chat_id), "role": role})


@api_bp.route("/telegram/message-routes")
def telegram_message_routes():
    """Return the effective role-routing matrix (defaults when unset)."""
    db = _get_db()
    try:
        raw = db.get_setting("telegram_message_routes")
        routes = normalize_message_routes(json.loads(raw) if raw else None)
    except (json.JSONDecodeError, TypeError):
        routes = normalize_message_routes(None)
    return jsonify({
        "routes": routes,
        "categories": list(TELEGRAM_MESSAGE_CATEGORIES),
        "roles": list(TELEGRAM_DEVICE_ROLES),
    })


@api_bp.route("/telegram/message-routes", methods=["POST"])
def telegram_set_message_routes():
    """Persist the full role-routing matrix.

    Whole-state write: the stored matrix is normalized (omitted
    categories fall back to defaults) so readers always see all 4.
    """
    db = _get_db()
    data = request.get_json(silent=True) or {}
    routes_in = data.get("routes")
    if not isinstance(routes_in, dict):
        return jsonify({"error": "routes object is required"}), 400
    for cat, value in routes_in.items():
        if cat not in TELEGRAM_MESSAGE_CATEGORIES:
            return jsonify({"error": f"Unknown message type: {cat}"}), 400
        if not isinstance(value, list):
            return jsonify({"error": f"routes.{cat} must be a list of roles"}), 400
        for role in value:
            if role not in TELEGRAM_DEVICE_ROLES:
                return jsonify({"error": f"Unknown role: {role}"}), 400
    stored = normalize_message_routes(routes_in)
    db.set_setting("telegram_message_routes", json.dumps(stored))
    return jsonify({"status": "ok", "routes": stored})


@api_bp.route("/telegram/broadcast", methods=["POST"])
def telegram_broadcast():
    """Send a category-tagged message to every registered chat whose
    role allows that category (chats with no role always receive)."""
    db = _get_db()
    data = request.get_json(silent=True) or {}
    mtype = data.get("type")
    if mtype not in TELEGRAM_MESSAGE_CATEGORIES:
        return jsonify({"error": "Type must be one of: Warnings, Reminders, Status, Announcement"}), 400
    text = (data.get("text") or "").strip()
    if not text:
        return jsonify({"error": "Message text is required"}), 400
    if len(text) > 4096:
        return jsonify({"error": "Message too long (max 4096 characters)"}), 400

    registered = []
    try:
        raw = db.get_setting("telegram_registered_chats")
        registered = json.loads(raw) if raw else []
        if not isinstance(registered, list):
            registered = []
    except (json.JSONDecodeError, TypeError):
        registered = []

    roles = {}
    try:
        raw = db.get_setting("telegram_device_roles")
        roles = json.loads(raw) if raw else {}
        if not isinstance(roles, dict):
            roles = {}
    except (json.JSONDecodeError, TypeError):
        roles = {}

    try:
        raw = db.get_setting("telegram_message_routes")
        routes = normalize_message_routes(json.loads(raw) if raw else None)
    except (json.JSONDecodeError, TypeError):
        routes = normalize_message_routes(None)

    allowed = routes.get(mtype, [])
    recipients = []
    for cid in registered:
        key = str(cid)
        role = roles.get(key)
        if role is None or role in allowed:
            recipients.append(key)

    if not recipients:
        return jsonify({"status": "ok", "sent": 0, "failed": 0, "recipients": []})

    sent, failed, first_err = 0, 0, None
    for key in recipients:
        ok, err = _telegram_send_text(key, text)
        if ok:
            sent += 1
        else:
            failed += 1
            first_err = first_err or err
    if sent == 0:
        if first_err == "No Telegram bot token configured":
            return jsonify({"error": first_err}), 500
        return jsonify({"error": first_err or "Telegram API error"}), 502
    return jsonify({"status": "ok", "sent": sent, "failed": failed, "recipients": recipients})


# ===================================================================
# Patient reminders — AI-worded, varied phrasing per send
# ===================================================================

REMINDER_TYPES = ("meal", "medicine", "other")

# Local fallbacks used when DeepSeek is unreachable / unconfigured.
# "other" templates embed the requested text via {text}; every template
# holds the current clock time via {time}.
REMINDER_FALLBACKS = {
    "meal": [
        "It's {time} — just a gentle nudge to have your meal soon. Eating well keeps your strength up. 😊",
        "It's {time} — meal time! Take a little break and enjoy something nourishing — you deserve it.",
        "It's {time} — a friendly reminder to sit down for your meal whenever you're ready. Your body will thank you.",
    ],
    "medicine": [
        "It's {time} — a friendly reminder: time for your medication. Please take it as scheduled — small steps, steady progress. 💊",
        "It's {time} — just checking in: don't forget to take your medicine on time. You're doing great with your routine.",
        "It's {time} — time for your dose! Please take your medication now and keep feeling well.",
    ],
    # Used when a specific medicine name is supplied — the name is
    # embedded so the patient always knows which one to take.
    "medicine_named": [
        "It's {time} — time for your {text}. Please take it as scheduled. Steady as always. 😊",
        "It's {time} — a gentle nudge: don't forget your {text}. You've been so consistent — keep it up!",
        "It's {time} — just a friendly reminder to take your {text}. Take care of yourself. 💊",
    ],
    "other": [
        "It's {time} — just a little reminder: {text}. Take care of yourself. 😊",
        "It's {time} — don't forget: {text}. A small thing that helps a lot.",
        "It's {time} — gentle reminder: {text}. You've got this!",
    ],
}


def _generate_reminder_text(db, rtype, detail):
    """Return (message, source) for a patient reminder.

    Tries DeepSeek first (temperature 1.2 so phrasing varies per send),
    then falls back to local templates. Never raises.
    """
    now_str = datetime.now().strftime("%H:%M")
    prompt = {
        "meal": "meal time",
        "medicine": "medicine time",
        "other": "this small request: " + (detail or "a general wellness reminder"),
    }[rtype]
    if rtype == "medicine" and detail:
        prompt += " — the message must mention the medicine by name: " + detail
    elif rtype == "meal" and detail:
        prompt += " (extra context: " + detail + ")"
    prompt += (f" (the current time is {now_str}; mention the time of day "
               f"naturally in the message)")

    api_key = None
    try:
        api_key = db.get_setting("deepseek_api_key")
    except Exception:
        pass
    if not api_key:
        try:
            from app.config.settings import DEEPSEEK_API_KEY
            api_key = DEEPSEEK_API_KEY
        except Exception:
            api_key = None

    if api_key:
        try:
            from app.config.settings import (DEEPSEEK_API_URL, DEEPSEEK_MODEL,
                                             DEEPSEEK_TIMEOUT_S)
            payload = {
                "model": DEEPSEEK_MODEL,
                "messages": [
                    {"role": "system", "content": (
                        "You are a warm, caring home assistant writing short Telegram "
                        "reminders for a patient monitored at home. Rules: one to two "
                        "short sentences, warm and human, address the patient directly "
                        "as 'you', no placeholders, no brackets, no markdown, and "
                        "phrase it differently every time — never repeat a phrasing.")},
                    {"role": "user", "content": "Write a fresh reminder about: " + prompt},
                ],
                "temperature": 1.2,
                "max_tokens": 120,
                "stream": False,
            }
            req = urllib.request.Request(
                DEEPSEEK_API_URL,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json",
                         "Authorization": "Bearer " + api_key},
            )
            with urllib.request.urlopen(req, timeout=DEEPSEEK_TIMEOUT_S) as resp:
                body = json.loads(resp.read().decode("utf-8"))
            msg = ((body.get("choices") or [{}])[0].get("message") or {}).get("content", "")
            msg = (msg or "").strip()
            if msg:
                return msg, "ai"
        except Exception as e:
            print(f"[web] DeepSeek reminder wording failed, using fallback: {e}")

    if rtype == "medicine" and detail:
        tpl = random.choice(REMINDER_FALLBACKS["medicine_named"])
        return tpl.format(text=detail, time=now_str), "fallback"
    tpl = random.choice(REMINDER_FALLBACKS.get(rtype, REMINDER_FALLBACKS["other"]))
    return tpl.format(text=detail, time=now_str), "fallback"


@api_bp.route("/telegram/medicine-schedule")
def telegram_medicine_schedule():
    """Return the medicine schedule (settings JSON) for the Reminders tab.

    Defensive: malformed/missing values yield an empty list.
    """
    db = _get_db()
    schedule = []
    try:
        raw = db.get_setting("medicine_schedule")
        parsed = json.loads(raw) if raw else []
        if isinstance(parsed, list):
            for m in parsed:
                if isinstance(m, dict) and m.get("name"):
                    schedule.append({
                        "name": m.get("name", ""),
                        "dosage": m.get("dosage", ""),
                        "times": m.get("times")
                        if isinstance(m.get("times"), list) else [],
                    })
    except (json.JSONDecodeError, TypeError):
        schedule = []
    return jsonify({"schedule": schedule})


@api_bp.route("/telegram/patient-reminder", methods=["POST"])
def telegram_patient_reminder():
    """Send an AI-worded reminder to one Patient-role chat.

    Body: {chat_id, type: meal|medicine|other, text}. *text* is required
    for "other" (the thing to remind about) and optional extra context
    for meal/medicine. Sends via the Bot API directly, so it works even
    when the desktop app is not running.
    """
    db = _get_db()
    data = request.get_json(silent=True) or {}
    chat_id = str(data.get("chat_id") or "")
    rtype = (data.get("type") or "").strip().lower()
    detail = (data.get("text") or "").strip()

    if not chat_id:
        return jsonify({"error": "chat_id is required"}), 400
    if rtype not in REMINDER_TYPES:
        return jsonify({"error": "Type must be one of: meal, medicine, other"}), 400
    if rtype == "other" and not detail:
        return jsonify({"error": "text is required for type 'other'"}), 400
    if len(detail) > 500:
        return jsonify({"error": "Text too long (max 500 characters)"}), 400

    registered = []
    try:
        raw = db.get_setting("telegram_registered_chats")
        registered = json.loads(raw) if raw else []
        if not isinstance(registered, list):
            registered = []
    except (json.JSONDecodeError, TypeError):
        registered = []
    if chat_id not in [str(c) for c in registered]:
        return jsonify({"error": "Chat is not registered with the bot"}), 404

    roles = {}
    try:
        raw = db.get_setting("telegram_device_roles")
        roles = json.loads(raw) if raw else {}
        if not isinstance(roles, dict):
            roles = {}
    except (json.JSONDecodeError, TypeError):
        roles = {}
    if roles.get(chat_id) != "Patient":
        return jsonify({"error": "Reminders can only be sent to Patient devices "
                                 "(set the role in the Devices tab)"}), 400

    message, source = _generate_reminder_text(db, rtype, detail)
    ok, err = _telegram_send_text(chat_id, message)
    if not ok:
        if err == "No Telegram bot token configured":
            return jsonify({"error": err}), 500
        return jsonify({"error": err or "Telegram API error"}), 502
    return jsonify({"status": "ok", "chat_id": chat_id, "type": rtype,
                    "message": message, "source": source})


# ===================================================================
# Formatters — convert DB rows to clean JSON for the frontend
# ===================================================================

def _format_vitals(row):
    if not row: return None
    return {
        "heart_rate": row.get("heart_rate"),
        "spo2": row.get("spo2"),
        "temperature_c": row.get("temperature_c"),
        "respiratory_rate": row.get("respiratory_rate"),
        "systolic_bp": row.get("systolic_bp"),
        "acvpu_code": row.get("acvpu_code"),
        "acvpu_label": row.get("acvpu_label"),
        "air_or_oxygen": row.get("air_or_oxygen"),
        "timestamp": row.get("timestamp"),
    }


def _format_news2(row):
    if not row: return None
    return {
        "total": row.get("news2_total"),
        "clinical_risk": row.get("clinical_risk"),
        "sub_scores": {
            "rr": row.get("rr_score"), "spo2": row.get("spo2_score"),
            "temp": row.get("temp_score"), "hr": row.get("hr_score"),
            "bp": row.get("bp_score"), "acvpu": row.get("acvpu_score"),
        },
    }


def _format_risk(row):
    if not row: return None
    return {
        "score": row.get("score"), "risk_band": row.get("risk_band"),
        "chronic_multiplier": row.get("chronic_multiplier"),
        "driver_summary": row.get("driver_summary"),
        "news2_total": row.get("news2_total"),
        "spo2_current": row.get("spo2_current"),
        "rmssd_current": row.get("rmssd_current"),
        "pi_current": row.get("pi_current"),
        "ppg_source": row.get("ppg_source"),
        "disclaimer": row.get("disclaimer"),
        "timestamp": row.get("timestamp"),
    }


def _format_ppg(row):
    if not row: return None
    return {
        "hr_ppg_mean": row.get("hr_ppg_mean"),
        "sdnn_mean": row.get("sdnn_mean"),
        "rmssd_mean": row.get("rmssd_mean"),
        "pnn50_mean": row.get("pnn50_mean"),
        "pi_mean": row.get("pi_mean"),
        "pi_trend": row.get("pi_trend"),
        "upstroke_ms_mean": row.get("upstroke_ms_mean"),
        "upstroke_slope_mean": row.get("upstroke_slope_mean"),
        "notch_ratio_mean": row.get("notch_ratio_mean"),
        "quality_mean": row.get("quality_mean"),
        "motion_artifact_pct": row.get("motion_artifact_pct"),
        "amplitude_cv_mean": row.get("amplitude_cv_mean"),
        "ppg_rr_mean": row.get("ppg_rr_mean"),
        "source": row.get("source"),
        "timestamp": row.get("timestamp"),
    }


def _clean_profile(profile):
    if not profile: return None
    return {
        "id": profile.get("id"), "age": profile.get("age"),
        "sex": profile.get("sex"), "height_cm": profile.get("height_cm"),
        "weight_kg": profile.get("weight_kg"), "bmi": profile.get("bmi"),
        "waist_cm": profile.get("waist_cm"),
        "total_cholesterol": profile.get("total_cholesterol"),
        "ldl_cholesterol": profile.get("ldl_cholesterol"),
        "hdl_cholesterol": profile.get("hdl_cholesterol"),
        "triglycerides": profile.get("triglycerides"),
        "fasting_glucose": profile.get("fasting_glucose"),
        "hba1c": profile.get("hba1c"),
        "smoking_status": profile.get("smoking_status"),
        "alcohol_consumption": profile.get("alcohol_consumption"),
        "exercise_days_per_week": profile.get("exercise_days_per_week"),
        "medical_conditions": profile.get("medical_conditions"),
        "notes": profile.get("notes"),
        "timestamp": profile.get("timestamp"),
    }


def _compute_news2_from_vitals(vitals, db_row):
    """Compute NEWS2 from live vitals, falling back to DB row sub-scores."""
    try:
        from app.utils.news2_scoring import compute_all
        rr = vitals.get("respiratory_rate")
        spo2 = vitals.get("spo2")
        temp = vitals.get("temperature_c")
        hr = vitals.get("heart_rate")
        bp = vitals.get("systolic_bp")
        acvpu = vitals.get("acvpu_code")
        o2 = vitals.get("air_or_oxygen")

        if all(v is not None for v in [rr, spo2, temp, hr, bp, acvpu, o2]):
            scores = compute_all(rr=rr, spo2=spo2, temp_c=temp, hr=hr,
                                systolic_bp=bp, acvpu_code=acvpu,
                                air_or_oxygen=o2)
            return {
                "total": scores["total"],
                "clinical_risk": scores["risk"],
                "sub_scores": {
                    "rr": scores["rr_score"], "spo2": scores["spo2_score"],
                    "temp": scores["temp_score"], "hr": scores["hr_score"],
                    "bp": scores["bp_score"], "acvpu": scores["acvpu_score"],
                },
            }
    except Exception:
        pass
    # Fallback to DB
    if db_row:
        return _format_news2(db_row)
    return None


def _clean_rows(rows):
    if not rows: return []
    return [dict(r) for r in rows]
