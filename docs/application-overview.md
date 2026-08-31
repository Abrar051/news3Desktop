# news3 Application Overview

## What is news3?

news3 is a **real-time patient monitoring dashboard** that computes the NHS
**National Early Warning Score (NEWS2)** from live physiological sensors. It runs
on a Raspberry Pi 5 with a Tkinter desktop UI, a companion web dashboard, and a
Telegram bot for remote monitoring.

> ⚠️ **Disclaimer:** This is a decision-support tool for educational and research
> purposes only. It is NOT a clinical diagnostic device. Always follow local NEWS2
> policy and clinical judgement.

---

## Architecture at a Glance

```
┌──────────────────────────────────────────────────────────────────┐
│                        news3 System                              │
│                                                                   │
│  ┌─────────────┐   ┌──────────┐   ┌─────────────┐               │
│  │ 4 Sensors    │──▶│ Sensor   │──▶│ 13-tab      │               │
│  │ (I²C/UART)  │   │ Registry │   │ Dashboard   │               │
│  └─────────────┘   └──────────┘   └──────┬──────┘               │
│                                          │                       │
│                    ┌─────────────────────┼──────────────┐        │
│                    │                     │              │        │
│                    ▼                     ▼              ▼        │
│            ┌────────────┐   ┌──────────────┐   ┌────────────┐   │
│            │  SQLite DB │   │  Flask API   │   │  Telegram  │   │
│            │  10 tables │   │  + React SPA │   │  Bot Agent │   │
│            └────────────┘   └──────────────┘   └────────────┘   │
│                                                                   │
│  ┌────────────────────────────────────────────────────────────┐  │
│  │  Agents: PPG Agent · AI Auto-Logger · Baymax Chat (DeepSeek)│  │
│  └────────────────────────────────────────────────────────────┘  │
└──────────────────────────────────────────────────────────────────┘
```

---

## How Readings Are Collected

### Sensor Layer

Four sensors run as **independent daemon threads**, each polling at its own rate:

| Sensor | What It Measures | Interface | Poll Rate | Thread |
|--------|-----------------|-----------|-----------|--------|
| BME280 | Temperature, Humidity, Pressure | I²C (0x76) | 50 ms | `bme280` |
| MLX90614 | Body Temperature, Ambient Temp | I²C (0x5A) | 1 s | `mlx90614` |
| MAX30102 Modbus | Heart Rate, SpO₂ | UART (9600 baud) | 4 s | `max30102` |
| MAX30102 I²C | HR, SpO₂ (secondary) | I²C (0x57) | 60 ms | `max30102_raw` |

Each sensor extends `SensorBase`:
```python
class SensorBase:
    def poll(self):     # override — reads hardware, returns dict
    def run(self):      # loop: poll() → stamp timestamp → registry.update()
```

### Sensor Registry

The `SensorRegistry` is a **thread-safe dictionary** protected by a `threading.Lock`.
Sensor threads write to it; the UI thread reads from it.

```
Sensor Thread                     UI Thread
    │                                 │
    │ registry.update("bme280", {     │
    │   temperature_c: 36.6,          │
    │   humidity_rh: 54.2,            │
    │   respiratory_rate: 14          │
    │ })                              │
    │                                 │
    │ ──→ root.after(250ms) ──→      │ registry.read_all()
    │     (rate-limited callbacks)    │ → update Dashboard cards
    │                                 │ → update Graphs
    │                                 │ → compute NEWS2
```

Key design: sensor threads NEVER touch Tkinter widgets directly. All UI updates
happen on the main thread via `root.after()` callbacks.

### The 7 NEWS2 Parameters

```
Parameter          Source                    How
─────────────────  ────────────────────────  ──────────────────────
1. Respiratory Rate BME280 humidity          Dual-EMA breath detection
2. SpO₂              MAX30102 Modbus/UART     Finger pulse oximeter
3. Temperature       MLX90614 (body temp)     IR thermometer
                     BME280 (fallback)        Environmental sensor
4. Heart Rate        MAX30102 Modbus/UART     Finger pulse oximeter
5. Systolic BP       Manual input             Clinician enters value
6. ACVPU             Manual assessment        Guided wizard (Tab 2)
7. Air / Oxygen      Manual toggle            Selects SpO₂ scale
```

