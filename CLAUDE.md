# NEWS2+ — Project Context

## Overview

Real-time patient monitoring dashboard for Raspberry Pi 5 that computes the NHS
National Early Warning Score (NEWS2) from live physiological sensors. Built with
Python 3.13 + Tkinter + Matplotlib + SQLite + pandas.

Includes an **exploratory deterioration risk score** (0–100) combining NEWS2
trends, PPG-derived metrics (HRV, perfusion, morphology), and chronic risk
factors, with an AI agent that auto-logs clinical events when risk escalates.

Also includes a **Telegram bot agent** for remote monitoring — sends medicine/meal
reminders with inline confirmation buttons, vital sign threshold alerts (every 60s),
deterioration alerts (same 4-rule logic as the Early Warning tab), periodic status
reports, and an AI-powered free-text chat that answers clinical queries with full
patient context (vitals, NEWS2, PPG, history, risk, profile, adherence).

Run: `./run.sh` (Bluetooth mode — default) or `./run.sh --simulate` (mock data);
`./run.sh --no-bluetooth` for Pi local-sensor mode.

Desktop launchers: `news2-real.desktop` and `news2-simulate.desktop` (Raspberry Pi,
pass `--no-bluetooth` so the Pi keeps reading its attached sensors).

## Architecture

```
SensorThreads (skipped when      BluetoothReceiver (Pi-Health SPP)
 bluetooth_enabled)                       │
     │                                    │
     │                             bluetooth_bridge
     │                           (1s main-thread tick)
     │                                    │
     │                     publishes max30102 / mlx90614 / bme280
     │                             + bluetooth_spp keys
     ▼                                    ▼
            SensorRegistry (thread-safe, via threading.Lock)
     ▲                    │
     │                    ▼
PPGAgent (reverse-  root.after() callbacks at 250ms
 engineers PPG            │
 from vitals)      ┌──────┼──────────┬──────────────┬──────────────┐
     │             ▼      ▼          ▼              ▼              ▼
     │       DashboardTab  GraphsTab  CardiovascularTab  ...   TelegramBot
     │             │                    │              │    (remote alerts,
     │   PPG aggregation (20s)          │              │     reminders,
     │   → ppg_features table           │              │     AI chat)
     │             │                    │              │
     └─────────────┤                    │              │
                   ▼                    ▼              ▼
             Database (SQLite WAL, app/data/news2.db, 10 tables)

EarlyWarningTab: deterioration risk score (0–100) + AI auto-logger
    ↓
risk_scores table (every ~7s)
clinical_events table (auto_flag + manual events with risk snapshot)
```

**Simulation mode** (`--simulate`): 7 patient scenarios (stable, tachycardic, hypoxic,
septic, hypertensive, diabetic elderly, post-op) with realistic vital sign patterns
and optional patient profile injection.  Scenarios are defined in
`app/config/scenarios.py` and can be extended.

- **Entry point**: `app/main.py` → `app/ui/app.py` (News2App)
- **Sensor framework**: `app/sensors/base.py` (SensorBase, MockSensor)
- **Thread-safe registry**: `app/sensors/registry.py` (lock-protected dict)
- **NEWS2 scoring**: `app/utils/news2_scoring.py` (pure functions, 7 params → total)
- **Database**: `app/utils/data_logger.py` (SQLite, thread-safe, 10 tables)
- **PPG analysis**: `app/utils/ppg_analysis.py` (PPGProcessor + PPGReconstructor)
- **PPG agent**: `app/agents/ppg_agent.py` (reverse-engineers PPG metrics from vitals)
- **Deterioration risk**: `app/utils/deterioration_risk.py` (rule-based 0–100 score, EXPLORATORY)
- **Feature pipeline**: `app/utils/feature_pipeline.py` (multi-table join → pandas DataFrame)
- **Config**: `app/config/settings.py` (all tunable constants)

## Hardware Setup (Raspberry Pi 5)

