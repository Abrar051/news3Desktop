# Agent System Overview

news3 has **four agents** that operate autonomously in background threads. Each
agent has a specific role: synthesising missing data, monitoring for deterioration,
interacting with users via chat, and providing remote access through Telegram.

---

## Agent Architecture

```
┌──────────────────────────────────────────────────────────────────┐
│                        Agent Layer                                │
│                                                                   │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────┐  ┌──────────┐ │
│  │  PPGAgent    │  │ TelegramBot  │  │ AI Auto-  │  │ Baymax   │ │
│  │              │  │              │  │ Logger    │  │ Chat     │ │
│  │ Daemon thread│  │ Daemon thread│  │ Inline in │  │ Tkinter  │ │
│  │ 16 Hz loop   │  │ asyncio loop │  │ risk tab  │  │ floating │ │
│  └──────┬───────┘  └──────┬───────┘  └─────┬─────┘  └────┬─────┘ │
│         │                 │                │             │       │
│         ▼                 ▼                ▼             ▼       │
│  ┌──────────────────────────────────────────────────────────┐    │
│  │              Shared Resources                             │    │
│  │  SensorRegistry  ·  SQLite Database  ·  DeepSeek API     │    │
│  └──────────────────────────────────────────────────────────┘    │
└──────────────────────────────────────────────────────────────────┘
```

All agents share the same lifecycle pattern:
1. Start in a background thread (daemon)
2. Read from `SensorRegistry` and `Database`
3. Operate on a loop or event-driven model
4. Check `shutdown_event` to exit cleanly

---

## Agent 1: PPGAgent — Synthetic PPG Reconstruction

**File:** `app/agents/ppg_agent.py`
**Thread:** Daemon, ~16 Hz loop
**Purpose:** Reverse-engineers PPG-derived cardiovascular metrics when raw PPG
waveform is unavailable.

### Why It Exists

The DFRobot Gravity MAX30102 module at I²C 0x57 has an onboard MCU. It only
outputs pre-computed HR and SpO₂ values — you **cannot** get raw photoplethysmogram
(PPG) waveform from it. The PPGAgent fills this gap by synthesising a physiologically
plausible waveform from available data.

### How It Works

```
Every ~63 ms (16 Hz):
  │
  ├── Check: Is real I²C MAX30102 hardware active?
  │   Yes → yield (source="live", real data wins)
  │   No  → continue to synthesis
  │
  ├── Collect inputs:
  │   ├── Heart Rate, SpO₂  ← SensorRegistry (Modbus MAX30102)
  │   ├── Systolic BP       ← SensorRegistry (manual input)
  │   └── Patient Profile   ← Database (age, sex, BMI, smoking, conditions)
  │
  ├── Parameterize waveform:
  │   ├── Higher BP   → taller, sharper systolic peak
  │   ├── Older age   → increased arterial stiffness (wider pulse)
  │   ├── Smoking     → reduced perfusion amplitude
  │   ├── Diabetes    → lower HRV
  │   └── BMI > 30    → altered vascular tone
  │
  ├── Generate synthetic PPG:
  │   PPGReconstructor.pulse_parameterized()
  │   → 4-Gaussian model with physiological shaping
  │   → 18-bit ADC values (matching real MAX30102 range)
  │   → AR(1) heart rate variability
  │   → Respiratory wander
  │   → Gaussian noise
  │
  ├── Analyse the synthetic waveform:
  │   PPGProcessor.feed(ir_samples, timestamps)
  │   → HR, HRV (SDNN/RMSSD/pNN50)
  │   → Perfusion Index (AC/DC ratio + trend)
  │   → Waveform morphology (upstroke, dicrotic notch)
  │   → Signal quality (0–100)
  │   → PPG-derived respiration rate
  │
  └── Publish to registry:
      registry.update("max30102_raw", {
          source: "agent",
          source_detail: ["hr:modbus", "spo2:modbus", "bp:manual", "profile:db"],
          ... all PPG metrics ...
      })
```

### User-Facing Output

The agent's output appears in:
- **Cardiovascular Tab** — HRV, PI, morphology, quality metrics
- **Trends Tab** — PPG waveform display (purple **AGENT** badge)
- **Graphs Tab** — Raw PPG signal (purple **AGENT** badge)

### Status Reporting

`PPGAgent.status()` returns a human-readable summary:
```
"PPGAgent: using hr, spo2, bp, age=65, smoking, diabetes → 4-param waveform"
```
or
```
"PPGAgent: real hardware active — yielding"
```

