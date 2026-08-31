"""All tunable constants for the NEWS2 dashboard."""

# ---------------------------------------------------------------------------
# I2C / Sensor addresses
# ---------------------------------------------------------------------------
I2C_BUS = 1
BME280_ADDR = 0x76
MLX90614_ADDR = 0x5A

# ---------------------------------------------------------------------------
# MAX30102 serial / UART
# ---------------------------------------------------------------------------
SERIAL_PORT = "/dev/ttyAMA0"
BAUD_RATE = 9600
MAX30102_DEVICE_ADDR = 0x20

# ---------------------------------------------------------------------------
# Polling intervals (seconds)
# ---------------------------------------------------------------------------
POLL_INTERVALS = {
    "bme280": 0.05,      # 50 ms — 20 Hz for breath detection
    "mlx90614": 1.0,     # 1 s
    "max30102": 4.0,     # 4 s
}

# ---------------------------------------------------------------------------
# UI refresh rate
# ---------------------------------------------------------------------------
UI_REFRESH_MS = 250      # ms between UI updates from registry

# ---------------------------------------------------------------------------
# Data logging
# ---------------------------------------------------------------------------
LOG_INTERVAL_S = 5       # seconds between database writes
DATA_RETENTION_DAYS = 7  # auto-delete rows older than this
DB_PATH = None           # None = app/data/news2.db (resolved at runtime)

# ---------------------------------------------------------------------------
# MAX30102 Direct I2C (raw FIFO — separate from the Modbus serial module)
# ---------------------------------------------------------------------------
MAX30102_I2C_ADDR = 0x57       # default I2C address for MAX30102 breakout
MAX30102_RAW_ENABLED = True    # set False to skip raw I2C sensor entirely

# ---------------------------------------------------------------------------
# PPG signal analysis
# ---------------------------------------------------------------------------
PPG_SAMPLE_RATE = 100           # Hz — FIFO sample rate
PPG_PEAK_REFRACTORY_MS = 300   # min ms between peaks (HR ≤ 200)
PPG_HRV_WINDOW_S = 60          # window for SDNN/RMSSD calculation
PPG_PI_WINDOW_S = 2            # DC smoothing window for PI
PPG_RESP_WINDOW_S = 30         # respiration envelope window
PPG_QUALITY_WINDOW_S = 10      # signal quality assessment window

# ---------------------------------------------------------------------------
# Breath detection (from br_sp_news2.py)
# ---------------------------------------------------------------------------
BREATH_FAST_ALPHA = 0.35
BREATH_SLOW_ALPHA = 0.03
BREATH_THRESH_RH = 0.8
BREATH_MIN_INTERVAL = 1.2
BREATH_TIMEOUT = 5.0
BREATH_RR_WINDOW = 60

# ---------------------------------------------------------------------------
# Graph display
# ---------------------------------------------------------------------------
GRAPH_HISTORY_S = 60      # default visible window in seconds
GRAPH_MAX_POINTS = 3600   # ring-buffer capacity (1 h at 1 Hz)
GRAPH_UPDATE_MS = 250     # graph redraw throttle

# ---------------------------------------------------------------------------
# NEWS2 thresholds
# ---------------------------------------------------------------------------
# Respiratory Rate (breaths/min)
RR_BANDS = [
    (8, 3, "≤8"),
    (11, 1, "9–11"),
    (20, 0, "12–20"),
    (24, 2, "21–24"),
    (float("inf"), 3, "≥25"),
]

# SpO2 (%) — Scale 1 (patient on room AIR)
SPO2_AIR_BANDS = [
    (91, 3, "≤91"),
    (93, 2, "92–93"),
    (95, 1, "94–95"),
    (float("inf"), 0, "≥96"),
]

# SpO2 (%) — Scale 2 (patient on supplemental OXYGEN)
SPO2_O2_BANDS = [
    (93, 3, "≤93"),
    (95, 2, "94–95"),
    (97, 1, "96–97"),
    (float("inf"), 0, "≥98"),
]

# Temperature (°C)
TEMP_BANDS = [
    (35.0, 3, "≤35.0"),
    (36.0, 1, "35.1–36.0"),
    (38.0, 0, "36.1–38.0"),
    (39.1, 1, "38.1–39.0"),
    (float("inf"), 2, "≥39.1"),
]

# Heart Rate (BPM)
HR_BANDS = [
    (40, 3, "≤40"),
    (50, 1, "41–50"),
    (90, 0, "51–90"),
    (110, 1, "91–110"),
    (130, 2, "111–130"),
    (float("inf"), 3, "≥131"),
]

# Blood Pressure — systolic (mmHg)
BP_BANDS = [
    (90, 3, "≤90"),
    (100, 2, "91–100"),
    (110, 1, "101–110"),
    (219, 0, "111–219"),
    (float("inf"), 3, "≥220"),
]

# Clinical risk bands
RISK_BANDS = [
    (4, "Low"),
    (6, "Medium"),
    (float("inf"), "High"),
]

# ---------------------------------------------------------------------------
# Deterioration Risk Score
# ---------------------------------------------------------------------------
PPG_FEATURE_WINDOW_S = 20  # aggregation window for ppg_features table

