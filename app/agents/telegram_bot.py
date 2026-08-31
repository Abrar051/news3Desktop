"""Telegram Bot Agent — remote monitoring, reminders, alerts, and AI chat.

Integrates with the Telegram messaging platform to provide:
  - AI-powered clinical chat: any free-text message is answered by DeepSeek
    with full patient context (vitals, NEWS2, PPG, history, risk, profile)
  - On-demand commands: /start, /help, /status, /news2, /risk, /vitals, /schedule, /adherence
  - Scheduled medicine + meal reminders with inline confirmation buttons
  - Deterioration risk alerts (same rules as Early Warning auto-logger)
  - Periodic status reports

Runs as a daemon thread with its own asyncio event loop, following the
same pattern as PPGAgent.  Uses python-telegram-bot v20+ for async
polling, command routing, inline keyboards, and JobQueue scheduling.

Configuration via app.config.settings (TELEGRAM_ENABLED, TELEGRAM_BOT_TOKEN, …).
"""

import asyncio
import json
import os
import subprocess
import tempfile
import threading
import time
from datetime import datetime, timezone, timedelta
from collections import deque

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler, MessageHandler,
    ContextTypes, filters,
)

from app.config.settings import (
    TELEGRAM_ENABLED, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID,
    TELEGRAM_STATUS_INTERVAL_MIN, TELEGRAM_ALERT_COOLDOWN_S,
    TELEGRAM_REMINDER_ADVANCE_MIN,
    TELEGRAM_DEFAULT_MESSAGE_ROUTES, normalize_message_routes,
    filter_chat_ids_by_category,
    DEEPSEEK_API_URL, DEEPSEEK_MODEL, DEEPSEEK_TIMEOUT_S,
)
from app.utils.news2_scoring import compute_all


# ======================================================================
# TelegramBot agent
# ======================================================================

