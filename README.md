# NEWS2+ Patient Monitoring Dashboard

A real-time patient monitoring dashboard for computing the **National Early Warning Score (NEWS2)** from live sensor data. Built with Python and Tkinter, designed to run on a Raspberry Pi with I²C/Serial medical sensors.

## What is NEWS2?

[NEWS2](https://www.rcplondon.ac.uk/projects/outputs/national-early-warning-score-news-2) is a standardised early warning score used across the NHS (UK). It aggregates seven physiological parameters into a single aggregate score (0–15) that identifies acutely ill patients at risk of deterioration:

| Parameter | Scale | Score range |
|---|---|---|
| Respiratory Rate | 0–3 | breaths/min |
| SpO₂ | 0–3 | % saturation (Air scale 1 or O₂ scale 2) |
| Temperature | 0–3 | °C |
| Heart Rate | 0–3 | BPM |
| Systolic BP | 0–3 | mmHg |
| ACVPU | 0 or 3 | Alert / Confusion / Voice / Pain / Unresponsive |
| Air or Oxygen | — | Selects SpO₂ scale |

Clinical risk bands: **Low** (0–4), **Medium** (5–6), **High** (7+).

> ⚠️ **Disclaimer:** This is a decision-support tool only. Always follow local NEWS2 policy and clinical judgement.

## Features

- **Live 7-parameter vital sign monitoring** with colour-coded NEWS2 sub-scores
- **ACVPU consciousness assessment** — structured clinical decision tool
- **Real-time trend graphs** with configurable time windows
- **SQLite-backed history** with pagination and JSON export
- **Mock sensor mode** — full demo without hardware
- **Modular sensor framework** — add new sensors via a simple base class
- **Responsive dashboard grid** — adapts to window size
- **Configurable logging interval** — 1–5 second granularity
- **Automatic data pruning** — 7-day retention by default

## Hardware Requirements

| Sensor | Interface | Measures |
|---|---|---|
| **BME280** | I²C (0x76) | Temperature, humidity, pressure → respiratory rate |
| **MLX90614** | I²C (0x5A) | Body (object) temperature, ambient temperature |
| **MAX30102** | Serial UART (Modbus) | Heart rate, SpO₂ |

Designed for **Raspberry Pi** (tested on Raspberry Pi 5, Debian 13 "Trixie") with I²C and serial enabled.

## Software Requirements

- **Python** ≥ 3.11
- **Operating System:** Linux (Debian/Ubuntu/Raspberry Pi OS)
- **I²C enabled:** `sudo raspi-config` → Interface Options → I2C → Enable
- **Serial enabled:** `sudo raspi-config` → Interface Options → Serial → Disable login shell, Enable hardware

### Dependencies

```
adafruit-circuitpython-bme280
adafruit-circuitpython-mlx90614
smbus2
pyserial
matplotlib
numpy
pillow
lgpio
```

## Quick Start

```bash
# 1. Clone
git clone https://github.com/Abrar051/News2Plus.git
cd News2Plus

# 2. Create virtual environment and install dependencies
./setup_venv.sh

# 3. Run in simulation mode (no hardware required)
./run.sh --simulate

# 4. Run with real sensors
./run.sh

# 5. Custom database location
./run.sh --db-path /tmp/custom_news2.db
```

## Project Structure

```
News2-/
├── app/
│   ├── main.py                  # CLI entry point, argument parsing
│   ├── config/
│   │   └── settings.py          # All tunable constants, NEWS2 bands, colours
│   ├── sensors/
│   │   ├── base.py              # SensorBase + MockSensor abstract classes
│   │   ├── registry.py          # Thread-safe sensor data registry
│   │   ├── bme280_sensor.py     # BME280 I²C driver
│   │   ├── mlx90614_sensor.py   # MLX90614 I²C driver
│   │   ├── max30102_sensor.py   # MAX30102 serial/Modbus driver
│   │   └── breath_detector.py   # Humidity-based breath detection algorithm
│   ├── ui/
│   │   ├── app.py               # Main Tkinter application window
│   │   ├── dashboard_tab.py     # Live vital signs grid + NEWS2 badge
│   │   ├── acvpu_tab.py         # ACVPU consciousness assessment tool
│   │   ├── graphs_tab.py        # Real-time trend graphs (Matplotlib)
│   │   ├── history_tab.py       # Database query + JSON export
│   │   ├── theme.py             # Design tokens (colours, fonts, ACVPU data)
│   │   └── widgets.py           # Reusable UI components (VitalCard, Badges)
│   └── utils/
│       ├── news2_scoring.py     # Pure scoring functions (7 parameters → total)
│       ├── data_logger.py       # SQLite database manager
│       └── config.py            # (Legacy) config loader
├── run.sh                       # Launch script (activates venv)
├── setup_venv.sh                # One-time virtualenv setup
├── requirements.txt             # Python dependencies
├── conciousness.py              # Standalone ACVPU assessment (reference)
├── heart_oxygen.py              # Standalone MAX30102 test script
├── breath_rate.py               # Standalone breath detection test
├── br_sp.py / br_sp_news2.py   # Breath detection algorithm prototypes
├── read_temperature.py          # Standalone MLX90614 test script
└── venv activation              # Venv activation command reference
```

## Architecture

```
┌─────────────────────────────────────────────────────────┐
│                    Tkinter Main Thread                    │
│  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌───────────┐  │
│  │Dashboard │ │  ACVPU   │ │  Graphs  │ │  History  │  │
│  │   Tab    │ │   Tab    │ │   Tab    │ │    Tab    │  │
│  └────┬─────┘ └────┬─────┘ └────┬─────┘ └─────┬─────┘  │
│       │             │            │              │        │
│  ┌────┴─────────────┴────────────┴──────────────┴────┐  │
│  │              SensorRegistry (thread-safe)          │  │
│  │           callbacks via root.after()                │  │
│  └────────────────────────┬───────────────────────────┘  │
│                            │                              │
│  ┌─────────────────────────┴──────────────────────────┐  │
│  │              Data Logger → SQLite                    │  │
│  └─────────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────┘
          ▲              ▲              ▲
          │              │              │
     ┌────┴────┐   ┌─────┴────┐   ┌────┴─────┐
     │ BME280  │   │ MLX90614 │   │ MAX30102 │
     │  (I²C)  │   │  (I²C)   │   │ (Serial) │
     └─────────┘   └──────────┘   └──────────┘
```

### Data Flow

1. **Sensor threads** poll hardware at fixed intervals (BME280: 50ms for breath detection, MLX90614: 1s, MAX30102: 4s).
2. Each thread writes to the **SensorRegistry** — a thread-safe dictionary protected by a lock.
3. The registry schedules callbacks on the Tkinter main thread via `root.after()`, avoiding GUI threading issues.
4. The **Dashboard tab** reads at 250ms (4 Hz) to keep the display smooth.
5. The **Data Logger** writes full readings to SQLite every 1–5 seconds (configurable), computing NEWS2 scores at write time.
6. The **Graphs tab** subscribes to registry callbacks and uses a ring buffer for efficient redrawing.

### Breath Detection Algorithm

Respiratory rate is derived from the BME280 humidity signal using:
- **Dual exponential moving averages** (fast α=0.35, slow α=0.03)
- **Peak detection** above a threshold (0.8% RH differential)
- **Refractory period** (1.2s) to prevent double-counting
- **Timeout** (5s) — if no recent peak, RR resets to 0
- **Rolling window** (60s) for calculating breaths per minute

## Usage Modes

### Simulation Mode (`--simulate`)

Generates realistic synthetic data using sine waves with jitter. No hardware required — ideal for development, testing, and demonstration.

```bash
./run.sh --simulate
```

### Live Mode (default)

Connects to real sensors on the I²C bus and serial port.

```bash
./run.sh
```

## Configuration

All settings in `app/config/settings.py`:

| Setting | Default | Description |
|---|---|---|
| `I2C_BUS` | `1` | I²C bus number |
| `BME280_ADDR` | `0x76` | BME280 I²C address |
| `MLX90614_ADDR` | `0x5A` | MLX90614 I²C address |
| `SERIAL_PORT` | `/dev/ttyAMA0` | MAX30102 serial port |
| `BAUD_RATE` | `9600` | Serial baud rate |
| `LOG_INTERVAL_S` | `5` | Seconds between database writes |
| `DATA_RETENTION_DAYS` | `7` | Auto-delete readings older than this |
| `UI_REFRESH_MS` | `250` | Dashboard refresh interval |
| `GRAPH_HISTORY_S` | `60` | Default graph time window |

### NEWS2 Scoring Bands

All NEWS2 threshold bands are configurable in the same file (`RR_BANDS`, `SPO2_AIR_BANDS`, `SPO2_O2_BANDS`, `TEMP_BANDS`, `HR_BANDS`, `BP_BANDS`, `RISK_BANDS`). This allows adaptation to local protocols or future NEWS3 standards.

## Data Storage

Readings are stored in a WAL-mode SQLite database at `app/data/news2.db`:

| Table | Contents |
|---|---|
| `readings` | Timestamped vital signs + NEWS2 scores (7 parameters, sub-scores, total, risk) |
| `assessments` | ACVPU assessment records (patient, assessor, baseline, result) |
| `sensor_events` | Sensor connect/disconnect/error log |

### Export

Use the **History** tab in the GUI to browse readings and export to JSON, or query the database directly:

```bash
sqlite3 app/data/news2.db "SELECT * FROM readings ORDER BY timestamp DESC LIMIT 10"
```

## Keyboard Shortcuts

| Key | Action |
|---|---|
| `Ctrl+1` | Dashboard tab |
| `Ctrl+2` | ACVPU Assessment tab |
| `Ctrl+3` | Trends tab |
| `Ctrl+4` | History tab |

## Troubleshooting

**"Virtual environment not found"** — Run `./setup_venv.sh` first.

**"Sensor error" / no readings** — Verify I²C is enabled (`ls /dev/i2c*` should show `/dev/i2c-1`) and sensors are wired correctly. Test with standalone scripts (`read_temperature.py`, `heart_oxygen.py`).

**MAX30102 no data** — The sensor takes ~4 seconds per sample. Keep finger still on the sensor. Ensure serial is enabled and `/dev/ttyAMA0` is accessible.

**"Waiting for: BP, ACVPU" / no logs** — All 7 NEWS2 parameters must be present before logging begins. Set Blood Pressure and ACVPU manually via the dashboard cards.

## License

This project is provided for educational and research purposes. No license specified.

---

*Built for the Raspberry Pi + Debian 13 ecosystem. Decision-support aid only — not a substitute for clinical judgement.*