EVENT_TYPES = [
    "rapid_response_called",
    "code_blue",
    "fall",
    "manual_flag",
    "auto_flag",
    "other",
]

# ---------------------------------------------------------------------------
# DeepSeek AI Analysis
# ---------------------------------------------------------------------------
DEEPSEEK_API_KEY = None  # Set via UI or environment variable
DEEPSEEK_MODEL = "deepseek-chat"
DEEPSEEK_API_URL = "https://api.deepseek.com/v1/chat/completions"
DEEPSEEK_TIMEOUT_S = 30

# ---------------------------------------------------------------------------
# Telegram Bot
# ---------------------------------------------------------------------------
TELEGRAM_ENABLED = True
TELEGRAM_BOT_TOKEN = "8508982939:AAEUCAthv12M3HsvuYzMB-Ja43NvHWoHJXQ"  # Get from @BotFather on Telegram
TELEGRAM_CHAT_ID = None    # Default recipient chat ID (optional; /start auto-registers)
TELEGRAM_STATUS_INTERVAL_MIN = 60   # Minutes between periodic status reports
TELEGRAM_ALERT_COOLDOWN_S = 300     # Seconds between deterioration alerts
TELEGRAM_REMINDER_ADVANCE_MIN = 5   # Send reminders N minutes before scheduled time

# Role-based message routing (shared by the bot and the web API)
TELEGRAM_DEVICE_ROLES = ("Clinician", "Relative", "Patient")
TELEGRAM_MESSAGE_CATEGORIES = ("Warnings", "Reminders", "Status", "Announcement")
TELEGRAM_DEFAULT_MESSAGE_ROUTES = {
    "Warnings":     ["Clinician", "Relative"],
    "Reminders":    ["Relative", "Patient"],
    "Status":       ["Clinician", "Relative"],
    # Dashboard-link / tunnel notifications are announcements — the
    # Patient doesn't receive them (medicine/food/lifestyle only).
    "Announcement": ["Clinician", "Relative"],
}


def normalize_message_routes(raw):
    """Return a full {category: [roles]} matrix for any stored value.

    Missing categories fall back to defaults; unknown roles are dropped;
    an explicitly empty role list is preserved (only chats with no role
    set would receive).
    """
    matrix = {}
    for cat in TELEGRAM_MESSAGE_CATEGORIES:
        if isinstance(raw, dict) and isinstance(raw.get(cat), list):
            matrix[cat] = [r for r in raw[cat] if r in TELEGRAM_DEVICE_ROLES]
        else:
            matrix[cat] = list(TELEGRAM_DEFAULT_MESSAGE_ROUTES[cat])
    return matrix


def filter_chat_ids_by_category(chat_ids, roles, routes, category):
    """Drop chat IDs whose role disallows *category*.

    Pure filtering logic shared by the bot, the desktop app's
    dashboard-link notification, and startup.sh. Chats with NO role set
    receive everything (default-allow). *roles* is a dict keyed by
    str(chat_id); *routes* is a {category: [roles]} matrix.
    """
    allowed = routes.get(category, TELEGRAM_DEFAULT_MESSAGE_ROUTES.get(category, []))
    out = []
    for cid in chat_ids:
        role = roles.get(str(cid))  # roles dict is keyed by str(chat_id)
        if role is None or role in allowed:
            out.append(cid)
    return out


# ---------------------------------------------------------------------------
# Bluetooth Monitor (desktop receiver for the Pi's Pi-Health SPP stream)
# ---------------------------------------------------------------------------
BT_PI_ALIAS = "Pi-Health"                    # Bluetooth alias of the Pi
BT_PI_MAC = "98:FE:54:09:5F:90"              # default target (the Pi)
BT_RFCOMM_CHAN = 1                           # fixed channel — see bt_transmit.py
BT_RFCOMM_DEV = "/dev/rfcomm0"               # Linux fallback serial device
BT_CONNECT_RETRIES = 10                      # attempts per connect cycle
BT_RETRY_DELAY_S = 3                         # seconds between attempts
BT_RETRY_CYCLE_S = 30                        # seconds between auto-retry cycles
BT_HISTORY_MAX = 100                         # rolling table rows kept
BT_TAB_REFRESH_MS = 1000                     # UI refresh interval
BT_STALE_S = 10                              # payloads older than this are stale
BT_BRIDGE_TICK_MS = 1000                     # bridge publish cadence (Tk main thread)

# ---------------------------------------------------------------------------
# Colour mapping for NEWS2 scores (0, 1, 2, 3)
# ---------------------------------------------------------------------------
SCORE_COLORS = {
    0: {"ink": "#1E7A42", "bg": "#E8F6ED", "border": "#BFE6CC"},
    1: {"ink": "#7A5D00", "bg": "#FFF3CD", "border": "#FFE69C"},
    2: {"ink": "#B05A00", "bg": "#FFE5CC", "border": "#FFC078"},
    3: {"ink": "#B01E1E", "bg": "#FCEAEA", "border": "#F1C2C2"},
}