```
I2C Bus 1 (GPIO 3=SDA, GPIO 5=SCL)  → /dev/i2c-1
├── 0x42 — Unknown device (possibly OLED/RTC)
├── 0x57 — DFRobot Gravity MAX30102 (SEN0518) ← MCU-based, NOT raw MAX30102!
└── 0x76 — BME280 temperature/humidity/pressure ✅

UART /dev/ttyAMA0
└── MAX30102 Modbus module (DFRobot) — HR + SpO₂ via Modbus RTU ✅

MLX90614 — On a different port (not bus 1), IR temperature
```

## CRITICAL: Two MAX30102 Sensors — Different Protocols!

### 1. UART MAX30102 (Modbus) — `/dev/ttyAMA0`, device addr 0x20
- **Driver**: `app/sensors/max30102_sensor.py`
- **Protocol**: Modbus RTU over serial at 9600 baud
- **Start command**: Write 0x0001 to holding register 0x0010
- **Read command**: Read 4 registers from 0x0006 → 13-byte response
  - resp[3] = SpO₂ (1 byte)
  - resp[5:9] = Heart Rate (4 bytes, big-endian)
- **Poll interval**: 4 seconds
- **Outputs**: heart_rate (BPM), spo2 (%), error
- **Status**: ✅ Working (no finger → returns zeros)

### 2. I2C MAX30102 at 0x57 — **DFRobot Gravity SEN0518** (NOT bare MAX30102!)
- **This module has an onboard MCU** that abstracts the MAX30102 chip.
- **You CANNOT read raw MAX30102 registers or FIFO data from it.**
- **You CANNOT get raw PPG waveform from this module.**
- The MCU controls the LED internally — there is no way to force the LED on.
- **Protocol**: Proprietary I2C register map (Modbus-like, NOT MAX30102 registers)

#### DFRobot Gravity I2C Protocol (MCU register map)

| Register | Read/Write | Size | Purpose |
|----------|-----------|------|---------|
| 0x04 | Read | 2 bytes | Device ID (should be 0x0020, but returns 0x0000 on this unit) |
| 0x0C | Read | 8 bytes | HR + SpO₂ data |
| 0x14 | Read | 2 bytes | Board temperature |
| 0x1C | Read/Write | 2 bytes | Baud rate config |
| 0x20 | Write | 2 bytes | Command: `[0x00,0x01]` = start, `[0x00,0x02]` = stop |

#### HR/SpO₂ data format (register 0x0C, 8 bytes):
```
rbuf[0]   = SpO₂ (%)
rbuf[1]   = SpO₂ valid flag
rbuf[2:6] = Heart Rate (4 bytes, big-endian)
rbuf[6]   = reserved
rbuf[7]   = Heartbeat valid flag
```

#### I2C Communication (synchronous, no Modbus CRC):
```python
import smbus2
bus = smbus2.SMBus(1)
ADDR = 0x57

# Start
bus.write_i2c_block_data(ADDR, 0x20, [0x00, 0x01])

# Read HR/SpO2
rbuf = bus.read_i2c_block_data(ADDR, 0x0C, 8)
spo2, hr = rbuf[0], (rbuf[2]<<24)|(rbuf[3]<<16)|(rbuf[4]<<8)|rbuf[5]

# Stop
bus.write_i2c_block_data(ADDR, 0x20, [0x00, 0x02])
```

#### DFRobot library reference
- GitHub: https://github.com/DFRobot/DFRobot_BloodOxygen_S
- Local clone at `/tmp/DFRobot_BloodOxygen_S/`
- Python files: `python/raspberry/DFRobot_BloodOxygen_S.py`, `DFRobot_RTU.py`
- Archived at: `/tmp/DFRobot_BloodOxygen_S/`

## File Inventory