---

## Agent 2: TelegramBot — Remote Monitoring & Interaction

**File:** `app/agents/telegram_bot.py` (~1,986 lines)
**Thread:** Daemon with dedicated `asyncio` event loop
**Purpose:** Provides remote patient monitoring, medication reminders, vital sign
alerts, and AI-powered clinical queries through Telegram.

### Architecture

```
┌────────────────────────────────────────────────────────────┐
│              Telegram Bot (asyncio event loop)              │
│                                                            │
│  Application (python-telegram-bot v21+)                    │
│  ├── CommandHandler ─── /start, /help, /status, /news2,    │
│  │                      /risk, /vitals, /schedule,         │
│  │                      /adherence                         │
│  ├── CallbackQueryHandler ── inline button responses       │
│  └── MessageHandler ── free-text → AI chat                 │
│                                                            │
│  JobQueue (scheduled tasks)                                │
│  ├── Every 30s   ── CheckReminders                         │
│  ├── Every 60s   ── CheckVitalThresholds                   │
│  ├── Every 60s   ── CheckDeteriorationAlerts               │
│  ├── Configurable ── PeriodicStatusReport                  │
│  └── Midnight     ── DailyReset                             │
└────────────────────────────────────────────────────────────┘
```

### User Interactions

#### Slash Commands

| Command | What It Does |
|---------|-------------|
| `/start` | Registers chat ID, sends welcome message with available commands |
| `/status` | Sends full patient snapshot: vitals, NEWS2, risk, PPG summary |
| `/news2` | NEWS2 total with per-parameter sub-score breakdown |
| `/risk` | Deterioration risk score, band, drivers, component breakdown |
| `/vitals` | All 7 vital signs with current values and NEWS2 sub-scores |
| `/schedule` | Today's medicine schedule and meal times |
| `/adherence` | Today's medicine adherence: taken/late/missed percentages |
| `/help` | Lists all available commands with descriptions |

#### Medicine Reminders

The flow when a reminder fires:

```
Scheduled time approaches (N minutes before, configurable)
  │
  ▼
Bot sends message with inline keyboard:
  ┌──────────────────────────────────────┐
  │  💊 Reminder: Metformin 500mg        │
  │  Scheduled: 08:00                    │
  │                                      │
  │  [✅ Taken]  [⏰ Snooze]  [❌ Missed] │
  └──────────────────────────────────────┘
  │
  ├── User taps "✅ Taken"
  │   → Logs dose with actual_time = now, status = "taken"
  │   → Bot: "Logged: Metformin taken at 08:02"
  │
  ├── User taps "⏰ Snooze"
  │   → Reminder re-fires after 10 minutes
  │   → Bot: "Snoozed. I'll remind you again in 10 minutes."
  │
  └── User taps "❌ Missed"
      → Logs dose with status = "missed"
      → Bot: "Logged as missed. Please take it as soon as possible."
```

Key behaviours:
- **Duplicate suppression**: Won't remind again if already marked taken
- **Snooze tracking**: Per-medicine snooze state, reset at midnight
- **Meal reminders**: Similar flow for breakfast/lunch/dinner/snacks
- **Advance window**: Configurable (default 5 min before scheduled time)

#### Vital Sign Threshold Alerts (Every 60s)

The bot monitors all 7 vital signs against NEWS2 score-0 ranges (the "normal" band):

```
For each vital sign:
  │
  ├── Within normal range?
  │   Yes → Skip (no alert needed)
  │
  └── Outside normal range?
      │
      ├── First time? → Alert immediately
      ├── Previously alerted?
      │   ├── Same severity → Cooldown check
      │   │   ├── Cooldown passed → Re-alert
      │   │   └── Within cooldown → Skip
      │   └── Severity changed → Alert with trend arrow
      │
      └── Alert format:
          "⚠️ SpO₂: 92% (Low) ↓ trending down
           Normal range: ≥96% on air
           Severity: Moderate (2 bands out)"
```

Severity tiers:
- **Mild**: 1 NEWS2 band outside normal
- **Moderate**: 2 bands outside normal
- **Severe**: 3 bands outside normal

#### Deterioration Alerts (Every 60s)

Same 4 rules as the Early Warning tab:

| Rule | Trigger | Cooldown |
|------|---------|----------|
| High Risk | Risk score ≥ 75 | 300 s per trigger |
| Sustained Elevated | Score ≥ 50 for 3 consecutive readings | 300 s |
| Autonomic + Respiratory | RMSSD deviation ≥ 70 AND SpO₂ trend ≥ 50 | 300 s |
| NEWS2 Escalation | NEWS2 ≥ 7 and increased from previous | 300 s |

Alert format:
```
🚨 Deterioration Alert
Risk Score: 82/100 (HIGH)
Drivers: RMSSD dropped 45%, SpO₂ falling 2%/min
Trigger: High Risk (≥75)
Time: 2026-08-02 14:32:00
```

#### AI Chat (DeepSeek)

When a user sends a free-text message (not a medicine confirmation):

```
User message: "Is the patient's heart rate concerning?"
  │
  ▼
Bot builds context snapshot:
  ├── Live vitals + NEWS2 breakdown
  ├── PPG metrics (HRV, PI, quality)
  ├── Last 30 readings from DB
  ├── Hourly stats: 1h, 6h, 24h trends
  ├── PPG features history
  ├── Clinical events + risk scores
  ├── Today's adherence + food log
  ├── ACVPU history + schedules
  └── Patient profile (age, conditions, etc.)
  │
  ▼
Sends to DeepSeek API:
  System: "You are a clinical monitoring assistant. Provide factual,
           evidence-based responses. Never diagnose — always recommend
           consulting a healthcare professional."
  User:   [Full context snapshot]
           "Is the patient's heart rate concerning?"
  │
  ▼
Response (temperature 0.3, max 800 tokens):
  "The patient's heart rate is currently 102 BPM, which falls in NEWS2
   score 2 range (91–110 BPM). This is moderately elevated from the
   baseline of 78 BPM seen over the last 24 hours. Combined with the
   rising respiratory rate (22 bpm, up from 16 bpm), this warrants
   clinical attention. I cannot diagnose, but recommend:
   1. Re-check blood pressure
   2. Assess for signs of infection/SIRS
   3. Consult the attending clinician
   Would you like me to explain the NEWS2 scoring for heart rate?"
```

### Web Dashboard & Telegram Mini App

The TelegramBot also manages the **web dashboard URL**. On startup, the bot:

1. Starts a **Cloudflare Tunnel** to expose the Flask web dashboard publicly
2. Sends the `*.trycloudflare.com` URL to all registered Telegram chats
3. The URL includes an **inline button** that opens the dashboard directly inside
   Telegram as a **Mini App**

```
Startup flow:
  Flask server (port 5000)
      │
      ▼
  Cloudflare Tunnel started
      │
      ▼
  Public URL obtained (e.g., https://example.trycloudflare.com)
      │
      ▼
  Telegram message sent to all registered chats:
  ┌──────────────────────────────────────────┐
  │  🟢 news3 Dashboard is Live             │
  │  🌐 https://example.trycloudflare.com    │
  │  🕐 2026-08-02 14:32:00                  │
  │                                          │
  │  [📊 Open Dashboard]  [🔄 Refresh]       │
  └──────────────────────────────────────────┘
      │
      ▼
  User taps "Open Dashboard"
      │
      ▼
  Dashboard opens inside Telegram as Mini App
  (telegram-web-app.js SDK, theme matching,
   haptic feedback, native back button)
```

The Mini App provides the full 13-page mobile dashboard with real-time Socket.IO
updates, giving family members and caregivers remote access to the patient's vitals,
NEWS2 scores, deterioration risk, and adherence data — all without leaving Telegram.

---

## Agent 3: AI Auto-Logger — Clinical Event Detection

**Location:** `app/ui/early_warning_tab.py` (embedded in Tab 13)
**Trigger:** Every ~7 seconds (with the risk score refresh)
**Purpose:** Autonomously detects concerning patterns and logs clinical events
without clinician intervention.

### Decision Rules

```
Every risk score refresh:
  │
  ├── Rule 1: HIGH RISK
  │   IF risk_score ≥ 75
  │   THEN → log auto_flag event (type: "high_risk")
  │
  ├── Rule 2: SUSTAINED ELEVATED
  │   IF risk_score ≥ 50 for 3+ consecutive readings
  │   THEN → log auto_flag event (type: "sustained_elevated")
  │
  ├── Rule 3: AUTONOMIC + RESPIRATORY
  │   IF RMSSD deviation ≥ 70 AND SpO₂ trend ≥ 50
  │   THEN → log auto_flag event (type: "autonomic_respiratory")
  │   (Suggests autonomic stress + respiratory compromise)
  │
  └── Rule 4: NEWS2 ESCALATION
      IF NEWS2 ≥ 7 AND previous NEWS2 < 7
      THEN → log auto_flag event (type: "news2_escalation")
      (Patient crossed from Medium to High clinical risk)
```