All 7 parameters must be present for NEWS2 scoring. Missing parameters show
"Waiting for: BP, ACVPU" in the status bar until provided.

---

## How Readings Are Displayed

### Desktop App (Tkinter) — 13 Tabs

| Tab | What You See |
|-----|-------------|
| **Dashboard** | 7 vital sign cards with live values + NEWS2 total badge (0–15). Colour-coded by severity (green/amber/red). Manual BP and Air/O₂ input dialogs. |
| **ACVPU** | Step-by-step consciousness assessment wizard. Alert → Confusion → Voice → Pain → Unresponsive. Generates timestamped JSON record. |
| **Trends** | 6 real-time Matplotlib charts: Vitals overlay, Humidity/Pressure, Breath Detail, HR/SpO₂, PPG Waveform, Raw PPG Signal. Data source badges: LIVE/AGENT/DERIVED. |
| **History** | Paginated SQLite table viewer. Filter by date range. Export to JSON/CSV. Delete rows. |
| **AI** | DeepSeek LLM clinical analysis. Sends statistical summary of patient data → receives structured Clinical Summary, Key Findings, Risk Assessment, Recommendations. |
| **Trend Analysis** | Historical charts with linear regression trend lines, R² values, and forecast projections (15 min–2 h). |
| **Cardiovascular** | PPG-derived metrics: HRV (SDNN/RMSSD/pNN50), Perfusion Index, waveform morphology, signal quality, tachogram, PPG-RR cross-check. |
| **Risk Profile** | Patient demographics form: age, sex, height/weight (auto-BMI), lipid panel, glucose, lifestyle, medical history checkboxes. Each save = new audit trail row. |
| **Profile History** | Table of all saved profiles with Edit → Risk Profile tab switching. |
| **Food Tracking** | Meal logging: type, time, calories, description. History table with edit/delete. |
| **Medicine Tracking** | Dose logging with auto-computed adherence status (taken/late/missed/pending). Today's adherence bar with percentage. |
| **Schedule Setup** | Configure default meal times + recurring medicine schedule. Persisted as JSON in DB settings. Cloudflare Tunnel management panel. |
| **Early Warning** | Deterioration Risk Score (0–100) with component breakdown. Rule-based AI auto-logger for clinical events. Manual event logging form with risk snapshot. |

### Web Dashboard — 13 Pages (React SPA + Telegram Mini App)

The web dashboard mirrors the desktop app as a mobile-friendly Single Page Application
served by Flask + Socket.IO on port 5000. It reads from the same SQLite database
and polls the desktop app's live sensor registry at `127.0.0.1:5001`.

**Real-time updates** via Socket.IO: every 5 seconds, the server pushes a consolidated
snapshot (vitals, NEWS2, risk, PPG, adherence) to all connected browsers — only when
the data has changed.

**Data precedence**: Live registry wins. DB is used only when the registry is
completely unreachable — values are never mixed.

Pages: Dashboard, Graphs, Early Warning, History, AI (DeepSeek chat), Cardiovascular,
Risk Profile, Profile History, Food Tracking, Medicine Tracking, Schedule, ACVPU,
Trend Analysis.

#### Telegram Mini App

The web dashboard is designed to run as a **Telegram Mini App** — it opens directly
inside the Telegram client when users tap the "Open Dashboard" button sent by the bot.
Integration includes:

- **`telegram-web-app.js` SDK** loaded in `index.html` for native Telegram API access
- **Theme adaptation**: Automatically switches between light and dark mode based on
  the user's Telegram theme settings (`tg.themeParams`, `tg.colorScheme`)
- **Full-height expansion**: `tg.expand()` makes the dashboard fill the entire
  Telegram screen (no bottom sheet)
- **Haptic feedback**: `tg.HapticFeedback.impactOccurred()` on tab switches for
  tactile confirmation
- **Native Back Button**: Telegram's back button appears when viewing non-dashboard
  tabs, returns to Dashboard on press