| File | Status | Purpose |
|------|--------|---------|
| `app/main.py` | Clean | CLI entry, argparse, kiosk mode. Bluetooth on by default; `--no-bluetooth` = Pi local-sensor mode; `--bluetooth` only focuses the BT tab on startup |
| `app/ui/app.py` | Modified | Main Tkinter window, 13 tabs, sensor startup, logging loop, PPG aggregation (20s windows), PPGAgent + Baymax + TelegramBot |
| `app/ui/dashboard_tab.py` | Clean | 7 vital cards + NEWS2 badge + manual BP/O₂ |
| `app/ui/graphs_tab.py` | Modified | 6 Matplotlib sub-panels with LIVE/AGENT/DERIVED/SIMULATED badges |
| `app/ui/cardiovascular_tab.py` | Modified | HRV, PI, morphology, signal quality, tachogram, RR cross-check, persisted PPG features table |
| `app/ui/risk_factors_tab.py` | New | Tab 8 — patient demographics, measurements, lipid panel, glucose, lifestyle, medical history. BMI auto-calc. Audit trail saves. |
| `app/ui/profile_history_tab.py` | New | Tab 9 — table of saved profiles with Edit → Risk Profile switching |
| `app/ui/baymax_agent.py` | New | Baymax floating avatar + expandable chat panel, DeepSeek-powered |
| `app/ui/trend_analysis_tab.py` | Clean | Historical charts + linear regression forecasting |
| `app/ui/history_tab.py` | Clean | Paginated SQLite viewer, JSON/CSV export |
| `app/ui/acvpu_tab.py` | Clean | ACVPU assessment wizard |
| `app/ui/ai_tab.py` | Clean | DeepSeek API clinical analysis |
| `app/ui/theme.py` | Modified | Dark clinical console design tokens, per-OS fonts (Segoe UI/Consolas on Windows, Fira Sans/Fira Code elsewhere), `apply_theme()` central clam/ttk style pass (defines `Dashboard.TFrame`, dark Treeview/Notebook/Scrollbar), matplotlib rcParams + `darken_toolbar()` |
| `app/ui/widgets.py` | Modified | VitalCard (accent strip), News2Badge, dark FlatButton kinds, make_card, `tab_header()`, `ScrollableTab` (canvas scroller + mousewheel + width tracking) |
| `app/ui/food_tracking_tab.py` | New | Tab 10 — meal logging form + nutrition history table |
| `app/ui/medicine_tracking_tab.py` | New | Tab 11 — dose logging + adherence monitoring with progress bars |
| `app/ui/schedule_setup_tab.py` | New | Tab 12 — default meal times + recurring medicine schedule config (JSON in settings) |
| `app/ui/early_warning_tab.py` | New | Tab 13 — live deterioration risk score + component breakdown + clinical event logging form + AI auto-logger agent |
| `app/bluetooth/receiver.py` | New | BluetoothReceiver — desktop-side Pi-Health SPP receiver thread: connect state machine (10×3s retries, 30s cycles), 4 transports, JSON-lines parser (tolerant of future keys: `respiratory_rate`, `humidity_rh`, unknown keys preserved under `extra`), thread-safe snapshot API, pause/reconnect, MAC persistence (`bt_mac` setting). Self-test: `python -m app.bluetooth.test_receiver` |
| `app/sensors/bluetooth_bridge.py` | New | Bluetooth payload → standard registry keys (`max30102`/`mlx90614`/`bme280` + `bluetooth_spp`): pure functions `map_payload`/`stale_updates`/`bridge_updates` (freshness window, no-publish-before-first-payload gate). Self-test: `python -m app.sensors.test_bluetooth_bridge` |
| `app/sensors/test_bluetooth_bridge.py` | New | Self-test for the bridge: mapping, 0→None vitals, future keys, staleness clearing, freshness boundaries, end-to-end registry publish |
| `app/ui/bluetooth_tab.py` | New | Tab 14 — Bluetooth Monitor: status banner, MAC entry + Connect/Disconnect, 4 VitalCards, rolling Treeview; 1s `after()` refresh polling receiver.snapshot() |
| `bluetooth_operation/` | New (cloned) | Pi-side transmitter reference (`bt_transmit.py` = RFCOMM server, `read_sensors.py`, DFRobot libs) — NOT imported by the app; stays as-is |
| `app/ui/data_import_tab.py` | New | Standalone tab — CSV file upload wizard with auto table detection, preview, and background import. Not yet wired into the notebook. |
| `app/sensors/base.py` | Clean | SensorBase + MockSensor (sine/jitter helpers) |
| `app/sensors/registry.py` | Clean | Thread-safe dict with rate-limited UI callbacks |
| `app/sensors/bme280_sensor.py` | Clean | BME280 I²C + BreathDetector |
| `app/sensors/max30102_sensor.py` | Clean | MAX30102 Modbus/Serial driver |
| `app/sensors/max30102_raw.py` | New | I2C raw PPG driver. Auto-disables after 3s empty FIFO (DFRobot Gravity detection). Only works with bare MAX30102 breakout. |
| `app/sensors/mlx90614_sensor.py` | Clean | MLX90614 IR temperature |
| `app/sensors/breath_detector.py` | Clean | Dual-EMA humidity breath detection |
| `app/agents/__init__.py` | New | Agents package |
| `app/agents/ppg_agent.py` | New | PPGAgent — reverse-engineers PPG metrics from HR, SpO₂, BP, age, smoking, conditions. Parameterized waveform → PPGProcessor → Cardiovascular tab. |
| `app/agents/telegram_bot.py` | New | TelegramBot — full async Telegram bot with AI chat (DeepSeek), medicine/meal reminders with inline keyboard, vital threshold monitoring every 60s, deterioration alerts (same 4 rules), periodic status reports, midnight daily reset. Uses python-telegram-bot v21+. |
| `app/utils/news2_scoring.py` | Clean | Pure NEWS2 scoring functions |
| `app/utils/data_logger.py` | Modified | SQLite manager (WAL, 7-day retention). 10 tables: readings, assessments, sensor_events, settings, patient_profile, food_log, medicine_log, ppg_features, clinical_events, risk_scores. |
| `app/utils/ppg_analysis.py` | New | PPGProcessor — HR, HRV, PI, morphology, quality, resp. PPGReconstructor — centralized 4-Gaussian synthetic PPG with physiological parameterization. |
| `app/utils/config.py` | Clean | Legacy JSON config loader |
| `app/config/settings.py` | Modified | All constants, NEWS2 bands, PPG params, DeepSeek config, Telegram config, EVENT_TYPES, PPG_FEATURE_WINDOW_S |
| `app/config/scenarios.py` | New | 7 patient simulation scenarios (stable, tachycardic, hypoxic, septic, hypertensive, diabetic elderly, post-op). Each defines vitals baselines/amplitudes + optional patient profile overrides. |
| `app/utils/feature_pipeline.py` | New | Feature-join pipeline: readings + ppg_features + profile + adherence → pandas DataFrame |
| `app/utils/deterioration_risk.py` | New | Rule-based deterioration risk score (0–100, 6 components, chronic multiplier) — EXPLORATORY |
| `app/utils/data_importer.py` | New | CSV-to-DB bulk loader. Auto-detects target table from column names, type conversion, CLI + programmatic API. Also includes `generate_test_data()` for direct DB injection. |
| `generate_test_data.py` | New | CLI tool — generates synthetic CSV files for all 8 tables into a directory for bulk import testing. |
| `import_data.py` | New | CLI shim — thin wrapper around `app/utils/data_importer.py` main(). |
| `news2-real.desktop` | New | Desktop launcher for Raspberry Pi — runs live sensors |
| `news2-simulate.desktop` | New | Desktop launcher for Raspberry Pi — runs in simulate mode |
| `ETHICAL_CONSIDERATIONS.md` | New | Synthetic PPG data ethics, regulatory context, responsible use guidelines |
| `dataset.md` | New | Complete inventory of all ~120 data points across 12 categories |