### Anti-Spam Logic

Each rule has:
- **3-minute cooldown**: Won't fire the same trigger again within 180 seconds
- **Transition tracking**: Detects state changes (e.g., crossing threshold for the first time)
- **Deduplication**: If the same event type is already logged within the cooldown window, skip

### Event Record

Each auto-logged event carries a full risk snapshot:
```json
{
  "event_type": "auto_flag",
  "sub_type": "high_risk",
  "confidence": 0.85,
  "recorded_by": "ai_agent",
  "notes": "Auto-flagged: Risk score 82/100 (HIGH band). Drivers: RMSSD dropped 45%, SpO₂ falling 1.8%/min.",
  "risk_snapshot": {
    "score": 82,
    "band": "high",
    "drivers": "RMSSD dropped 45%, SpO₂ falling 1.8%/min",
    "components": { ... }
  }
}
```

This makes every event **self-contained** for later retrospective correlation —
you can validate whether the risk score correctly predicted the logged event.

---

## Agent 4: Baymax Chat — Bedside AI Companion

**File:** `app/ui/baymax_agent.py`
**Location:** Floating avatar (bottom-right corner of desktop app)
**Purpose:** Warm, reassuring AI companion for bedside interaction using DeepSeek.

### How It Appears

```
┌────────────────────────────────────┐
│                            ┌──────┐│
│                            │ ○  ○ ││  ← Baymax avatar
│                            │  ╭──╮││    (white inflatable body,
│                            └──────┘│     red heart, breathing pulse)
│                          Click me! │
└────────────────────────────────────┘
```

### How It Works

```
User clicks Baymax avatar
  │
  ▼
Chat panel expands (390×500 px)
  │
  ├── Shows greeting: "Hello. I am Baymax, your personal healthcare companion."
  │
  ├── User types a question
  │     "How am I doing today?"
  │
  ├── Baymax builds context:
  │     ├── Live vitals from registry
  │     ├── Last 5 readings from DB
  │     ├── PPG metrics from registry
  │     └── Latest patient profile from DB
  │
  ├── Sends to DeepSeek with Baymax persona:
  │     System: "You are Baymax, a caring healthcare companion. Speak warmly,
  │              use simple language, be reassuring. Never diagnose — always
  │              suggest consulting a doctor. Keep responses brief (2-3 sentences
  │              max). Use a gentle, caring tone."
  │
  └── Displays response in chat panel
       "Your vital signs are stable. Your heart rate is 72, oxygen is 98%,
        and temperature is normal at 36.6°C. You're doing well! Is there
        anything specific you'd like to know?"
```

### Key Design Choices

- **Non-diagnostic**: System prompt enforces "never diagnose"
- **Warm persona**: "On a scale of 1 to 10, how would you rate your pain?"
- **Short responses**: 2–3 sentences max, avoiding information overload
- **Conversation memory**: Last 8 messages (4 exchanges) for context
- **Shared API key**: Uses same DeepSeek key as the AI Analysis tab (from DB settings)
- **Breathing animation**: Subtle pulse on the avatar heart

---

## Agent Interaction Summary

```
                    PPGAgent         TelegramBot       AI Auto-Logger    Baymax
                    ────────         ───────────       ──────────────    ──────
Runs when           Always           Always            Always            On click
Loop rate           16 Hz            Event-driven      7 s               Event-driven
Reads from          Registry, DB     Registry, DB       DB, Registry     Registry, DB
Writes to           Registry         DB, Telegram API   DB               DeepSeek API
User-facing         CV Tab, Graphs   Telegram chat      Early Warning     Chat panel
                                          │                Tab                │
                                          │                                   │
                                          └─────── All use DeepSeek ──────────┘
```

| Agent | Thread | Lifecycle | Shutdown Signal |
|-------|--------|-----------|----------------|
| PPGAgent | `ppg_agent` daemon | while not shutdown_event | `shutdown_event.set()` |
| TelegramBot | `telegram_bot` daemon | asyncio.run_until_complete | `shutdown_event` + app.stop() |
| AI Auto-Logger | Main thread (inline) | `after()` callback loop | Tab hidden / app close |
| Baymax | Main thread (inline) | Event-driven (button click) | App close |