- **Header color**: Matches the Telegram theme for a seamless, native-feeling UI
- **Safe area insets**: CSS `env(safe-area-inset-bottom)` respects device notches
  and home indicators

When opened outside Telegram, the dashboard functions as a regular progressive web
app with the same features — the Mini App integration is additive, not required.

### Status Badges (Desktop PPG displays)

| Badge | Colour | Meaning |
|-------|--------|---------|
| **LIVE** | Green | Real bare MAX30102 I²C providing raw FIFO data |
| **AGENT** | Purple | PPGAgent reverse-engineering from HR + patient profile |
| **DERIVED** | Orange | Legacy mock — simpler model |
| **SIMULATED** | Orange | Fully synthetic — no sensor input |

---

## Data Storage

All data is stored in a **single SQLite database** (`app/data/news2.db`) in WAL
(Write-Ahead Logging) mode for concurrent read/write access.

### 10 Tables

| Table | Contents | Row Frequency |
|-------|----------|---------------|
| `readings` | 7 vitals + 7 NEWS2 sub-scores + total + clinical risk | Every 1–5 s |
| `assessments` | ACVPU records (patient, assessor, baseline, result) | On demand |
| `sensor_events` | Sensor connect/disconnect/error log | On event |
| `settings` | Key-value store (API keys, schedules, chat IDs) | On config change |
| `patient_profile` | Demographics, vitals, labs, lifestyle (audit trail) | On save |
| `food_log` | Meal entries (type, time, calories, description) | On log |
| `medicine_log` | Dose records (name, dosage, scheduled/actual time, status) | On log |
| `ppg_features` | Aggregated PPG metrics in 20 s windows (mean/min/max) | Every ~20 s |
| `clinical_events` | Manual + auto-flagged events with risk snapshot | On event |
| `risk_scores` | Deterioration risk score + component breakdown + drivers | Every ~7 s |

Retention: 7 days by default (auto-pruned).

---

## PPG System

### The Problem

The DFRobot Gravity MAX30102 module at I²C address 0x57 has an **onboard MCU** that
abstracts the MAX30102 chip. You CANNOT read raw photoplethysmogram (PPG) waveform
data from it — only pre-computed HR and SpO₂ values.

### The Solution: PPGAgent

The **PPGAgent** reverse-engineers PPG-derived cardiovascular metrics from available
data (HR, SpO₂, BP from registry + age, smoking, conditions from patient profile):

```
HR, SpO₂, BP, Age, Smoking, Conditions
              │
              ▼
    PPGReconstructor (4-Gaussian pulse model)
    Parameterized by: BP → peak sharpness
                      Age → arterial stiffness
                      Smoking → reduced perfusion
                      Diabetes → lower HRV
              │
              ▼
    PPGProcessor (real-time analysis)
    → HR, HRV (SDNN/RMSSD/pNN50)
    → Perfusion Index (AC/DC ratio)
    → Waveform morphology (upstroke, notch)
    → Signal quality (0–100)
    → PPG-derived respiration rate
              │
              ▼
    Cardiovascular Tab display
```

The agent **yields** to real I²C hardware when present (`source="live"`), so it is
safe to always run alongside real sensors.

---

## Deterioration Risk Score (Exploratory)

A **0–100 composite score** computed every ~7 seconds that estimates the likelihood
of patient deterioration. Explicitly marked **EXPLORATORY — NOT VALIDATED**.

### 6 Weighted Components

| Component | Weight | What It Measures |
|-----------|--------|-----------------|
| NEWS2 Trend | 25% | Rate of NEWS2 total increase over time |
| RMSSD Deviation | 25% | Heart rate variability drop (autonomic stress) |
| PI Trend | 20% | Perfusion Index decline (vasoconstriction) |
| SpO₂ Trend | 15% | Oxygen saturation trajectory |
| RR Disagreement | 10% | Mismatch between PPG-derived and BME280 respiratory rate |
| Quality Drop | 5% | Signal quality degradation |