## 13 Tabs (+1 standalone)

1. **Dashboard** — 7 vital cards, NEWS2 badge, manual BP/O₂, logging config, quick actions
2. **ACVPU Assessment** — Clinical consciousness wizard (A→C→V→P→U)
3. **Trends** — 6 Matplotlib sub-tabs (Vitals, Humidity/Pressure, Breath Detail, HR/SpO₂, PPG Waveform, Raw PPG Signal)
4. **History** — Paginated SQLite browser with date filter + JSON/CSV export
5. **AI Analysis** — DeepSeek LLM clinical interpretation
6. **Trend Analysis** — Historical data + linear regression + forecast
7. **Cardiovascular** — PPG-derived metrics (HRV, PI, morphology, tachogram, RR cross-check) + persisted PPG features table
8. **Risk Profile** — Patient demographics, physical measurements, lipid panel, glucose, lifestyle, medical history form with BMI auto-calc + audit trail
9. **Profile History** — Table of saved profiles with Edit → Risk Profile tab switching
10. **Food Tracking** — Meal logging form + nutrition history table
11. **Medicine Tracking** — Dose logging + adherence monitoring with progress bars
12. **Schedule Setup** — Default meal times + recurring medicine schedule config (JSON in settings)
13. **Early Warning** — Deterioration risk score (0–100) from NEWS2 + PPG trends + chronic factors; clinical event logging for retrospective validation
14. **Bluetooth Monitor** — *On by default* (the main PC input path); `--no-bluetooth` hides it for Pi local-sensor mode. Receives the Pi-Health Bluetooth Classic SPP stream (`bluetooth_operation/bt_transmit.py`, RFCOMM ch 1, JSON lines: ambient/human temp, SpO₂, HR) — status banner, latest-value cards, rolling table. Transports: Windows ctypes AF_BTH (stdlib; pybluez2 probed if installed — its master RFCOMM socket raises KeyError on Windows, so the probe decides), Linux native `AF_BLUETOOTH` socket or `/dev/rfcomm0` read path (frozen bundle — its Python lacks AF_BLUETOOTH; the tab shows the `sudo rfcomm connect` hint). In Bluetooth mode the received vitals also feed the whole app (dashboard, logging, graphs, PPG agent, Telegram) via `app/sensors/bluetooth_bridge.py`, which publishes the payload under the standard registry keys — local hardware sensor threads are skipped in this mode.