class TelegramBot:
    """Background agent that runs a Telegram bot for remote patient monitoring.

    Follows the PPGAgent pattern: ``name`` class attribute, ``run()`` method,
    daemon-thread lifecycle managed by ``News2App._launch_sensor()``.

    The bot uses python-telegram-bot's asyncio Application.  We create a
    dedicated event loop in the agent thread and run the bot on it.
    """

    name = "telegram_bot"

    # Alert constants (mirror early_warning_tab.py)
    NEWS2_HIGH_THRESHOLD = 7

    # ------------------------------------------------------------------
    def __init__(self, registry, db=None, shutdown_event=None):
        self.registry = registry
        self.db = db
        self.shutdown_event = shutdown_event

        # Config
        self.enabled = TELEGRAM_ENABLED
        self.token = TELEGRAM_BOT_TOKEN
        self.default_chat_id = TELEGRAM_CHAT_ID

        # Internal state
        self._app = None
        self._bot = None
        self._loop = None

        # Reminder tracking — prevents duplicate reminder messages
        self._reminded_today = set()       # set of "med_name_HH:MM" already sent
        self._snoozed = {}                 # "med_name_HH:MM" → snooze_expiry_ts
        self._pending_confirm = {}         # chat_id → {name, dosage, sched_time}

        # Alert cooldowns (same pattern as _auto_log_cooldown)
        self._alert_cooldowns = {}
        self._last_news2_logged = None

        # Vital threshold tracking — per-minute monitoring
        # Each entry: {"hr": val, "spo2": val, "rr": val, "temp": val, "bp": val, "ts": time}
        self._vital_history = deque(maxlen=10)
        self._vital_warnings_sent = {}  # key → timestamp of last warning

        # Registered chat IDs (populated by /start, persisted to DB)
        self._registered_chats = set()
        self._load_registered_chats()

        # Per-chat metadata write throttle (Devices tab) — str chat_id → last persisted epoch
        self._chat_last_seen_write = {}

        # Local speech-to-text (lazy-loaded on first voice message)
        self._stt_model = None
        self._stt_model_loading = False

    # ==================================================================
    # Config & persistence
    # ==================================================================

    def _load_registered_chats(self):
        """Restore previously registered chat IDs from the DB settings table."""
        if self.db is None:
            return
        try:
            raw = self.db.get_setting("telegram_registered_chats")
            if raw:
                self._registered_chats = set(json.loads(raw))
        except (json.JSONDecodeError, TypeError, AttributeError):
            pass

    def _save_registered_chats(self):
        """Persist the registered chat IDs set to the DB."""
        if self.db is None:
            return
        try:
            self.db.set_setting(
                "telegram_registered_chats",
                json.dumps(list(self._registered_chats)),
            )
        except Exception:
            pass

    def _touch_chat(self, update):
        """Capture/refresh per-chat metadata on any interaction (Devices tab).

        Persists to the 'telegram_connected_devices' settings key: a dict
        keyed by str(chat_id) with {first_name, username, registered_at,
        last_seen_at}. registered_at is set once; last_seen_at refreshes
        on every interaction. DB writes are throttled to one per 60s per
        chat. Never raises — same defensive style as _save_registered_chats.
        """
        if self.db is None:
            return
        try:
            chat = update.effective_chat
            if chat is None:
                return
            chat_id = str(chat.id)
            now_ts = time.time()
            if now_ts - self._chat_last_seen_write.get(chat_id, 0) < 60:
                return
            self._chat_last_seen_write[chat_id] = now_ts

            now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            meta = {}
            raw = self.db.get_setting("telegram_connected_devices")
            if raw:
                try:
                    parsed = json.loads(raw)
                    if isinstance(parsed, dict):
                        meta = parsed
                except (json.JSONDecodeError, TypeError):
                    pass  # malformed value — start fresh (write below heals it)

            entry = meta.get(chat_id)
            if not isinstance(entry, dict):
                entry = {}

            user = update.effective_user
            meta[chat_id] = {
                "first_name": user.first_name if user else entry.get("first_name"),
                "username": user.username if user else entry.get("username"),
                "registered_at": entry.get("registered_at") or now_iso,
                "last_seen_at": now_iso,
            }
            self.db.set_setting("telegram_connected_devices", json.dumps(meta))
        except (json.JSONDecodeError, TypeError, AttributeError):
            pass

    def _resolve_chat_ids(self, category=None):
        """Return the list of chat IDs to send proactive messages to.

        Priority: default_chat_id (if set) + all /start-registered chats.
        With a category (Warnings/Reminders/Status/Announcement), chats
        whose role is not in the routing matrix are dropped. Chats with
        NO role set receive everything (default-allow).
        """
        ids = list(self._registered_chats)
        if self.default_chat_id and self.default_chat_id not in ids:
            ids.insert(0, self.default_chat_id)
        if category is None:
            return ids
        return self._filter_chats_by_category(ids, category)

    def _filter_chats_by_category(self, ids, category):
        """Drop chats whose role disallows *category*.

        Reads telegram_device_roles and telegram_message_routes fresh from
        the DB every call — the web API is the only writer, so edits take
        effect on the next scheduled tick (no caching).
        """
        if self.db is None or not ids:
            return ids
        roles = {}
        try:
            raw = self.db.get_setting("telegram_device_roles")
            roles = json.loads(raw) if raw else {}
            if not isinstance(roles, dict):
                roles = {}
        except (json.JSONDecodeError, TypeError):
            roles = {}
        routes = TELEGRAM_DEFAULT_MESSAGE_ROUTES
        try:
            raw = self.db.get_setting("telegram_message_routes")
            routes = normalize_message_routes(json.loads(raw) if raw else None)
        except (json.JSONDecodeError, TypeError):
            pass
        return filter_chat_ids_by_category(ids, roles, routes, category)

    # ==================================================================
    # Main loop — runs in a daemon thread
    # ==================================================================

    def run(self):
        """Start the Telegram bot in a dedicated asyncio event loop.

        If TELEGRAM_ENABLED is False or no token is configured, this method
        silently returns without starting anything.
        """
        if not self.enabled or not self.token:
            print("[telegram_bot] Disabled or no token configured — skipping.")
            return

        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)

        try:
            app = Application.builder().token(self.token).build()
            self._app = app
            self._bot = app.bot

            # Share self with all handlers via bot_data
            app.bot_data["telegram_bot"] = self

            self._register_handlers(app)
            self._setup_jobs(app)

            # Initialise and start
            self._loop.run_until_complete(app.initialize())
            self._loop.run_until_complete(app.start())
            self._loop.run_until_complete(app.updater.start_polling())
            print("[telegram_bot] Started — listening for commands.")

            # Keep the event loop alive, checking for shutdown
            while not self.shutdown_event.is_set():
                try:
                    self._loop.run_until_complete(asyncio.sleep(1))
                except RuntimeError:
                    break  # loop closed during shutdown

        except Exception as e:
            print(f"[telegram_bot] Fatal error: {e}")
        finally:
            self._shutdown()

    def _shutdown(self):
        """Gracefully stop the bot and close the event loop."""
        print("[telegram_bot] Shutting down…")
        try:
            app = self._app
            if app:
                self._loop.run_until_complete(app.updater.stop())
                self._loop.run_until_complete(app.stop())
                self._loop.run_until_complete(app.shutdown())
        except Exception as e:
            print(f"[telegram_bot] Shutdown error: {e}")
        finally:
            if self._loop and not self._loop.is_closed():
                self._loop.close()
            print("[telegram_bot] Stopped.")

    # ==================================================================
    # Handler registration
    # ==================================================================

    def _register_handlers(self, app):
        """Register all command and callback handlers."""
        app.add_handler(CommandHandler("start", self._cmd_start))
        app.add_handler(CommandHandler("help", self._cmd_help))
        app.add_handler(CommandHandler("status", self._cmd_status))
        app.add_handler(CommandHandler("news2", self._cmd_news2))
        app.add_handler(CommandHandler("risk", self._cmd_risk))
        app.add_handler(CommandHandler("vitals", self._cmd_vitals))
        app.add_handler(CommandHandler("schedule", self._cmd_schedule))
        app.add_handler(CommandHandler("adherence", self._cmd_adherence))

        # Inline keyboard callbacks for medicine confirmations
        app.add_handler(CallbackQueryHandler(
            self._medicine_callback, pattern="^med_"))

        # Free-text handler (for "taken" / "missed" text replies or AI chat)
        # Also auto-registers the sender's chat ID so they get alerts
        app.add_handler(MessageHandler(
            filters.TEXT & ~filters.COMMAND, self._handle_text_reply))

        # Voice message handler — transcribe locally, then route to AI chat
        app.add_handler(MessageHandler(
            filters.VOICE, self._handle_voice))

    # ==================================================================
    # JobQueue setup
    # ==================================================================

    def _setup_jobs(self, app):
        """Register periodic JobQueue callbacks."""
        jq = app.job_queue

        # Reminder check — every 30 seconds
        jq.run_repeating(self._check_reminders, interval=30, first=10,
                         name="reminder_check")

        # Vital threshold monitor — every 60 seconds
        jq.run_repeating(self._check_vital_thresholds, interval=60, first=20,
                         name="vital_thresholds")

        # Alert check — every 60 seconds
        jq.run_repeating(self._check_alerts, interval=60, first=30,
                         name="alert_check")

        # Periodic status report
        if TELEGRAM_STATUS_INTERVAL_MIN > 0:
            jq.run_repeating(self._send_status_report,
                             interval=TELEGRAM_STATUS_INTERVAL_MIN * 60,
                             first=120, name="status_report")

        # Midnight reset of reminder tracking
        jq.run_daily(self._reset_daily_tracking,
                     time=datetime.min.time().replace(hour=0, minute=0, second=5),
                     name="midnight_reset")

    # ==================================================================
    # Command: /start
    # ==================================================================

    async def _cmd_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Register the chat and send a welcome message."""
        self._touch_chat(update)
        chat_id = update.effective_chat.id
        self._registered_chats.add(chat_id)
        self._save_registered_chats()

        text = (
            "Hello, I'm your clinical monitoring assistant for the NEWS2+ dashboard.\n\n"
            "I'm here to keep you updated on your patient's condition — "
            "I'll send through medicine and meal reminders, flag any concerning "
            "changes in vital signs or deterioration risk, and provide regular "
            "status updates throughout the day.\n\n"
            "You can ask me anything about the patient at any time — just type "
            "your question and I'll respond with the latest data and clinical context.\n\n"
            "*Available commands:*\n"
            "/status — Current vitals and NEWS2 summary\n"
            "/news2 — Full NEWS2 score breakdown by parameter\n"
            "/risk — Deterioration risk score and contributing factors\n"
            "/vitals — All vital signs with units and data freshness\n"
            "/schedule — Today's medicine and meal timetable\n"
            "/adherence — How well the patient is keeping up with medications today\n"
            "/help — See this list again\n\n"
            "When a medicine reminder arrives, just tap the button — no need to type anything."
        )
        await update.message.reply_text(text, parse_mode="Markdown")

    # ==================================================================
    # Command: /help
    # ==================================================================

    async def _cmd_help(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        self._touch_chat(update)
        text = (
            "Here's what I can help with:\n\n"
            "/start — Register this chat and see the welcome message\n"
            "/status — Current vitals with NEWS2 summary\n"
            "/news2 — Detailed NEWS2 breakdown across all 7 parameters\n"
            "/risk — Deterioration risk score and what's driving it\n"
            "/vitals — All sensor readings with units and how fresh the data is\n"
            "/schedule — Today's medicine and meal timetable\n"
            "/adherence — Today's medication compliance summary\n"
            "/help — See this list again\n\n"
            "I also send these automatically:\n"
            "- Medicine reminders with quick-tap confirmation buttons\n"
            "- Meal reminders at the scheduled times\n"
            "- Alerts if the patient's deterioration risk rises\n"
            "- Periodic status updates so you're always in the loop\n\n"
            "Please remember: I'm here to support clinical decision-making, "
            "not to replace it. Always apply your clinical judgement."
        )
        await update.message.reply_text(text, parse_mode="Markdown")

    # ==================================================================
    # Command: /status
    # ==================================================================

    async def _cmd_status(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        self._touch_chat(update)
        snap = self.registry.read_all()
        vitals = self._extract_vitals(snap)

        lines = ["Here's how the patient is doing right now:\n"]

        hr = vitals.get("heart_rate")
        spo2 = vitals.get("spo2")
        temp = vitals.get("temperature_c")
        rr = vitals.get("respiratory_rate")
        sbp = vitals.get("systolic_bp")
        oxygen = vitals.get("oxygen")
        acvpu = vitals.get("acvpu_label")

        if hr is not None:
            lines.append(f"  Heart Rate: *{hr}* BPM")
        else:
            lines.append("  Heart Rate: no data yet")

        if spo2 is not None:
            lines.append(f"  SpO2: *{spo2}*%")
        else:
            lines.append("  SpO2: no data yet")

        if rr is not None:
            lines.append(f"  Respiratory Rate: *{rr}* bpm")
        if temp is not None:
            lines.append(f"  Temperature: *{temp:.1f}* C")
        if sbp is not None:
            lines.append(f"  Systolic BP: *{sbp}* mmHg")
        if oxygen is not None:
            lines.append(f"  Oxygen status: *{oxygen}*")
        if acvpu is not None:
            lines.append(f"  Consciousness (ACVPU): *{acvpu}*")

        # Compute NEWS2 if possible
        if all(v is not None for v in [rr, spo2, temp, hr, sbp, vitals.get("acvpu_code"), oxygen]):
            scores = compute_all(
                rr=rr, spo2=spo2, temp_c=temp, hr=hr,
                systolic_bp=sbp, acvpu_code=vitals["acvpu_code"],
                air_or_oxygen=oxygen,
            )
            lines.append(f"\n*NEWS2 Score: {scores['total']}/15* — {scores['risk']} clinical risk")

        lines.append(f"\n({self._data_freshness(snap)})")

        text = "\n".join(lines)
        await update.message.reply_text(text, parse_mode="Markdown")

    # ==================================================================
    # Command: /news2
    # ==================================================================

    async def _cmd_news2(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        self._touch_chat(update)
        snap = self.registry.read_all()
        vitals = self._extract_vitals(snap)

        rr = vitals.get("respiratory_rate")
        spo2 = vitals.get("spo2")
        temp = vitals.get("temperature_c")
        hr = vitals.get("heart_rate")
        sbp = vitals.get("systolic_bp")
        acvpu_code = vitals.get("acvpu_code")
        oxygen = vitals.get("oxygen")

        missing = []
        if rr is None: missing.append("Respiratory Rate")
        if spo2 is None: missing.append("SpO2")
        if temp is None: missing.append("Temperature")
        if hr is None: missing.append("Heart Rate")
        if sbp is None: missing.append("Blood Pressure")
        if acvpu_code is None: missing.append("ACVPU")
        if oxygen is None: missing.append("Air/O2 status")

        if missing:
            await update.message.reply_text(
                f"I can't calculate the NEWS2 score yet — still waiting for: "
                f"{', '.join(missing)}.",
                parse_mode="Markdown",
            )
            return

        scores = compute_all(
            rr=rr, spo2=spo2, temp_c=temp, hr=hr,
            systolic_bp=sbp, acvpu_code=acvpu_code,
            air_or_oxygen=oxygen,
        )

        risk_label = scores["risk"]

        text = (
            f"*NEWS2 Score Breakdown*\n\n"
            f"  Respiratory Rate: *{rr}* bpm — scores *{scores['rr_score']}* "
            f"({scores['rr_band']})\n"
            f"  SpO2 ({oxygen}): *{spo2}*% — scores *{scores['spo2_score']}* "
            f"({scores['spo2_band']})\n"
            f"  Temperature: *{temp:.1f}* C — scores *{scores['temp_score']}* "
            f"({scores['temp_band']})\n"
            f"  Heart Rate: *{hr}* BPM — scores *{scores['hr_score']}* "
            f"({scores['hr_band']})\n"
            f"  Systolic BP: *{sbp}* mmHg — scores *{scores['bp_score']}* "
            f"({scores['bp_band']})\n"
            f"  Consciousness (ACVPU): *{acvpu_code}* — scores *{scores['acvpu_score']}*\n\n"
            f"*Total: {scores['total']}/15 — {risk_label} risk*"
        )
        await update.message.reply_text(text, parse_mode="Markdown")

    # ==================================================================
    # Command: /risk
    # ==================================================================

    async def _cmd_risk(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        self._touch_chat(update)
        raw = self.registry.read("max30102_raw")
        analysis = (raw or {}).get("analysis")

        # Try DB first (most recent persisted score)
        risk_rows = None
        if self.db:
            try:
                risk_rows = self.db.query_risk_scores(limit=1)
            except Exception:
                pass

        if risk_rows:
            r = risk_rows[0]
            band = r.get("risk_band", "low").upper()

            text = (
                f"*Deterioration Risk Score: {r['score']}/100* — {band} risk\n\n"
                f"Chronic risk multiplier: {r.get('chronic_multiplier', 1.0):.2f}x\n\n"
                f"*What's driving this score:*\n{r.get('driver_summary', 'No risk signals detected at this time.')}\n\n"
            )
            if r.get("news2_total") is not None:
                text += f"Current NEWS2: {r['news2_total']}/15\n"
            if r.get("spo2_current") is not None:
                text += f"SpO2: {r['spo2_current']}%\n"
            if r.get("rmssd_current") is not None:
                text += f"RMSSD: {r['rmssd_current']} ms\n"

            text += (
                f"\nPlease note: this risk score is exploratory and intended "
                f"as a decision-support aid, not a clinical diagnostic."
            )
        elif analysis:
            # Fallback: show live PPG metrics but note no risk score available
            ppg_hr = analysis.get("hr", "—")
            hrv = analysis.get("hrv", {}) or {}
            pi = analysis.get("pi", {}) or {}
            quality = analysis.get("signal_quality", {}) or {}

            text = (
                "*Live PPG Metrics*\n\n"
                f"  PPG Heart Rate: {ppg_hr} BPM\n"
                f"  RMSSD (short-term HRV): {hrv.get('rmssd_ms', '—')} ms\n"
                f"  Perfusion Index: {pi.get('value', '—')}% "
                f"({pi.get('trend', '—')})\n"
                f"  Signal Quality: {quality.get('score', '—')}/100\n\n"
                "No risk score has been computed yet — the system is still "
                "gathering enough data. A score should appear shortly."
            )
        else:
            text = (
                "*No PPG data available yet.*\n\n"
                "The deterioration risk score needs PPG waveform data to work. "
                "This usually means one of these:\n"
                "- The MAX30102 sensor isn't connected right now\n"
                "- The system is still initialising after startup\n"
                "- The PPG agent hasn't produced data yet\n\n"
                "If this persists, check the Cardiovascular tab in the dashboard "
                "for more detail on what the PPG system is seeing."
            )

        await update.message.reply_text(text, parse_mode="Markdown")

    # ==================================================================
    # Command: /vitals
    # ==================================================================

    async def _cmd_vitals(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        self._touch_chat(update)
        snap = self.registry.read_all()
        parts = ["*All Vital Signs*\n"]

        # MAX30102 (Modbus)
        max3 = snap.get("max30102", {}) or {}
        parts.append("*Pulse Oximeter (MAX30102):*")
        parts.append(f"  Heart Rate: {max3.get('heart_rate', '—')} BPM")
        parts.append(f"  SpO2: {max3.get('spo2', '—')}%")

        # BME280
        bme = snap.get("bme280", {}) or {}
        parts.append("*Environmental (BME280):*")
        parts.append(f"  Temperature: {self._fmt_val(bme.get('temperature_c'), 'C')}")
        parts.append(f"  Humidity: {self._fmt_val(bme.get('humidity_rh'), '%')}")
        parts.append(f"  Pressure: {self._fmt_val(bme.get('pressure_hpa'), 'hPa')}")
        parts.append(f"  Respiratory Rate: {self._fmt_val(bme.get('respiratory_rate'), 'bpm')}")

        # MLX90614
        mlx = snap.get("mlx90614", {}) or {}
        parts.append("*IR Thermometer (MLX90614):*")
        parts.append(f"  Body Temp: {self._fmt_val(mlx.get('temperature_c'), 'C')}")
        parts.append(f"  Ambient: {self._fmt_val(mlx.get('ambient_temp_c'), 'C')}")

        # Manual inputs
        mbp = snap.get("manual_bp", {}) or {}
        mox = snap.get("manual_oxygen", {}) or {}
        acvpu_data = snap.get("acvpu", {}) or {}
        parts.append("*Manual Inputs:*")
        parts.append(f"  Systolic BP: {self._fmt_val(mbp.get('value'), 'mmHg')}")
        parts.append(f"  Oxygen: {mox.get('value', '—')}")
        parts.append(f"  ACVPU: {acvpu_data.get('label', '—')}")

        # PPG data
        raw = snap.get("max30102_raw", {}) or {}
        ppg_source = raw.get("source", "none")
        ppg_detail = raw.get("source_detail", "")
        analysis = raw.get("analysis")
        parts.append(f"*PPG Waveform:* source: {ppg_source}" +
                     (f", {ppg_detail}" if ppg_detail else ""))

        if analysis:
            ppg_hr = analysis.get("hr")
            hrv = analysis.get("hrv", {}) or {}
            pi = analysis.get("pi", {}) or {}
            parts.append(f"  PPG HR: {ppg_hr if ppg_hr else '—'} BPM")
            parts.append(f"  SDNN: {hrv.get('sdnn_ms', '—')} ms")
            parts.append(f"  RMSSD: {hrv.get('rmssd_ms', '—')} ms")
            parts.append(f"  Perfusion Index: {pi.get('value', '—')}% ({pi.get('trend', '—')})")

        parts.append(f"\n_{self._data_freshness(snap)}_")
        text = "\n".join(parts)
        await update.message.reply_text(text, parse_mode="Markdown")

    # ==================================================================
    # Command: /schedule
    # ==================================================================

    async def _cmd_schedule(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        self._touch_chat(update)
        meals = self._get_meal_schedule()
        meds = self._get_medicine_schedule()

        parts = ["*Today's Schedule*\n"]

        # Meals
        parts.append("*Meals:*")
        if meals.get("breakfast"):
            parts.append(f"  Breakfast: {meals['breakfast']}")
        if meals.get("lunch"):
            parts.append(f"  Lunch: {meals['lunch']}")
        if meals.get("dinner"):
            parts.append(f"  Dinner: {meals['dinner']}")
        for snack in meals.get("snacks", []):
            parts.append(f"  Snack: {snack}")
        if not any(meals.values()):
            parts.append("  No meal schedule has been set up yet.")

        # Medicines
        parts.append("*Medicines:*")
        if meds:
            for m in meds:
                name = m.get("name", "Unknown")
                dosage = m.get("dosage", "")
                times = ", ".join(m.get("times", []))
                parts.append(f"  {name} ({dosage}) — {times}")
        else:
            parts.append("  No medicine schedule has been set up yet.")

        parts.append(
            "\nYou can update these schedules from the Schedule Setup tab "
            "in the NEWS2+ dashboard."
        )

        text = "\n".join(parts)
        await update.message.reply_text(text, parse_mode="Markdown")

    # ==================================================================
    # Command: /adherence
    # ==================================================================

    async def _cmd_adherence(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        self._touch_chat(update)
        if self.db is None:
            await update.message.reply_text(
                "Sorry, the database isn't available right now.", parse_mode="Markdown")
            return

        try:
            stats = self.db.get_todays_medicine_stats()
        except Exception:
            await update.message.reply_text(
                "I wasn't able to fetch the adherence data — please try again.",
                parse_mode="Markdown")
            return

        total = stats.get("total", 0)
        if total == 0:
            await update.message.reply_text(
                "*Today's Adherence*\n\n"
                "No medicines are scheduled for today.",
                parse_mode="Markdown",
            )
            return

        taken = stats.get("taken", 0)
        late = stats.get("late", 0)
        missed = stats.get("missed", 0)
        pending = stats.get("pending", 0)
        pct = round(taken / total * 100) if total > 0 else 0

        if pct >= 80:
            status_line = "Looking good"
        elif pct >= 50:
            status_line = "Needs attention"
        else:
            status_line = "Concerning"

        text = (
            f"*Today's Adherence: {pct}%* — {status_line}\n\n"
            f"Taken on time: *{taken}*\n"
            f"Taken late: *{late}*\n"
            f"Missed: *{missed}*\n"
            f"Still pending: *{pending}*\n"
            f"Total scheduled: *{total}*"
        )
        await update.message.reply_text(text, parse_mode="Markdown")

    # ==================================================================
    # Inline keyboard callback — medicine confirmations
    # ==================================================================

    async def _medicine_callback(self, update: Update,
                                 context: ContextTypes.DEFAULT_TYPE):
        """Handle [Taken] [Snooze] [Missed] button presses on reminders."""
        self._touch_chat(update)
        query = update.callback_query
        await query.answer()

        data = query.data  # "med_{action}_{name}_{HH:MM}"
        try:
            _, action, *rest = data.split("_")
            # Name and time are separated by the last underscore
            # Rest could be ["Metformin", "08:00"] or ["Vitamin", "D", "08:00"]
            sched_time = rest[-1]
            med_name = "_".join(rest[:-1])
        except (ValueError, IndexError):
            await query.edit_message_text(
                text=query.message.text + "\n\nSorry, there was an error reading that reminder. Please try again.")
            return

        now = datetime.now(timezone.utc)
        today_str = now.strftime("%Y-%m-%d")
        now_hm = now.strftime("%H:%M")
        original_text = query.message.text or query.message.caption or ""

        if action == "taken":
            self._log_medicine_dose(med_name, sched_time, "taken", now_hm)
            await query.edit_message_text(
                text=original_text + f"\n\n*Taken at {now_hm}* — thank you.",
                parse_mode="Markdown",
            )
            # Clear pending state
            self._pending_confirm.pop(query.message.chat_id, None)

        elif action == "snooze":
            key = f"{med_name}_{sched_time}"
            self._snoozed[key] = now.timestamp() + 300  # 5 min
            snooze_until = (now + timedelta(seconds=300)).strftime("%H:%M")
            await query.edit_message_text(
                text=original_text + f"\n\n*Snoozed until {snooze_until}* — I'll remind you again then.",
                parse_mode="Markdown",
            )

        elif action == "missed":
            self._log_medicine_dose(med_name, sched_time, "missed", None)
            await query.edit_message_text(
                text=original_text + "\n\n*Marked as missed* — logged in the record.",
                parse_mode="Markdown",
            )
            self._pending_confirm.pop(query.message.chat_id, None)

    # ==================================================================
    # Free-text reply handler
    # ==================================================================

    async def _handle_text_reply(self, update: Update,
                                 context: ContextTypes.DEFAULT_TYPE):
        """Handle free-text messages.

        If there's a pending medicine confirmation for this chat, try to
        match the reply against taken/missed/late/snooze.  Otherwise,
        route the message to the DeepSeek AI agent for a contextual
        response about the patient's current condition.
        """
        self._touch_chat(update)
        text = (update.message.text or "").strip().lower()
        chat_id = update.effective_chat.id

        # Auto-register this chat for alerts (even if they never sent /start)
        if chat_id not in self._registered_chats:
            self._registered_chats.add(chat_id)
            self._save_registered_chats()

        pending = self._pending_confirm.get(chat_id)

        if pending is not None:
            # --- Medicine confirmation flow ---
            await self._handle_confirmation(update, context, chat_id,
                                            pending, text)
            return

        # --- No pending confirmation → AI agent ---
        await self._ai_chat(update, context)

    async def _handle_confirmation(self, update, context, chat_id, pending, text):
        """Process a medicine confirmation reply (taken/missed/late/snooze)."""
        med_name = pending["name"]
        sched_time = pending["sched_time"]
        now = datetime.now(timezone.utc)
        today_str = now.strftime("%Y-%m-%d")
        now_hm = now.strftime("%H:%M")

        if text in ("taken", "took", "done", "yes", "y"):
            self._log_medicine_dose(med_name, sched_time, "taken", now_hm)
            await update.message.reply_text(
                f"Got it — *{med_name}* logged as taken at {now_hm}.",
                parse_mode="Markdown")
            self._pending_confirm.pop(chat_id, None)

        elif text in ("missed", "no", "n", "skip"):
            self._log_medicine_dose(med_name, sched_time, "missed", None)
            await update.message.reply_text(
                f"Understood — *{med_name}* has been marked as missed.",
                parse_mode="Markdown")
            self._pending_confirm.pop(chat_id, None)

        elif text in ("late", "later"):
            self._log_medicine_dose(med_name, sched_time, "late", now_hm)
            await update.message.reply_text(
                f"Noted — *{med_name}* logged as taken late at {now_hm}.",
                parse_mode="Markdown")
            self._pending_confirm.pop(chat_id, None)

        elif text in ("snooze", "remind", "wait"):
            key = f"{med_name}_{sched_time}"
            self._snoozed[key] = now.timestamp() + 600
            snooze_until = (now + timedelta(seconds=600)).strftime("%H:%M")
            await update.message.reply_text(
                f"No problem — I'll remind you again at {snooze_until}.",
                parse_mode="Markdown")

        else:
            await update.message.reply_text(
                "Just reply with one of these: *taken*, *missed*, *late*, or *snooze*.\n\n"
                f"Current reminder: {med_name} at {sched_time}\n\n"
                "You can also send any other message and I'll answer based on "
                "the patient's latest data.",
                parse_mode="Markdown",
            )

    # ==================================================================
    # Voice message handler — local speech-to-text
    # ==================================================================

    async def _handle_voice(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle a voice message: download, transcribe locally, route to AI chat.

        Downloads the voice file from Telegram (Opus in OGG container),
        converts it to 16 kHz mono WAV with ffmpeg, and runs it through
        a local faster-whisper model for transcription.  The transcribed
        text is then fed into the existing AI chat pipeline exactly as if
        the user had typed it.

        The STT model is lazy-loaded on first use so it doesn't slow down
        bot startup or consume memory until actually needed.
        """
        self._touch_chat(update)
        chat_id = update.effective_chat.id
        voice = update.message.voice

        # --- Show typing while we process ---
        await context.bot.send_chat_action(chat_id=chat_id, action="typing")

        # --- Download voice file from Telegram ---
        try:
            file = await context.bot.get_file(voice.file_id)
            ogg_data = await file.download_as_bytearray()
            ogg_bytes = bytes(ogg_data)
        except Exception as e:
            print(f"[telegram_bot] Failed to download voice file: {e}")
            await update.message.reply_text(
                "Sorry, I couldn't download that voice message. Please try again "
                "or type your message instead.")
            return

        # --- Convert OGG → WAV with ffmpeg ---
        try:
            wav_bytes = self._convert_ogg_to_wav(ogg_bytes)
        except Exception as e:
            print(f"[telegram_bot] Voice conversion failed: {e}")
            await update.message.reply_text(
                "I had trouble processing that audio file. Could you try sending "
                "it again, or type your question instead?")
            return

        # --- Transcribe with local STT ---
        try:
            transcript = await self._transcribe_audio(wav_bytes)
        except Exception as e:
            print(f"[telegram_bot] Transcription failed: {e}")
            await update.message.reply_text(
                "I wasn't able to transcribe that message. The speech-to-text "
                "engine may still be loading, or the audio quality might be too low. "
                "Please try again in a moment, or type your message.")
            return

        if not transcript or not transcript.strip():
            await update.message.reply_text(
                "I didn't catch any speech in that message — it may have been "
                "too quiet or too short. Could you try speaking a bit louder "
                "or closer to the microphone?")
            return

        print(f"[telegram_bot] Voice transcribed ({chat_id}): "
              f"\"{transcript[:100]}{'…' if len(transcript) > 100 else ''}\"")

        # --- Auto-register this chat ---
        if chat_id not in self._registered_chats:
            self._registered_chats.add(chat_id)
            self._save_registered_chats()

        # --- Check for pending medicine confirmation first ---
        pending = self._pending_confirm.get(chat_id)
        if pending is not None:
            await self._handle_confirmation(update, context, chat_id,
                                            pending, transcript.strip().lower())
            return

        # --- Route to AI chat via the existing pipeline ---
        # Store transcript + voice flag so _ai_chat knows to keep it short
        context.user_data["_voice_transcript"] = transcript.strip()
        context.user_data["_is_voice"] = True
        await self._ai_chat(update, context)

    def _convert_ogg_to_wav(self, ogg_bytes: bytes) -> bytes:
        """Convert Opus/OGG audio to 16 kHz mono WAV using ffmpeg.

        Returns the WAV file contents as a bytes object.
        """
        with tempfile.NamedTemporaryFile(suffix=".ogg", delete=False) as ogg_f:
            ogg_f.write(ogg_bytes)
            ogg_path = ogg_f.name

        wav_path = ogg_path + ".wav"

        try:
            subprocess.run(
                [
                    "ffmpeg", "-y", "-i", ogg_path,
                    "-ar", "16000", "-ac", "1",
                    "-sample_fmt", "s16",
                    wav_path,
                ],
                capture_output=True,
                timeout=15,
                check=True,
            )
            with open(wav_path, "rb") as f:
                return f.read()
        finally:
            # Clean up temp files
            for p in (ogg_path, wav_path):
                try:
                    os.unlink(p)
                except OSError:
                    pass

    async def _transcribe_audio(self, wav_bytes: bytes) -> str:
        """Transcribe WAV audio to text using a local faster-whisper model.

        The model is loaded lazily on first call and cached for subsequent
        messages.  Uses the ``tiny.en`` model (English-optimised, ~75 MB)
        which runs well on Raspberry Pi 5.
        """
        # Ensure the model is loaded (runs in a thread to avoid blocking)
        if self._stt_model is None and not self._stt_model_loading:
            self._stt_model_loading = True
            loop = asyncio.get_event_loop()
            await loop.run_in_executor(None, self._load_stt_model)

        if self._stt_model is None:
            return ""  # Model failed to load

        # Write WAV to a temp file (faster-whisper needs a file path)
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            f.write(wav_bytes)
            wav_path = f.name

        try:
            # Run transcription in a thread to keep the event loop responsive
            loop = asyncio.get_event_loop()
            result = await loop.run_in_executor(
                None, self._run_transcription, wav_path)
            return result
        finally:
            try:
                os.unlink(wav_path)
            except OSError:
                pass

    def _load_stt_model(self):
        """Load the faster-whisper model (called in a worker thread)."""
        try:
            from faster_whisper import WhisperModel

            print("[telegram_bot] Loading speech-to-text model "
                  "(faster-whisper tiny.en, ~75 MB)…")
            self._stt_model = WhisperModel(
                "tiny.en",
                device="cpu",
                compute_type="int8",  # fastest on ARM CPU
            )
            print("[telegram_bot] Speech-to-text model loaded.")
        except ImportError:
            print("[telegram_bot] faster-whisper not installed. "
                  "Run: pip install faster-whisper")
            self._stt_model = False  # Mark as failed so we don't retry
        except Exception as e:
            print(f"[telegram_bot] Failed to load STT model: {e}")
            self._stt_model = False
        finally:
            self._stt_model_loading = False

    def _run_transcription(self, wav_path: str) -> str:
        """Run the transcription on a WAV file (called in a worker thread).

        Returns the transcribed text, or an empty string on failure.
        """
        if self._stt_model is None or self._stt_model is False:
            return ""

        try:
            segments, info = self._stt_model.transcribe(
                wav_path,
                beam_size=5,
                vad_filter=True,  # filter out silence / non-speech
            )
            text = " ".join(seg.text.strip() for seg in segments)
            return text
        except Exception as e:
            print(f"[telegram_bot] Transcription error: {e}")
            return ""

    # ==================================================================
    # Scheduled job: reminder checker (every 30 s)
    # ==================================================================

    async def _check_reminders(self, context: ContextTypes.DEFAULT_TYPE):
        """Check medicine and meal schedules and send reminders as needed."""
        now = datetime.now(timezone.utc)
        now_mins = now.hour * 60 + now.minute
        today_str = now.strftime("%Y-%m-%d")
        chat_ids = self._resolve_chat_ids("Reminders")

        if not chat_ids:
            return

        # --- Medicine reminders ---
        meds = self._get_medicine_schedule()
        for med in meds:
            name = med.get("name", "")
            dosage = med.get("dosage", "")
            for sched_time in med.get("times", []):
                key = f"{name}_{sched_time}"

                # Parse HH:MM
                try:
                    h, m = sched_time.split(":")
                    sched_mins = int(h) * 60 + int(m)
                except (ValueError, IndexError):
                    continue

                # Window: REMINDER_ADVANCE_MIN before → 5 min after scheduled time
                window_start = sched_mins - TELEGRAM_REMINDER_ADVANCE_MIN
                window_end = sched_mins + 5

                if not (window_start <= now_mins <= window_end):
                    continue

                # Skip if already reminded today
                if key in self._reminded_today:
                    continue

                # Skip if snoozed and not expired
                if key in self._snoozed:
                    if now.timestamp() < self._snoozed[key]:
                        continue
                    else:
                        del self._snoozed[key]

                # Check if dose already taken today
                if self._dose_already_logged(name, sched_time, today_str):
                    self._reminded_today.add(key)
                    continue

                # Send reminder
                keyboard = InlineKeyboardMarkup([
                    [
                        InlineKeyboardButton(
                            "Taken", callback_data=f"med_taken_{key}"),
                        InlineKeyboardButton(
                            "Snooze", callback_data=f"med_snooze_{key}"),
                        InlineKeyboardButton(
                            "Missed", callback_data=f"med_missed_{key}"),
                    ]
                ])
                text = (
                    f"*Medicine Reminder*\n\n"
                    f"Time for *{name}* ({dosage}) — "
                    f"scheduled for {sched_time}.\n\n"
                    f"Please tap one of the buttons below to confirm."
                )

                for cid in chat_ids:
                    try:
                        msg = await context.bot.send_message(
                            chat_id=cid, text=text, parse_mode="Markdown",
                            reply_markup=keyboard,
                        )
                        # Store pending confirmation for text-reply support
                        self._pending_confirm[cid] = {
                            "name": name, "dosage": dosage,
                            "sched_time": sched_time,
                        }
                    except Exception:
                        pass

                self._reminded_today.add(key)

        # --- Meal reminders ---
        meals = self._get_meal_schedule()
        meal_times = []
        if meals.get("breakfast"):
            meal_times.append(("Breakfast", meals["breakfast"]))
        if meals.get("lunch"):
            meal_times.append(("Lunch", meals["lunch"]))
        if meals.get("dinner"):
            meal_times.append(("Dinner", meals["dinner"]))
        for snack in meals.get("snacks", []):
            meal_times.append(("Snack", snack))

        for meal_name, sched_time in meal_times:
            meal_key = f"meal_{meal_name}_{sched_time}"
            try:
                h, m = sched_time.split(":")
                sched_mins = int(h) * 60 + int(m)
            except (ValueError, IndexError):
                continue

            if not (sched_mins - TELEGRAM_REMINDER_ADVANCE_MIN <= now_mins <= sched_mins + 5):
                continue
            if meal_key in self._reminded_today:
                continue

            text = (
                f"*Meal Reminder*\n\n"
                f"Time for *{meal_name}* — scheduled for {sched_time}."
            )
            for cid in chat_ids:
                try:
                    await context.bot.send_message(
                        chat_id=cid, text=text, parse_mode="Markdown")
                except Exception:
                    pass
            self._reminded_today.add(meal_key)

    # ==================================================================
    # Scheduled job: alert checker (every 60 s)
    # ==================================================================

    # ==================================================================
    # Scheduled job: vital threshold monitor (every 60 s)
    # ==================================================================

    # Normal ranges based on NEWS2 score-0 bands
    VITAL_NORMALS = {
        "heart_rate":       (51, 90, "BPM"),
        "spo2":             (96, 100, "%"),
        "respiratory_rate": (12, 20, "bpm"),
        "temperature_c":    (36.1, 38.0, "°C"),
        "systolic_bp":      (111, 219, "mmHg"),
    }

    VITAL_LABELS = {
        "heart_rate": "Heart Rate",
        "spo2": "SpO₂",
        "respiratory_rate": "Respiratory Rate",
        "temperature_c": "Temperature",
        "systolic_bp": "Systolic BP",
    }

    # Alert on the very first abnormal reading — no delay
    ABNORMAL_CONSECUTIVE_NEEDED = 1
    # Re-alert every minute while vital stays abnormal
    VITAL_WARNING_COOLDOWN_S = 60

    async def _check_vital_thresholds(self, context: ContextTypes.DEFAULT_TYPE):
        """Monitor each vital sign against normal ranges every minute.

        Tracks consecutive out-of-range readings.  If any vital has been
        abnormal for 3+ consecutive checks (3 minutes), sends a batched
        warning to all registered chats.  Cooldown prevents spam — each
        vital won't re-fire for 5 minutes unless it gets significantly worse.
        """
        chat_ids = self._resolve_chat_ids("Warnings")
        if not chat_ids:
            print("[telegram_bot] Vital check skipped — no registered chats. "
                  "Send any message to the bot first.")
            return

        snap = self.registry.read_all()
        vitals = self._extract_vitals(snap)

        # Debug: log every check
        print(f"[telegram_bot] Vital check: "
              f"HR={vitals.get('heart_rate')} "
              f"SpO2={vitals.get('spo2')} "
              f"RR={vitals.get('respiratory_rate')} "
              f"Temp={vitals.get('temperature_c')} "
              f"BP={vitals.get('systolic_bp')}")

        # Record this reading
        reading = {
            "ts": time.time(),
            "heart_rate": vitals.get("heart_rate"),
            "spo2": vitals.get("spo2"),
            "respiratory_rate": vitals.get("respiratory_rate"),
            "temperature_c": vitals.get("temperature_c"),
            "systolic_bp": vitals.get("systolic_bp"),
        }
        self._vital_history.append(reading)

        # Need enough history
        if len(self._vital_history) < self.ABNORMAL_CONSECUTIVE_NEEDED:
            return

        # Collect abnormals that have persisted
        alerts = []

        for key, (lo, hi, unit) in self.VITAL_NORMALS.items():
            val = reading.get(key)
            if val is None:
                continue

            is_abnormal = val < lo or val > hi

            if not is_abnormal:
                continue

            # Check if abnormal for N consecutive readings
            consecutive = 0
            for past in reversed(list(self._vital_history)[:-1]):
                pv = past.get(key)
                if pv is None:
                    break
                if pv < lo or pv > hi:
                    consecutive += 1
                else:
                    break

            if consecutive < self.ABNORMAL_CONSECUTIVE_NEEDED:
                continue

            # Check cooldown
            warn_key = f"vital_{key}"
            last_warn = self._vital_warnings_sent.get(warn_key, 0)
            if time.time() - last_warn < self.VITAL_WARNING_COOLDOWN_S:
                continue

            # Determine severity
            if key == "heart_rate":
                if val < 40: severity = "critically low"
                elif val < 51: severity = "low"
                elif val > 130: severity = "critically high"
                elif val > 110: severity = "elevated"
                else: severity = "borderline high"
            elif key == "spo2":
                if val < 91: severity = "critically low"
                elif val < 94: severity = "low"
                else: severity = "borderline low"
            elif key == "respiratory_rate":
                if val < 8: severity = "critically low"
                elif val < 12: severity = "low"
                elif val > 24: severity = "critically high"
                elif val > 20: severity = "elevated"
                else: severity = "borderline"
            elif key == "temperature_c":
                if val < 35.0: severity = "hypothermic"
                elif val < 36.0: severity = "low"
                elif val > 39.0: severity = "hyperthermic"
                else: severity = "elevated"
            elif key == "systolic_bp":
                if val < 90: severity = "critically low"
                elif val < 101: severity = "low"
                elif val > 219: severity = "critically high"
                else: severity = "borderline"

            trend = self._vital_trend(key)
            alerts.append({
                "label": self.VITAL_LABELS[key],
                "value": val,
                "unit": unit,
                "normal": f"{lo}–{hi}",
                "severity": severity,
                "key": warn_key,
                "trend": trend,
            })

        if not alerts:
            print("[telegram_bot] Vital check — all vitals within normal range.")
            return

        print(f"[telegram_bot] Sending vital warnings: "
              f"{[a['label'] + '=' + str(a['value']) for a in alerts]}")

        # Build a single batched warning message
        lines = [
            "*Vital Sign Alert*\n",
            f"Some of the patient's vital signs are currently outside "
            f"their normal range:\n",
        ]

        for a in alerts:
            trend_word = {"rising": "and rising", "falling": "and falling", "stable": "and stable"}.get(
                a["trend"], "")
            lines.append(
                f"  *{a['label']}*: {a['value']:.1f} {a['unit']} "
                f"({a['severity']}, {trend_word})\n"
                f"  Normal range: {a['normal']} {a['unit']}")

        lines.append(
            f"\nI'm monitoring these continuously and will update you "
            f"if anything changes. Alerts repeat while values stay "
            f"outside normal range.")

        text = "\n".join(lines)
        for cid in chat_ids:
            try:
                await context.bot.send_message(
                    chat_id=cid, text=text, parse_mode="Markdown")
            except Exception:
                pass

        # Set cooldowns for all alerted vitals
        for a in alerts:
            self._vital_warnings_sent[a["key"]] = time.time()

    def _vital_trend(self, key):
        """Determine if a vital is rising, falling, or stable over recent history."""
        vals = [r.get(key) for r in list(self._vital_history)[-5:]
                if r.get(key) is not None]
        if len(vals) < 3:
            return "stable"
        first_half = sum(vals[:len(vals)//2]) / (len(vals)//2)
        second_half = sum(vals[len(vals)//2:]) / (len(vals) - len(vals)//2)
        if second_half > first_half * 1.05:
            return "rising"
        elif second_half < first_half * 0.95:
            return "falling"
        return "stable"

    # ==================================================================
    # Scheduled job: deterioration alert checker (every 60 s)
    # ==================================================================

    async def _check_alerts(self, context: ContextTypes.DEFAULT_TYPE):
        """Monitor deterioration risk and send alerts when thresholds crossed.

        Uses the same 4-rule logic as EarlyWarningTab._run_auto_logger() with
        cooldowns to prevent alert fatigue.
        """
        chat_ids = self._resolve_chat_ids("Warnings")
        if not chat_ids:
            return

        snap = self.registry.read_all()
        vitals = self._extract_vitals(snap)

        # --- Rule 1: NEWS2 ≥ 7 (high clinical risk) ---
        rr = vitals.get("respiratory_rate")
        spo2 = vitals.get("spo2")
        temp = vitals.get("temperature_c")
        hr = vitals.get("heart_rate")
        sbp = vitals.get("systolic_bp")
        acvpu_code = vitals.get("acvpu_code")
        oxygen = vitals.get("oxygen")

        news2_total = None
        if all(v is not None for v in [rr, spo2, temp, hr, sbp, acvpu_code, oxygen]):
            scores = compute_all(
                rr=rr, spo2=spo2, temp_c=temp, hr=hr,
                systolic_bp=sbp, acvpu_code=acvpu_code,
                air_or_oxygen=oxygen,
            )
            news2_total = scores["total"]

            if (news2_total >= self.NEWS2_HIGH_THRESHOLD
                    and self._can_alert("news2_high")):
                prev = self._last_news2_logged
                should_send = False
                if prev is None:
                    should_send = True
                elif news2_total >= prev + 2:
                    should_send = True

                if should_send:
                    self._last_news2_logged = news2_total
                    vitals_str = self._vitals_str(vitals)
                    text = (
                        f"*Deterioration Alert — NEWS2 Score: {news2_total}/15*\n\n"
                        f"The patient's NEWS2 score has reached the high clinical "
                        f"risk threshold. This warrants immediate attention.\n\n"
                        f"*Current vitals:* {vitals_str}\n"
                        f"*Risk band:* {scores['risk']}\n\n"
                        f"Please assess the patient as soon as possible."
                    )
                    for cid in chat_ids:
                        try:
                            await context.bot.send_message(
                                chat_id=cid, text=text, parse_mode="Markdown")
                        except Exception:
                            pass
                    self._set_cooldown("news2_high")
                    self._log_telegram_event(
                        f"NEWS2 escalation: {news2_total}",
                        f"Telegram alert. Vitals: {vitals_str}", 0.80,
                    )

            # Reset tracker when NEWS2 drops back below threshold
            if news2_total < self.NEWS2_HIGH_THRESHOLD:
                self._last_news2_logged = None

        # --- Rule 2: High risk score from DB ---
        if self.db:
            try:
                risk_rows = self.db.query_risk_scores(limit=1)
                if risk_rows:
                    r = risk_rows[0]
                    score = r.get("score", 0)
                    band = r.get("risk_band", "low")

                    if score >= 75 and self._can_alert("high_risk"):
                        vitals_str = self._vitals_str(vitals)
                        text = (
                            f"*High Deterioration Risk: {score}/100*\n\n"
                            f"Risk band: *{band.upper()}*\n"
                            f"Current vitals: {vitals_str}\n\n"
                            f"*What's driving this:*\n{r.get('driver_summary', 'No specific drivers identified.')}\n\n"
                            f"An immediate clinical review is recommended."
                        )
                        for cid in chat_ids:
                            try:
                                await context.bot.send_message(
                                    chat_id=cid, text=text, parse_mode="Markdown")
                            except Exception:
                                pass
                        self._set_cooldown("high_risk")
                        self._log_telegram_event(
                            f"High risk: {score}/100",
                            f"Telegram alert. {r.get('driver_summary', '')}", 0.85,
                        )
            except Exception:
                pass

    # ==================================================================
    # Scheduled job: periodic status report
    # ==================================================================

    async def _send_status_report(self, context: ContextTypes.DEFAULT_TYPE):
        """Send a periodic summary of the patient's status."""
        chat_ids = self._resolve_chat_ids("Status")
        if not chat_ids:
            return

        snap = self.registry.read_all()
        vitals = self._extract_vitals(snap)

        hr = vitals.get("heart_rate", "—")
        spo2 = vitals.get("spo2", "—")
        temp = vitals.get("temperature_c")
        rr = vitals.get("respiratory_rate", "—")
        sbp = vitals.get("systolic_bp", "—")

        lines = [
            "*Patient Status Update*\n",
            f"Time: {datetime.now(timezone.utc).strftime('%H:%M UTC')}\n",
            f"  HR: *{hr}* BPM  |  SpO2: *{spo2}*%  |  RR: *{rr}* bpm",
        ]
        if temp is not None:
            lines.append(f"  Temp: *{temp:.1f}* C  |  BP: *{sbp}* mmHg")

        # NEWS2 if available
        rr_v = vitals.get("respiratory_rate")
        spo2_v = vitals.get("spo2")
        temp_v = vitals.get("temperature_c")
        hr_v = vitals.get("heart_rate")
        sbp_v = vitals.get("systolic_bp")
        acvpu_v = vitals.get("acvpu_code")
        o2_v = vitals.get("oxygen")

        if all(v is not None for v in [rr_v, spo2_v, temp_v, hr_v, sbp_v, acvpu_v, o2_v]):
            scores = compute_all(
                rr=rr_v, spo2=spo2_v, temp_c=temp_v, hr=hr_v,
                systolic_bp=sbp_v, acvpu_code=acvpu_v, air_or_oxygen=o2_v,
            )
            lines.append(
                f"  NEWS2: *{scores['total']}/15* ({scores['risk']} risk)")

        # Risk score
        if self.db:
            try:
                risk_rows = self.db.query_risk_scores(limit=1)
                if risk_rows:
                    r = risk_rows[0]
                    lines.append(
                        f"  Risk Score: *{r['score']}/100* "
                        f"({r['risk_band']})")
            except Exception:
                pass

        # Adherence
        if self.db:
            try:
                stats = self.db.get_todays_medicine_stats()
                total = stats.get("total", 0)
                if total > 0:
                    pct = round(stats["taken"] / total * 100)
                    lines.append(
                        f"  Adherence: *{pct}%* "
                        f"(taken: {stats['taken']}, late: {stats['late']}, "
                        f"missed: {stats['missed']}, pending: {stats['pending']})")
            except Exception:
                pass

        text = "\n".join(lines)
        for cid in chat_ids:
            try:
                await context.bot.send_message(
                    chat_id=cid, text=text, parse_mode="Markdown")
            except Exception:
                pass

    # ==================================================================
    # Scheduled job: midnight reset
    # ==================================================================

    async def _reset_daily_tracking(self, context: ContextTypes.DEFAULT_TYPE):
        """Clear the reminded-today set at midnight."""
        self._reminded_today.clear()
        self._snoozed.clear()
        self._pending_confirm.clear()

    # ==================================================================
    # Alert cooldown helpers
    # ==================================================================

    def _can_alert(self, trigger_key):
        """Return True if the cooldown for *trigger_key* has elapsed."""
        last = self._alert_cooldowns.get(trigger_key, 0)
        return (time.time() - last) >= TELEGRAM_ALERT_COOLDOWN_S

    def _set_cooldown(self, trigger_key):
        """Start the cooldown timer for *trigger_key*."""
        self._alert_cooldowns[trigger_key] = time.time()

    # ==================================================================
    # Helper: extract vitals from registry snapshot
    # ==================================================================

    def _extract_vitals(self, snap):
        """Pull all 7 NEWS2 parameters from a registry snapshot."""
        max3 = snap.get("max30102", {}) or {}
        bme = snap.get("bme280", {}) or {}
        mlx = snap.get("mlx90614", {}) or {}
        mbp = snap.get("manual_bp", {}) or {}
        mox = snap.get("manual_oxygen", {}) or {}
        acvpu_data = snap.get("acvpu", {}) or {}

        return {
            "heart_rate": max3.get("heart_rate"),
            "spo2": max3.get("spo2"),
            "temperature_c": (mlx.get("temperature_c")
                              if mlx.get("temperature_c") is not None
                              else bme.get("temperature_c")),
            "respiratory_rate": bme.get("respiratory_rate"),
            "systolic_bp": mbp.get("value"),
            "acvpu_code": acvpu_data.get("value"),
            "acvpu_label": acvpu_data.get("label"),
            "oxygen": mox.get("value"),
        }

    @staticmethod
    def _fmt_val(val, unit=""):
        """Format a value with its unit, or return '—' if None."""
        if val is None:
            return "—"
        if isinstance(val, float):
            return f"{val:.1f} {unit}".strip()
        return f"{val} {unit}".strip()

    def _data_freshness(self, snap):
        """Return a human-readable string describing data freshness."""
        now = time.time()
        ages = []
        for key in ("max30102", "bme280", "mlx90614"):
            sensor = snap.get(key, {}) or {}
            ts = sensor.get("timestamp")
            if ts:
                age_s = now - ts
                ages.append(f"{key}: {age_s:.0f}s ago")
        if ages:
            return "Data age: " + " | ".join(ages)
        return "No sensor timestamps available."

    @staticmethod
    def _vitals_str(vitals):
        """Format vital signs as a compact comma-separated string."""
        parts = []
        if vitals.get("heart_rate") is not None:
            parts.append(f"HR={vitals['heart_rate']}")
        if vitals.get("spo2") is not None:
            parts.append(f"SpO₂={vitals['spo2']}%")
        if vitals.get("systolic_bp") is not None:
            parts.append(f"BP={vitals['systolic_bp']}")
        if vitals.get("respiratory_rate") is not None:
            parts.append(f"RR={vitals['respiratory_rate']}")
        if vitals.get("temperature_c") is not None:
            parts.append(f"Temp={vitals['temperature_c']:.1f}°C")
        if vitals.get("oxygen") is not None:
            parts.append(f"O₂={vitals['oxygen']}")
        return ", ".join(parts) if parts else "no vitals available"

    # ==================================================================
    # Helper: schedule loading from DB settings
    # ==================================================================

    def _get_meal_schedule(self):
        """Return meal schedule dict from DB, or default."""
        default = {"breakfast": "08:00", "lunch": "12:30", "dinner": "18:00",
                   "snacks": []}
        if self.db is None:
            return default
        try:
            raw = self.db.get_setting("meal_schedule")
            return json.loads(raw) if raw else default
        except (json.JSONDecodeError, TypeError):
            return default

    def _get_medicine_schedule(self):
        """Return medicine schedule list from DB, or default (empty list)."""
        if self.db is None:
            return []
        try:
            raw = self.db.get_setting("medicine_schedule")
            return json.loads(raw) if raw else []
        except (json.JSONDecodeError, TypeError):
            return []

    # ==================================================================
    # Helper: check if dose already logged today
    # ==================================================================

    def _dose_already_logged(self, med_name, sched_time, today_str):
        """Check the medicine_log table to see if this dose has been recorded."""
        if self.db is None:
            return False
        try:
            # Query today's medicine log entries
            rows = self.db.query_medicine_log(limit=500, since=today_str,
                                              until=today_str)
            for r in rows:
                if (r.get("medicine_name") == med_name
                        and r.get("scheduled_time") == sched_time
                        and r.get("status") in ("taken", "late", "missed")):
                    return True
        except Exception:
            pass
        return False

    # ==================================================================
    # Helper: log a medicine dose
    # ==================================================================

    def _log_medicine_dose(self, med_name, sched_time, status, actual_time):
        """Insert a medicine_log row for a confirmed/reported dose."""
        if self.db is None:
            return
        try:
            now = datetime.now(timezone.utc)
            today_str = now.strftime("%Y-%m-%d")
            self.db.insert_medicine_log(
                medicine_date=today_str,
                medicine_name=med_name,
                scheduled_time=sched_time,
                actual_time=actual_time,
                status=status,
                notes=f"Confirmed via Telegram bot at "
                      f"{now.strftime('%H:%M:%S')}",
            )
        except Exception as e:
            print(f"[telegram_bot] Failed to log dose: {e}")

    # ==================================================================
    # Helper: log a clinical event from Telegram
    # ==================================================================

    def _log_telegram_event(self, label, notes, confidence):
        """Write a clinical event triggered by the Telegram bot."""
        if self.db is None:
            return
        try:
            self.db.insert_clinical_event(
                event_type="auto_flag",
                event_label=label,
                notes=notes,
                confidence=confidence,
                recorded_by="telegram_bot",
            )
        except Exception as e:
            print(f"[telegram_bot] Failed to log event: {e}")

    # ==================================================================
    # AI Chat Agent — DeepSeek-powered clinical assistant
    # ==================================================================

    async def _ai_chat(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Route a free-text message to the DeepSeek AI for a contextual reply.

        Builds a patient snapshot (vitals, NEWS2, PPG, history, profile),
        sends it along with the user's question to DeepSeek, and returns
        the AI's response.  Shows a typing indicator while waiting.
        """
        # Check for a voice transcript first (set by _handle_voice)
        is_voice = context.user_data.pop("_is_voice", False)
        user_text = (
            context.user_data.pop("_voice_transcript", None)
            or update.message.text
            or ""
        )
        chat_id = update.effective_chat.id

        # --- Show typing indicator ---
        await context.bot.send_chat_action(
            chat_id=chat_id, action="typing")

        # --- Build patient context ---
        context_snapshot = self._build_ai_context()

        # --- Build messages for the API ---
        if is_voice:
            # Voice: short, direct, spoken-word style
            system_msg = (
                "You are a clinical monitoring assistant integrated into a "
                "NEWS2 patient monitoring dashboard. You have access to the "
                "patient's real-time vital signs, PPG-derived cardiovascular "
                "metrics, recent history, deterioration risk scores, and "
                "medical profile.\n\n"
                "CRITICAL: The user sent a voice message. Your response must be "
                "short and spoken-word friendly — imagine you're answering "
                "a quick question out loud.\n\n"
                "Rules:\n"
                "- Keep your answer to 2-4 sentences total. Be direct.\n"
                "- Give the key number or finding first, then brief context.\n"
                "- No bullet points, no paragraphs, no structured breakdowns.\n"
                "- Speak in a calm, professional tone. You're talking to a clinician.\n"
                "- If something is concerning, say so plainly and suggest assessment.\n"
                "- Never make a definitive diagnosis or prescribe treatment.\n"
                "- Do NOT include disclaimers — just answer the question.\n\n"
                "You are a decision-support aid, not a replacement for clinical judgement.\n"
            )
            user_msg = (
                f"Patient data:\n{context_snapshot}\n\n"
                f"Voice question: \"{user_text}\"\n\n"
                f"Answer in 2-4 sentences. Give the number/finding, "
                f"then one line of clinical context. No disclaimers, no "
                f"bullet points, no structured format."
            )
        else:
            # Text: thorough clinical analysis
            system_msg = (
                "You are a clinical monitoring assistant integrated into a "
                "NEWS2 patient monitoring dashboard. You have access to the "
                "patient's real-time vital signs, PPG-derived cardiovascular "
                "metrics, recent history, deterioration risk scores, and "
                "medical profile.\n\n"
                "Key traits:\n"
                "- Speak in a calm, clear, and professional tone.\n"
                "- You are speaking to a clinician or caregiver, not the patient.\n"
                "- Interpret the data in clinical context — explain what "
                "combinations of signs may indicate.\n"
                "- If something looks concerning, flag it clearly with reasoning.\n"
                "- Never make a definitive diagnosis or prescribe treatment.\n"
                "- Always remind the user that this is a decision-support tool "
                "and clinical judgement is required.\n"
                "- Keep responses concise but thorough (3-5 paragraphs max).\n"
                "- Use bullet points for lists of findings.\n"
                "- Reference specific numbers from the patient's data when relevant.\n\n"
                "You are NOT a replacement for medical professionals. You are "
                "a decision-support aid that helps clinicians interpret the data.\n"
            )
            user_msg = (
                f"Here is the patient's current data:\n\n"
                f"{context_snapshot}\n\n"
                f"The clinician asks: \"{user_text}\"\n\n"
                f"Respond with a clinically-informed analysis. If the question "
                f"is about the patient's condition, interpret the available data. "
                f"If it's a general medical question, answer based on your knowledge "
                f"while referencing the patient's data where relevant."
            )

        messages = [
            {"role": "system", "content": system_msg},
            {"role": "user", "content": user_msg},
        ]

        # --- Call DeepSeek ---
        api_key = self._load_deepseek_key()
        if not api_key:
            await update.message.reply_text(
                "I can't access the AI service right now — the DeepSeek API key "
                "hasn't been configured. You can set it up in the AI Analysis tab "
                "of the dashboard, or by setting the DEEPSEEK_API_KEY environment variable.",
                parse_mode="Markdown",
            )
            return

        try:
            response = await self._call_deepseek_async(api_key, messages)
            if response:
                # Telegram has a 4096-char limit per message
                if len(response) > 4000:
                    response = response[:4000] + "\n\n…_(truncated)_"
                await update.message.reply_text(
                    response, parse_mode="Markdown")
            else:
                await update.message.reply_text(
                    "I wasn't able to generate a response — please try again.")
        except Exception as e:
            await update.message.reply_text(
                f"Sorry, the AI analysis isn't available at the moment: {e}",
                parse_mode="Markdown")

    def _build_ai_context(self):
        """Build a comprehensive patient snapshot for the AI.

        Includes live vitals, NEWS2 scores, PPG metrics, detailed data log
        (last 30 readings + hourly stats over 1h/6h/24h), PPG features
        history, risk scores, clinical events, medicine adherence, and
        patient profile.  This gives the AI enough data to answer questions
        about trends, patterns, and deterioration.
        """
        parts = ["Current Patient Snapshot:\n"]
        snap = self.registry.read_all()

        # --- Live vitals ---
        max3 = snap.get("max30102", {}) or {}
        bme = snap.get("bme280", {}) or {}
        mlx = snap.get("mlx90614", {}) or {}
        mbp = snap.get("manual_bp", {}) or {}
        mox = snap.get("manual_oxygen", {}) or {}
        acvpu_data = snap.get("acvpu", {}) or {}

        hr = max3.get("heart_rate")
        spo2 = max3.get("spo2")
        temp = mlx.get("temperature_c") or bme.get("temperature_c")
        rr = bme.get("respiratory_rate")
        sbp = mbp.get("value")
        o2 = mox.get("value")
        acvpu = acvpu_data.get("label")

        parts.append("Vital Signs:")
        parts.append(f"  Heart Rate: {hr if hr else '—'} BPM")
        parts.append(f"  SpO₂: {spo2 if spo2 else '—'}%")
        parts.append(f"  Temperature: {temp:.1f}°C" if temp is not None
                     else "  Temperature: —")
        parts.append(f"  Respiratory Rate: {rr if rr else '—'} bpm")
        parts.append(f"  Systolic BP: {sbp if sbp else '—'} mmHg")
        parts.append(f"  Oxygen: {o2 or '—'}")
        parts.append(f"  ACVPU: {acvpu or '—'}")

        # --- NEWS2 computation ---
        rr_v = bme.get("respiratory_rate")
        temp_v = mlx.get("temperature_c") or bme.get("temperature_c")
        acvpu_v = acvpu_data.get("value")
        oxygen_v = mox.get("value")

        if all(v is not None for v in [rr_v, spo2, temp_v, hr, sbp, acvpu_v, oxygen_v]):
            scores = compute_all(
                rr=rr_v, spo2=spo2, temp_c=temp_v, hr=hr,
                systolic_bp=sbp, acvpu_code=acvpu_v,
                air_or_oxygen=oxygen_v,
            )
            parts.append(f"\nNEWS2 Score: {scores['total']}/15 "
                         f"({scores['risk']} clinical risk)")
            parts.append(f"  Sub-scores: RR={scores['rr_score']}, "
                         f"SpO₂={scores['spo2_score']}, "
                         f"Temp={scores['temp_score']}, "
                         f"HR={scores['hr_score']}, "
                         f"BP={scores['bp_score']}, "
                         f"ACVPU={scores['acvpu_score']}")
        else:
            parts.append("\nNEWS2 Score: incomplete — missing parameters")

        # --- PPG-derived metrics ---
        raw = snap.get("max30102_raw", {}) or {}
        ppg_source = raw.get("source", "none")
        analysis = raw.get("analysis")
        if analysis:
            parts.append(f"\nPPG Metrics (source: {ppg_source}):")
            ppg_hr = analysis.get("hr")
            if ppg_hr:
                parts.append(f"  PPG Heart Rate: {ppg_hr} BPM")
            hrv = analysis.get("hrv", {}) or {}
            if hrv.get("sdnn_ms"):
                parts.append(f"  SDNN: {hrv['sdnn_ms']:.0f} ms "
                             f"(HRV — autonomic tone)")
            if hrv.get("rmssd_ms"):
                parts.append(f"  RMSSD: {hrv['rmssd_ms']:.0f} ms "
                             f"(short-term HRV)")
            if hrv.get("pnn50") is not None:
                parts.append(f"  pNN50: {hrv['pnn50']:.1f}%")
            pi = analysis.get("pi", {}) or {}
            if pi.get("value"):
                parts.append(f"  Perfusion Index: {pi['value']:.2f}% "
                             f"({pi.get('trend', 'stable')})")
            morph = analysis.get("morphology", {}) or {}
            if morph.get("upstroke_ms"):
                parts.append(f"  Upstroke Time: {morph['upstroke_ms']} ms")
            quality = analysis.get("signal_quality", {}) or {}
            if quality.get("score"):
                parts.append(f"  Signal Quality: {quality['score']}/100"
                             f"{' (motion artifact!)' if quality.get('motion_artifact') else ''}")
            resp = analysis.get("resp_rr", {}) or {}
            if resp.get("rr_estimate"):
                parts.append(f"  PPG Resp Rate: {resp['rr_estimate']:.0f} bpm "
                             f"({resp.get('method', '')})")
        else:
            parts.append(f"\nPPG Metrics: not available "
                          f"(source: {ppg_source})")

        # ==================================================================
        # DETAILED DATA LOG — the AI's window into patient history
        # ==================================================================
        if self.db:
            # --- Last 30 readings (detailed trend visibility) ---
            try:
                recent = self.db.query_readings(limit=30)
                if recent:
                    parts.append(f"\nLast {len(recent)} Readings (newest → oldest):")
                    for r in recent:
                        ts = (r.get("timestamp") or "")[:16].replace("T", " ")
                        h = r.get("heart_rate") or "—"
                        s = r.get("spo2") or "—"
                        t = r.get("temperature_c")
                        rrate = r.get("respiratory_rate")
                        bp = r.get("systolic_bp")
                        n = r.get("news2_total")
                        risk = r.get("clinical_risk") or ""
                        acvpu_c = r.get("acvpu_code") or ""
                        o2_stat = r.get("air_or_oxygen") or ""

                        extras = []
                        if t is not None:
                            extras.append(f"T={t:.1f}°C")
                        if rrate is not None:
                            extras.append(f"RR={rrate}")
                        if bp is not None:
                            extras.append(f"BP={bp}")
                        if acvpu_c:
                            extras.append(f"ACVPU={acvpu_c}")
                        if o2_stat:
                            extras.append(f"O₂={o2_stat}")

                        n_str = f"NEWS2={n}" if n is not None else ""
                        extras_str = " | ".join(extras) if extras else ""
                        parts.append(
                            f"  {ts}: HR={h}, SpO₂={s}% "
                            f"{extras_str} {n_str} {risk}".strip())
            except Exception:
                pass

            # --- Hourly stats summary (min/max/mean for key parameters) ---
            try:
                now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
                for label, hours in [("Last 1 hour", 1), ("Last 6 hours", 6),
                                     ("Last 24 hours", 24)]:
                    since = (datetime.now(timezone.utc)
                             - timedelta(hours=hours)).isoformat().replace("+00:00", "Z")
                    rows = self.db.query_readings(limit=10000, since=since, until=now_iso)
                    if rows and len(rows) >= 2:
                        self._append_stats_summary(parts, label, rows)
            except Exception:
                pass

            # --- PPG features history (last 10 rows) ---
            try:
                ppg_rows = self.db.query_ppg_features(limit=10)
                if ppg_rows:
                    parts.append("\nPPG Features History (last 10 windows, newest → oldest):")
                    for pf in ppg_rows:
                        ts = (pf.get("timestamp") or "")[:16].replace("T", " ")
                        rmssd = pf.get("rmssd_mean")
                        pi = pf.get("pi_mean")
                        qual = pf.get("quality_mean")
                        ppg_rr = pf.get("ppg_rr_mean")
                        src = pf.get("source", "?")
                        items = []
                        if rmssd is not None:
                            items.append(f"RMSSD={rmssd:.0f}ms")
                        if pi is not None:
                            items.append(f"PI={pi:.2f}%")
                        if qual is not None:
                            items.append(f"Qual={qual:.0f}")
                        if ppg_rr is not None:
                            items.append(f"PPG-RR={ppg_rr:.0f}")
                        parts.append(f"  {ts} ({src}): {', '.join(items)}")
            except Exception:
                pass

            # --- Recent clinical events ---
            try:
                events = self.db.query_clinical_events(limit=10)
                if events:
                    parts.append("\nRecent Clinical Events (last 10):")
                    for ev in events:
                        ts = (ev.get("timestamp") or "")[:16].replace("T", " ")
                        etype = ev.get("event_type", "?")
                        label = ev.get("event_label", "")
                        conf = ev.get("confidence")
                        conf_str = f" (confidence: {conf:.0%})" if conf else ""
                        by = ev.get("recorded_by", "")
                        by_str = f" via {by}" if by else ""
                        parts.append(f"  {ts}: [{etype}] {label}{conf_str}{by_str}")
            except Exception:
                pass

        # --- Risk scores ---
        if self.db:
            try:
                risk_rows = self.db.query_risk_scores(limit=5)
                if risk_rows:
                    parts.append("\nDeterioration Risk Score History (last 5):")
                    for r in risk_rows:
                        ts = (r.get("timestamp") or "")[:16].replace("T", " ")
                        parts.append(
                            f"  {ts}: {r['score']}/100 ({r['risk_band']}) "
                            f"×{r.get('chronic_multiplier', 1.0):.2f}")
                    if risk_rows[0].get("driver_summary"):
                        parts.append(f"  Latest drivers: {risk_rows[0]['driver_summary']}")
            except Exception:
                pass

        # --- Medicine adherence ---
        if self.db:
            try:
                stats = self.db.get_todays_medicine_stats()
                total = stats.get("total", 0)
                if total > 0:
                    pct = round(stats["taken"] / total * 100)
                    parts.append(
                        f"\nMedicine Adherence Today: {pct}% "
                        f"(taken: {stats['taken']}, late: {stats['late']}, "
                        f"missed: {stats['missed']}, pending: {stats['pending']} "
                        f"of {total} doses)")
            except Exception:
                pass

        # --- Patient profile ---
        if self.db:
            try:
                profile = self.db.get_latest_patient_profile()
                if profile:
                    parts.append("\nPatient Profile:")
                    if profile.get("age"):
                        parts.append(f"  Age: {profile['age']}")
                    if profile.get("sex"):
                        parts.append(f"  Sex: {profile['sex']}")
                    if profile.get("bmi"):
                        parts.append(f"  BMI: {profile['bmi']:.1f} kg/m²")
                    if profile.get("smoking_status"):
                        parts.append(f"  Smoking: {profile['smoking_status']}")
                    if profile.get("alcohol_consumption"):
                        parts.append(f"  Alcohol: {profile['alcohol_consumption']}")
                    if profile.get("exercise_days_per_week") is not None:
                        parts.append(f"  Exercise: "
                                     f"{profile['exercise_days_per_week']} days/week")
                    if profile.get("medical_conditions"):
                        try:
                            conds = json.loads(profile["medical_conditions"])
                            if conds:
                                parts.append(f"  Conditions: {', '.join(conds)}")
                        except Exception:
                            pass
                    # Lab values if present
                    if profile.get("total_cholesterol"):
                        parts.append(f"  Total Cholesterol: "
                                     f"{profile['total_cholesterol']} mmol/L")
                    if profile.get("hdl_cholesterol"):
                        parts.append(f"  HDL: {profile['hdl_cholesterol']} mmol/L")
                    if profile.get("ldl_cholesterol"):
                        parts.append(f"  LDL: {profile['ldl_cholesterol']} mmol/L")
                    if profile.get("fasting_glucose"):
                        parts.append(f"  Fasting Glucose: "
                                     f"{profile['fasting_glucose']} mmol/L")
                    if profile.get("hba1c"):
                        parts.append(f"  HbA1c: {profile['hba1c']}%")
            except Exception:
                pass

        # --- Medicine log detail (today's individual doses) ---
        if self.db:
            try:
                today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
                med_rows = self.db.query_medicine_log(limit=100, since=today,
                                                       until=today)
                if med_rows:
                    parts.append(f"\nToday's Medicine Doses ({len(med_rows)} entries):")
                    for m in med_rows:
                        name = m.get("medicine_name", "?")
                        sched = m.get("scheduled_time", "?")
                        actual = m.get("actual_time") or "—"
                        status = m.get("status", "?")
                        status_label = {"taken": "[TAKEN]", "late": "[LATE]",
                                       "missed": "[MISSED]", "pending": "[PENDING]"}.get(status, "")
                        parts.append(f"  {status_label} {name}: scheduled {sched}, "
                                     f"taken {actual} ({status})")
            except Exception:
                pass

        # --- Food log (today's meals) ---
        if self.db:
            try:
                today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
                food_rows = self.db.query_food_log(limit=50, since=today,
                                                    until=today)
                if food_rows:
                    parts.append(f"\nToday's Food Log ({len(food_rows)} entries):")
                    for f in food_rows:
                        meal = f.get("meal_type", "?")
                        desc = f.get("food_description", "")[:60]
                        cal = f.get("calories")
                        cal_str = f" ({cal} kcal)" if cal else ""
                        actual = f.get("actual_time") or f.get("scheduled_time") or "?"
                        parts.append(f"  {meal} at {actual}: {desc}{cal_str}")
            except Exception:
                pass

        # --- ACVPU assessment history ---
        if self.db:
            try:
                assessments = self.db.query_assessments(limit=5)
                if assessments:
                    parts.append("\nACVPU Assessment History (last 5):")
                    for a in assessments:
                        ts = (a.get("timestamp") or "")[:16].replace("T", " ")
                        acvpu_code = a.get("acvpu", "?")
                        patient = a.get("patient", "?")
                        baseline = a.get("baseline_mental_state", "")
                        baseline_str = f" (baseline: {baseline})" if baseline else ""
                        parts.append(f"  {ts}: {acvpu_code} — "
                                     f"assessed by {a.get('assessor', '?')}"
                                     f" for {patient}{baseline_str}")
            except Exception:
                pass

        # --- Active schedules (meal & medicine times) ---
        meals = self._get_meal_schedule()
        meds = self._get_medicine_schedule()
        if meals or meds:
            parts.append("\nActive Schedules:")
            if meals:
                meal_parts = []
                if meals.get("breakfast"):
                    meal_parts.append(f"breakfast {meals['breakfast']}")
                if meals.get("lunch"):
                    meal_parts.append(f"lunch {meals['lunch']}")
                if meals.get("dinner"):
                    meal_parts.append(f"dinner {meals['dinner']}")
                for s in meals.get("snacks", []):
                    meal_parts.append(f"snack {s}")
                if meal_parts:
                    parts.append(f"  Meals: {', '.join(meal_parts)}")
            if meds:
                for m in meds:
                    name = m.get("name", "?")
                    dosage = m.get("dosage", "")
                    times = ", ".join(m.get("times", []))
                    parts.append(f"  {name} ({dosage}): {times}")

        return "\n".join(parts)

    @staticmethod
    def _append_stats_summary(parts, label, rows):
        """Append a min/max/mean summary of key vitals from *rows*.

        Called for 1h, 6h, and 24h windows to give the AI trend context.
        """
        def _stats(key):
            vals = [r.get(key) for r in rows if r.get(key) is not None]
            if len(vals) < 2:
                return None
            return (min(vals), max(vals), round(sum(vals) / len(vals), 1))

        parts.append(f"\n{label} Stats (min → max, mean) — {len(rows)} readings:")

        hr_stats = _stats("heart_rate")
        if hr_stats:
            parts.append(f"  HR: {hr_stats[0]} → {hr_stats[1]} BPM "
                         f"(mean {hr_stats[2]})")

        spo2_stats = _stats("spo2")
        if spo2_stats:
            parts.append(f"  SpO₂: {spo2_stats[0]} → {spo2_stats[1]}% "
                         f"(mean {spo2_stats[2]})")

        rr_stats = _stats("respiratory_rate")
        if rr_stats:
            parts.append(f"  RR: {rr_stats[0]} → {rr_stats[1]} bpm "
                         f"(mean {rr_stats[2]})")

        temp_stats = _stats("temperature_c")
        if temp_stats:
            parts.append(f"  Temp: {temp_stats[0]:.1f} → {temp_stats[1]:.1f}°C "
                         f"(mean {temp_stats[2]:.1f})")

        bp_stats = _stats("systolic_bp")
        if bp_stats:
            parts.append(f"  BP: {bp_stats[0]} → {bp_stats[1]} mmHg "
                         f"(mean {bp_stats[2]})")

        news2_stats = _stats("news2_total")
        if news2_stats:
            trend = "rising" if news2_stats[1] > news2_stats[0] else (
                "falling" if news2_stats[1] < news2_stats[0] else "stable")
            parts.append(f"  NEWS2: {news2_stats[0]} → {news2_stats[1]} "
                         f"(mean {news2_stats[2]}, trend: {trend})")

    async def _call_deepseek_async(self, api_key, messages):
        """Call the DeepSeek API asynchronously using httpx.

        python-telegram-bot already depends on httpx, so it's available
        without any additional installation.

        Returns the response content string, or None on failure.
        """
        import httpx

        payload = {
            "model": DEEPSEEK_MODEL,
            "messages": messages,
            "temperature": 0.3,
            "max_tokens": 800,
            "stream": False,
        }

        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        }

        timeout = httpx.Timeout(DEEPSEEK_TIMEOUT_S)
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(DEEPSEEK_API_URL, json=payload,
                                     headers=headers)
            if resp.status_code != 200:
                print(f"[telegram_bot] DeepSeek API error: "
                      f"{resp.status_code} {resp.text[:200]}")
                return None
            body = resp.json()
            return body["choices"][0]["message"]["content"]

    def _load_deepseek_key(self):
        """Load the DeepSeek API key from DB settings or environment."""
        # Try DB first (same source as Baymax and AI tab)
        if self.db:
            try:
                key = self.db.get_setting("deepseek_api_key")
                if key:
                    return key
            except Exception:
                pass
        # Fall back to settings.py / environment variable
        from app.config.settings import DEEPSEEK_API_KEY
        return DEEPSEEK_API_KEY

    # ==================================================================
    # Introspection (for UI status display)
    # ==================================================================

    def status(self):
        """Return a human-readable summary of the bot's current state."""
        return {
            "enabled": self.enabled,
            "running": self._app is not None,
            "registered_chats": len(self._registered_chats),
            "reminders_sent_today": len(self._reminded_today),
            "pending_confirmations": len(self._pending_confirm),
        }