Each component scored 0–100, then multiplied by a **chronic risk multiplier** (1.0–1.5×)
based on BMI, cholesterol, and 24 h medicine adherence.

### AI Auto-Logger

4 decision rules autonomously write `auto_flag` events to `clinical_events`:

1. **High Risk**: score ≥ 75 → log immediately
2. **Sustained Elevated**: score ≥ 50 for 3 consecutive readings → log
3. **Autonomic + Respiratory Combo**: RMSSD deviation ≥ 70 AND SpO₂ trend ≥ 50 → log
4. **NEWS2 Escalation**: NEWS2 total ≥ 7 and increased from previous → log

Each trigger has a **3-minute cooldown** and transition tracking to prevent spam.
Events carry a risk score snapshot (score, band, drivers, component breakdown).

---

## Telegram Bot Integration

The Telegram bot (`app/agents/telegram_bot.py`) runs as a **daemon thread** with its
own asyncio event loop, using the `python-telegram-bot` v21+ library.

### Architecture

```
┌──────────────────────────────────────────────────────────────┐
│                     Telegram Bot Thread                       │
│                                                              │
│  asyncio Event Loop                                          │
│  ├── Application (python-telegram-bot)                       │
│  │   ├── CommandHandler: /start, /help, /status, /news2,     │
│  │   │                  /risk, /vitals, /schedule, /adherence│
│  │   ├── CallbackQueryHandler: medicine confirm/snooze/miss  │
│  │   └── MessageHandler: free-text → AI chat                 │
│  │                                                           │
│  └── JobQueue (APScheduler)                                  │
│      ├── Every 30s:  Check medicine/meal reminders           │
│      ├── Every 60s:  Check vital sign thresholds             │
│      ├── Every 60s:  Check deterioration alerts              │
│      ├── Configurable: Periodic status report                │
│      └── Midnight:    Daily reset (reminders/snooze/pending) │
└──────────────────────────────────────────────────────────────┘
```

### Features

#### Medicine & Meal Reminders
- Reads schedule from DB `settings` table (configured via Schedule Setup tab)
- Sends reminder N minutes before scheduled time (configurable, default 5 min)
- **Inline buttons**: [Taken] [Snooze] [Missed] — no typing needed
- Snooze: re-sends reminder after 10 minutes
- Missed: logs as missed in `medicine_log`
- Duplicate suppression: won't remind again if already taken

#### Vital Sign Threshold Monitoring (Every 60s)
- Checks each vital against NEWS2 score-0 ranges (the "normal" band)
- Severity tiers: mild (1 band out), moderate (2 bands), severe (3 bands)
- Trend arrows: ↑ rising, ↓ falling, → stable
- First abnormal reading → alert; re-alerts every 60s while abnormal
- Cooldown per vital sign to prevent alert fatigue

#### Deterioration Alerts (Every 60s)
Same 4 rules as the Early Warning tab's AI auto-logger:
- Risk score ≥ 75 → immediate alert
- Sustained risk ≥ 50 for 3 readings → alert
- RMSSD + SpO₂ combo → alert
- NEWS2 ≥ 7 escalation → alert

Cooldown: 300 s (5 min) between alerts for the same trigger.

#### AI Chat (DeepSeek)
Free-text messages (not matching a pending medicine confirmation) are routed to
DeepSeek AI. The bot builds a comprehensive context snapshot:
- Live vitals + NEWS2 breakdown
- PPG metrics (HRV, PI, morphology, quality)
- Last 30 readings + hourly stats for 1 h / 6 h / 24 h
- PPG features history
- Clinical events + risk history
- Adherence stats + food log
- ACVPU history + schedules + patient profile

System prompt: "You are a clinical monitoring assistant. Provide factual,
evidence-based responses. Never diagnose — always recommend consulting a
healthcare professional."

Max response: 800 tokens, temperature 0.3. Replies truncated to Telegram's
4000-character limit.

#### Periodic Status Report
Configurable interval (default 60 min). Sends a summary of:
- Current vitals + NEWS2 total + risk band
- Deterioration risk score + band
- Today's medicine adherence percentage
- Any active alerts