**Standalone (not wired into notebook):**
- **Data Import** — CSV file upload wizard with auto table detection, 5-row preview, background import thread, and "Generate Test Data" quick-fill button

## Floating UI

- **Baymax** — Clickable avatar (bottom-right corner). Expands into chat panel powered by DeepSeek. Has access to live vitals, PPG metrics, recent history, and patient profile. Personality: warm, reassuring, non-diagnostic. Purple AGENT badge on data displays.

## PPG Data Source Badges

| Badge | Color | Meaning |
|-------|-------|---------|
| **LIVE** | Green `#00E676` | Real bare MAX30102 I²C providing raw FIFO data |
| **AGENT** | Purple `#7C4DFF` | PPGAgent reverse-engineering from HR + patient profile |
| **DERIVED** | Orange `#F57C00` | Legacy mock — simpler model, fewer parameters |
| **SIMULATED** | Orange `#F57C00` | Fully synthetic — no sensor input at all |

## Database Schema (SQLite, `app/data/news2.db`)

See **[dataset.md](dataset.md)** for the complete inventory of all ~96 data points.

- **readings** — timestamp, 7 vitals, 7 NEWS2 sub-scores, total, clinical_risk
- **assessments** — ACVPU records (patient, assessor, baseline, acvpu, score, json)
- **sensor_events** — sensor connect/disconnect/error log
- **settings** — key-value store (DeepSeek API key persistence, meal/medicine schedules, `telegram_registered_chats`, `telegram_connected_devices`, `telegram_device_roles`, `telegram_message_routes`)
- **patient_profile** — demographics, physical measurements, lipid panel, glucose, lifestyle, medical history (JSON), notes. Each save = new row (audit trail).
- **food_log** — meal entries (date, type, food, scheduled/actual time, calories, notes)
- **medicine_log** — medication doses (date, name, dosage, scheduled/actual time, auto-computed status, notes)
- **ppg_features** — aggregated PPG metrics (20s windows: HRV, PI, morphology, quality, PPG-RR means/mins/maxes)
- **clinical_events** — manual incident log (type, confidence, notes) for retrospective risk score validation