### Chat Registration
- `/start` auto-registers the user's chat ID
- Chat IDs persisted as JSON in DB `settings` table (`telegram_registered_chats`)
- Every interaction (commands, text, voice, inline buttons) also records per-chat
  metadata to the `telegram_connected_devices` settings key — a JSON dict keyed by
  string chat ID with `first_name`, `username`, `registered_at`, `last_seen_at`
- Multiple chat IDs supported (family/caregivers)
- Web dashboard URL notification sent to all registered chats on startup

---

## Web Dashboard + Cloudflare Tunnel

The **Flask web server** (`news2plus-web/server.py`) runs alongside the desktop app
on port 5000. It serves:

- **React SPA** (from `frontend/dist/`) — 13 mobile-friendly pages with Socket.IO
  real-time updates
- **REST API** (`/api/v1/*`) — JSON endpoints for all data tables
- **Fallback HTML** — a self-contained vanilla-JS dashboard served when the React
  build is not available

Both frontends include a **Devices tab** listing the mobiles connected to the
Telegram bot (name, chat ID, registered/last-seen times, "This device" badge via
the Telegram WebApp SDK). It reads `GET /api/v1/telegram/devices`, which merges
`telegram_registered_chats` (chat IDs) with `telegram_connected_devices`
(per-chat metadata). Each device has a **Broadcast** button that opens a message
composer; `POST /api/v1/telegram/devices/<chat_id>/send` delivers the text to
that chat directly via the Telegram Bot API (works even when the desktop app is
not running).

A **Cloudflare Tunnel** (`cloudflared`) is started automatically to expose the web
dashboard publicly at a `*.trycloudflare.com` URL. The tunnel URL is sent to all
registered Telegram chats with an inline "Open Dashboard" button.

The tunnel binary is auto-downloaded on first launch and persisted to
`~/.local/bin/cloudflared`. A management panel in the Schedule Setup tab provides
manual control (download, start, broadcast URL).

---

## Simulation Mode

Run without hardware: `./run.sh --simulate`

### 7 Patient Scenarios

| Scenario | Characteristics | Typical NEWS2 |
|----------|----------------|---------------|
| Stable | Normal vitals, minimal variation | 0–2 |
| Tachycardic | HR 100–120 BPM | 2–4 |
| Hypoxic | SpO₂ 88–94%, RR rising | 3–5 |
| Septic/SIRS | HR↑, RR↑, Temp↑, BP↓ | 6–12 |
| Hypertensive | BP 170–200 mmHg | 2–4 |
| Diabetic Elderly | Multi-morbidity, chronic risk 1.5× | 3–6 |
| Post-Op Recovery | Gradually normalizing vitals | 1–3 |

Mock sensors use sine waves with configurable baselines, amplitudes, and periods.
Some scenarios inject patient profile data into the DB on selection.

---

## Launch Commands

```bash
# Desktop app
./run.sh                  # Real sensors
./run.sh --simulate       # Mock data
./run.sh --kiosk          # Fullscreen kiosk mode

# Web dashboard (separate terminal)
cd news2plus-web
./startup.sh              # Flask + Cloudflare Tunnel + Telegram notify
./startup.sh --no-tunnel  # Flask only (local network)
```

Desktop launchers available on Raspberry Pi desktop:
- `news2-real.desktop` — Live sensors
- `news2-simulate.desktop` — Simulation mode

---

## Key Dependencies

| Component | Technology |
|-----------|-----------|
| Desktop UI | Python 3.13 + Tkinter + Matplotlib |
| Database | SQLite (WAL mode), 10 tables |
| AI/Chat | DeepSeek API (`deepseek-chat`) |
| Telegram | `python-telegram-bot[job-queue]` v21+ |
| Web Backend | Flask + Flask-SocketIO + Flask-CORS |
| Web Frontend | React 19 + TypeScript + Vite + Recharts |
| Tunnel | Cloudflare Tunnel (`cloudflared`) |
| Sensor Libs | `adafruit-circuitpython-bme280`, `adafruit-circuitpython-mlx90614`, `smbus2`, `pyserial` |
| Data | `pandas`, `numpy` |