## Key Patterns

- **Dark theme**: single style pass via `apply_theme(root)` in app.py `__init__` BEFORE any widget is built (clam + `Dashboard.TFrame` definition, dark Treeview/Notebook/Scrollbar). All colours flow through `COLORS` in theme.py — new UI code must use tokens, never hex literals.
- **Fonts**: resolved at import time per-OS in theme.py (Segoe UI/Consolas on Windows, Fira Sans/Fira Code elsewhere) — do NOT mutate `theme.FONT_*` at runtime (from-imports won't see it).
- **Window**: starts maximized via `attributes("-zoomed", True)` (try/except, skipped in kiosk); 1280x900 geometry fallback; two-breakpoint tab ladder in `_update_tab_responsive`.
- **BT status chip**: header chip (● BT LIVE/CONNECTING/OFFLINE) driven by a 1 Hz `_schedule_bt_chip` tick reading `receiver.snapshot()["state"]` — independent of the bridge (which is inactive in simulate mode).
- **Scrollable tabs**: `ScrollableTab` base (canvas scroller + mousewheel + inner-width tracking) + `tab_header(parent, eyebrow, title, desc)` replace the old copy-pasted `_build_scroll_area`/`_build_header` blocks; `self.body` (alias `self._inner`) is the content frame. acvpu keeps its custom layout.
- **matplotlib**: rcParams set dark once in `apply_theme`; `darken_toolbar(toolbar)` required after toolbar creation/`update()` (NavigationToolbar2Tk ignores rcParams); series colours via `plot_*` tokens.
- Sensors: `poll()` returns dict with `error` key (None = success)
- Registry: `update(name, data)` from any thread; `read_all()` from UI thread
- Logging: Only when ALL 7 NEWS2 params present (RR, SpO₂, Temp, HR, BP, ACVPU, Air/O₂)
- Mock sensors: `--simulate` flag creates MockSensor subclasses
- Mock fallback for raw PPG: PPGAgent runs always, checks for real I2C data (source="live") → yields if real HW active
- Graph panels: Path 1 = real/agent data, Path 2 = synthetic fallback (4-Gaussian pulse model)
- Kiosk mode: Fullscreen, exit via 5 taps in top-right corner within 3 seconds
- PPGReconstructor: centralized synthetic PPG model. `pulse()` = fixed shape (backward compat). `pulse_parameterized()` = dynamic morphology from BP, age, perfusion. `generate()` = full IR+Red buffer.
- PPGAgent: collects HR/SpO₂/BP from registry + age/smoking/conditions from DB → parameterized waveform → PPGProcessor analysis → Cardiovascular tab
- Profile History → Risk Profile: click Edit → loads profile by ID → switches tab. Each save = new row (preserves audit trail).
- Baymax: floating avatar in bottom-right. `place(relx=1.0, rely=1.0, anchor="se")`. Expand/collapse chat panel. Same DeepSeek API pattern as AI tab.
- `_launch_sensor()`: uses `getattr(sensor, 'name', type(sensor).__name__)` for thread naming — works with any object that has `run()`.
- **PPG aggregation**: app.py `_schedule_ppg_aggregation()` samples registry analysis at 1 Hz, writes mean/min/max rows to `ppg_features` every ~20s.
- **Deterioration risk score**: 6 weighted components (NEWS2 trend 25%, RMSSD deviation 25%, PI trend 20%, SpO₂ trend 15%, RR disagreement 10%, quality drop 5%) × chronic multiplier (1.0–1.5× based on BMI, cholesterol, adherence). Output 0–100 with risk band and human-readable drivers.
- **Risk score persistence**: every score is written to `risk_scores` table with component breakdown + driver summary for retrospective analysis.
- **AI auto-logger**: 4 decision rules (high risk ≥75, sustained elevated ≥50×3 readings, autonomic+respiratory combo, NEWS2 escalation ≥7) autonomously write `auto_flag` events to `clinical_events` with cooldowns and transition tracking to prevent spam.
- **Clinical events**: manual + auto events each carry a risk score snapshot (score, band, drivers, component breakdown) so every event is self-contained for later correlation.
- **Telegram bot agent** (`app/agents/telegram_bot.py`): Runs in its own daemon thread with a dedicated asyncio event loop (same pattern as PPGAgent). Uses python-telegram-bot v21+ with `Application`, `JobQueue` for periodic tasks, and `CallbackQueryHandler` for inline keyboard buttons. Key behaviors:
  - `/start` auto-registers chat IDs (persisted to DB settings table as JSON)
  - Every interaction (all commands, text, voice, inline buttons) captures per-chat metadata — first_name, username, registered_at, last_seen_at — to the `telegram_connected_devices` settings key (dict keyed by str chat_id, writes throttled to 1/60s per chat). Powers the Mini App "Devices" tab via `GET /api/v1/telegram/devices` (merges with `telegram_registered_chats`, placeholder rows for chats lacking metadata)
  - Device roles: each chat gets a role (Clinician/Relative/Patient) via the Devices tab dropdown — stored in `telegram_device_roles` (JSON dict str(chat_id) → role, written ONLY by the web API via `POST /api/v1/telegram/devices/<chat_id>/role`; the bot reads it fresh every tick for routing)
  - Role-based message routing: `telegram_message_routes` matrix (JSON category → [roles]) gates the 4 proactive send paths via `_resolve_chat_ids(category)` — Warnings/Reminders/Status/Announcement. Defaults: Warnings→Clinician+Relative, Reminders→Relative+Patient, Status→Clinician+Relative, Announcement→Clinician+Relative. Chats with NO role set receive everything; replies (medicine button confirmations, free-text confirmations, AI chat) are never filtered. Shared constants + `normalize_message_routes()` + `filter_chat_ids_by_category()` live in `app/config/settings.py`
  - Mini App "Routing" tab: matrix of toggle pills (per category × role) + type-based Send Message composer (`POST /api/v1/telegram/broadcast` — server computes role-allowed recipients). Tunnel-link notifications (app.py `_notify_telegram_web_url` / startup.sh) are routed as Announcement via the same matrix — the Patient doesn't receive dashboard-link messages
  - Mini App "Reminders" tab: dropdown of Patient-role devices → meal/medicine/custom reminders with AI-worded, varied phrasing per send (`POST /api/v1/telegram/patient-reminder` — DeepSeek temperature 1.2, local template fallback; sends via the Bot API so it works without the desktop app running). Also loads the medicine schedule (`GET /api/v1/telegram/medicine-schedule`) as a list with a per-row "Send reminder" button — medicine messages always mention the medicine name (prompt enforces it; named fallback templates embed it) and hold the clock time (plus the scheduled time when sent from the schedule row). Works alongside the existing scheduled reminder automation.
  - Medicine reminders arrive with [✅ Taken] [⏰ Snooze] [❌ Missed] inline buttons — no typing needed
  - Free-text replies check for a pending medicine confirmation first; if none, route to DeepSeek AI chat
  - Vital threshold monitor runs every 60s, alerts on the first abnormal reading, re-alerts every 60s while vital stays outside normal range
  - Deterioration alert checker runs every 60s with the same 4 rules as the Early Warning tab
  - Midnight JobQueue daily reset clears reminder/snooze/pending tracking
  - AI chat builds a comprehensive context snapshot (vitals, NEWS2, PPG, last 30 readings, hourly stats for 1h/6h/24h, PPG features history, clinical events, risk scores, adherence, profile, schedules, food log) and sends it to DeepSeek
  - Alert cooldowns prevent duplicate messages (same trigger key blocked for TELEGRAM_ALERT_COOLDOWN_S)
- **Simulation scenarios** (`app/config/scenarios.py`): 7 predefined patient types selectable in simulate mode. Each defines vitals baselines (with sine wave amplitudes and periods) plus optional patient profile overrides that get inserted into the DB on selection. Scenarios produce clinically meaningful NEWS2 scores and deterioration risk patterns for testing the Early Warning tab and Telegram alerts.
- **Data import pipeline** (`app/utils/data_importer.py`): Bulk CSV-to-DB loader with auto table detection (matches CSV columns against known table schemas, requires ≥3 matching columns). Handles type conversion based on column name patterns. `generate_test_data()` function injects synthetic data directly into all 8 tables without needing CSV files — used by the Data Import tab's "Generate Test Data" button. CLI tools: `import_data.py` and `generate_test_data.py`.
- **Desktop launchers**: `news2-real.desktop` and `news2-simulate.desktop` provide one-click launch from the Raspberry Pi desktop. Both point at `run.sh` with appropriate flags. Category: Science/System/Monitor.
- **Bluetooth receiver** (`app/bluetooth/receiver.py`): thread launched via `_launch_sensor` when `bluetooth_enabled` (on by default — the PC's main input; `--no-bluetooth` disables it for Pi local-sensor mode; always on in frozen builds). Windows: ctypes AF_BTH Winsock transport (stdlib-only; pybluez2 probed but not bundled — PyPI has no cp313 wheels and its master RFCOMM socket is broken on Windows); Linux: AF_BLUETOOTH socket when available else `/dev/rfcomm0` (never spawns sudo — tab shows the command hint). Pi is the transmitter.
- **Bluetooth bridge** (`app/sensors/bluetooth_bridge.py` + `_bt_bridge_tick` in app.py): in Bluetooth mode the receiver payload is published to the *standard* registry keys (`max30102` HR/SpO₂, `mlx90614` body/ambient temp, `bme280` humidity/RR when the Pi adds them) by a 1 Hz main-thread tick, so logging, dashboard, graphs, Telegram, Baymax, the PPG agent, and the web API consume BT vitals unchanged. Local hardware sensor threads are **skipped** when `bluetooth_enabled` (their imports never load smbus2/serial/Adafruit on a sensor-less PC). Before the first payload nothing is published; after data has flowed, a disconnected/stale receiver (older than `BT_STALE_S`) publishes all-None dicts with an `error` so cards clear. The bridge is inactive in simulate mode (mocks stay authoritative).
- **Portable packaging** (`packaging/`, `launcher.py`, `.github/workflows/build-portable.yml`): PyInstaller onedir bundles for Linux x86_64 + Windows, built by GitHub Actions (ubuntu-22.04 for glibc 2.35 / windows-latest, Python 3.13) on tag pushes (`v*`) or workflow_dispatch. Zips unzip to an `application/` folder — no Python installs needed. `launcher.py` is the frozen entry: GUI mode injects `--db-path <exe-dir>/data/news2.db`; `--flask-server` sentinel re-enters the bundled web server in-process (server.py unchanged). `packaging/news2.spec` excludes the voice-STT stack + Pi-only libs, trims matplotlib to tkagg, and hidden-imports engineio/socketio threading async mode (frozen detection otherwise fails). `packaging/snapshot_db.py` copies the Pi's live DB into the bundle via VACUUM INTO. Windows porting edits in `app/ui/app.py`: tempdir Flask log path, frozen-aware Flask launch, CREATE_NO_WINDOW subprocesses, per-OS cloudflared download/dests, drain-thread tunnel URL scan (replaces select), taskkill branch in `_stop_web_server`. The `application/` folder and `build-venv/`/`build-pyinstaller/` are gitignored.

## Dependencies

adafruit-circuitpython-bme280, adafruit-circuitpython-mlx90614, smbus2, pyserial,
matplotlib, numpy, pillow, lgpio, pandas, python-telegram-bot[job-queue] — all installed in `venv/`

## Roadmap

See `PREDICT_PREVENT_PLAN.md` and `PREDICT_PREVENT_BRIEF.md`:
- **PREDICT**: ✅ Deterioration Risk Score, ✅ PPG Feature Persistence, ✅ Feature Pipeline, Early Warning Thresholds, Time-to-Escalate
- **PREVENT**: ✅ Smart Alerting (AI auto-logger), Clinical Pattern Recognition, Post-Intervention Analysis
- **VALIDATE**: Retrospective correlation of risk scores against logged clinical events (requires real event data)
