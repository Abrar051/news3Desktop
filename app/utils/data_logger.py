"""SQLite database manager for NEWS2 readings and assessments.

Usage:
    db = Database("app/data/news2.db")
    db.setup()
    db.insert_reading(hr=72, spo2=98, ...)
    rows = db.query_readings(limit=50)
"""

import sqlite3
import os
import threading
from datetime import datetime, timezone, timedelta


CREATE_READINGS = """\
CREATE TABLE IF NOT EXISTS readings (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp         TEXT    NOT NULL,
    heart_rate        INTEGER,
    spo2              INTEGER,
    temperature_c     REAL,
    ambient_temp_c    REAL,
    pressure_hpa      REAL,
    humidity_rh       REAL,
    respiratory_rate  REAL,
    systolic_bp       INTEGER,
    air_or_oxygen     TEXT    DEFAULT 'air',
    rr_score          INTEGER,
    spo2_score        INTEGER,
    temp_score        INTEGER,
    hr_score          INTEGER,
    bp_score          INTEGER,
    acvpu_score       INTEGER,
    news2_total       INTEGER,
    acvpu_code        TEXT,
    acvpu_label       TEXT,
    clinical_risk     TEXT
);
"""

CREATE_IDX_READINGS = """\
CREATE INDEX IF NOT EXISTS idx_readings_timestamp
ON readings(timestamp);
"""

CREATE_ASSESSMENTS = """\
CREATE TABLE IF NOT EXISTS assessments (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp             TEXT    NOT NULL,
    patient               TEXT,
    assessor              TEXT,
    baseline_mental_state TEXT,
    acvpu                 TEXT    NOT NULL,
    score                 INTEGER NOT NULL,
    json_record           TEXT
);
"""

CREATE_IDX_ASSESSMENTS = """\
CREATE INDEX IF NOT EXISTS idx_assessments_timestamp
ON assessments(timestamp);
"""

CREATE_SENSOR_EVENTS = """\
CREATE TABLE IF NOT EXISTS sensor_events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp   TEXT    NOT NULL,
    sensor_name TEXT    NOT NULL,
    event_type  TEXT    NOT NULL,
    message     TEXT
);
"""

CREATE_SETTINGS = """\
CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT
);
"""

CREATE_PATIENT_PROFILE = """\
CREATE TABLE IF NOT EXISTS patient_profile (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp             TEXT    NOT NULL,
    -- Demographics
    age                   INTEGER,
    sex                   TEXT,
    -- Physical measurements
    height_cm             REAL,
    weight_kg             REAL,
    bmi                   REAL,
    waist_cm              REAL,
    -- Lipid panel (mmol/L)
    total_cholesterol     REAL,
    ldl_cholesterol       REAL,
    hdl_cholesterol       REAL,
    triglycerides         REAL,
    -- Blood glucose (mmol/L)
    fasting_glucose       REAL,
    hba1c                 REAL,
    -- Lifestyle
    smoking_status        TEXT,
    alcohol_consumption   TEXT,
    exercise_days_per_week INTEGER,
    -- Medical history (JSON array)
    medical_conditions    TEXT,
    -- Notes
    notes                 TEXT
);
"""

CREATE_FOOD_LOG = """\
CREATE TABLE IF NOT EXISTS food_log (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp        TEXT    NOT NULL,
    meal_date        TEXT    NOT NULL,
    meal_type        TEXT    NOT NULL,
    food_description TEXT,
    scheduled_time   TEXT,
    actual_time      TEXT,
    calories         INTEGER,
    notes            TEXT
);
"""

CREATE_IDX_FOOD_LOG = """\
CREATE INDEX IF NOT EXISTS idx_food_log_date
ON food_log(meal_date);
"""

CREATE_MEDICINE_LOG = """\
CREATE TABLE IF NOT EXISTS medicine_log (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp       TEXT    NOT NULL,
    medicine_date   TEXT    NOT NULL,
    medicine_name   TEXT    NOT NULL,
    dosage          TEXT,
    scheduled_time  TEXT    NOT NULL,
    actual_time     TEXT,
    status          TEXT    NOT NULL DEFAULT 'pending',
    notes           TEXT
);
"""

CREATE_IDX_MEDICINE_LOG = """\
CREATE INDEX IF NOT EXISTS idx_medicine_log_date
ON medicine_log(medicine_date);
"""

CREATE_PPG_FEATURES = """\
CREATE TABLE IF NOT EXISTS ppg_features (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp           TEXT    NOT NULL,
    window_start        TEXT    NOT NULL,
    window_duration_s   REAL    NOT NULL,
    -- Heart Rate (from PPG inter-beat intervals)
    hr_ppg_mean         REAL,
    hr_ppg_min          REAL,
    hr_ppg_max          REAL,
    -- HRV
    sdnn_mean           REAL,
    sdnn_min            REAL,
    sdnn_max            REAL,
    rmssd_mean          REAL,
    rmssd_min           REAL,
    rmssd_max           REAL,
    pnn50_mean          REAL,
    -- Perfusion Index
    pi_mean             REAL,
    pi_min              REAL,
    pi_max              REAL,
    pi_trend            TEXT,
    -- Waveform Morphology
    upstroke_ms_mean    REAL,
    upstroke_slope_mean REAL,
    notch_ratio_mean    REAL,
    -- Signal Quality
    quality_mean        REAL,
    quality_min         REAL,
    quality_max         REAL,
    motion_artifact_pct REAL,
    amplitude_cv_mean   REAL,
    -- PPG-derived Respiratory Rate
    ppg_rr_mean         REAL,
    ppg_rr_min          REAL,
    ppg_rr_max          REAL,
    -- Metadata
    poll_count          INTEGER,
    source              TEXT
);
"""

CREATE_IDX_PPG_FEATURES = """\
CREATE INDEX IF NOT EXISTS idx_ppg_features_timestamp
ON ppg_features(timestamp);
"""

CREATE_CLINICAL_EVENTS = """\
CREATE TABLE IF NOT EXISTS clinical_events (
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp               TEXT    NOT NULL,
    event_type              TEXT    NOT NULL,
    event_label             TEXT,
    notes                   TEXT,
    confidence              REAL    DEFAULT 1.0,
    recorded_by             TEXT,
    created_at              TEXT    NOT NULL,
    resolution              TEXT,
    -- Risk score snapshot at time of event
    risk_score_at_event     INTEGER,
    risk_band_at_event      TEXT,
    risk_drivers_at_event   TEXT
);
"""

CREATE_IDX_CLINICAL_EVENTS = """\
CREATE INDEX IF NOT EXISTS idx_clinical_events_timestamp
ON clinical_events(timestamp);
"""

CREATE_RISK_SCORES = """\
CREATE TABLE IF NOT EXISTS risk_scores (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp           TEXT    NOT NULL,
    score               INTEGER NOT NULL,
    risk_band           TEXT    NOT NULL,
    chronic_multiplier  REAL    NOT NULL DEFAULT 1.0,
    driver_summary      TEXT,
    news2_total         INTEGER,
    spo2_current        REAL,
    rmssd_current       REAL,
    pi_current          REAL,
    ppg_source          TEXT,
    disclaimer          TEXT    NOT NULL
);
"""

CREATE_IDX_RISK_SCORES = """\
CREATE INDEX IF NOT EXISTS idx_risk_scores_timestamp
ON risk_scores(timestamp);
"""


class Database:
    """Thread-safe SQLite database for NEWS2 monitoring data."""

    def __init__(self, db_path=None):
        if db_path is None:
            db_dir = os.path.join(os.path.dirname(__file__), "..", "data")
            os.makedirs(db_dir, exist_ok=True)
            db_path = os.path.join(db_dir, "news2.db")
        self.db_path = os.path.abspath(db_path)
        self._lock = threading.Lock()

    # ------------------------------------------------------------------
    # Setup
    # ------------------------------------------------------------------
    def setup(self):
        """Create tables and indexes if they don't exist."""
        with self._lock:
            conn = sqlite3.connect(self.db_path)
            try:
                conn.execute("PRAGMA journal_mode=WAL")
                conn.execute(CREATE_READINGS)
                conn.execute(CREATE_IDX_READINGS)
                conn.execute(CREATE_ASSESSMENTS)
                conn.execute(CREATE_IDX_ASSESSMENTS)
                conn.execute(CREATE_SENSOR_EVENTS)
                conn.execute(CREATE_SETTINGS)
                conn.execute(CREATE_PATIENT_PROFILE)
                conn.execute(CREATE_FOOD_LOG)
                conn.execute(CREATE_IDX_FOOD_LOG)
                conn.execute(CREATE_MEDICINE_LOG)
                conn.execute(CREATE_IDX_MEDICINE_LOG)
                conn.execute(CREATE_PPG_FEATURES)
                conn.execute(CREATE_IDX_PPG_FEATURES)
                conn.execute(CREATE_CLINICAL_EVENTS)
                conn.execute(CREATE_IDX_CLINICAL_EVENTS)
                conn.execute(CREATE_RISK_SCORES)
                conn.execute(CREATE_IDX_RISK_SCORES)
                # Migrate existing clinical_events table (add risk score columns
                # if they don't exist yet — safe to run on new or old DBs)
                for col_sql in [
                    "ALTER TABLE clinical_events ADD COLUMN risk_score_at_event INTEGER",
                    "ALTER TABLE clinical_events ADD COLUMN risk_band_at_event TEXT",
                    "ALTER TABLE clinical_events ADD COLUMN risk_drivers_at_event TEXT",
                ]:
                    try:
                        conn.execute(col_sql)
                    except sqlite3.OperationalError:
                        pass  # column already exists — skip
                conn.commit()
            finally:
                conn.close()

    # ------------------------------------------------------------------
    # Insert helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _now():
        return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")

    def insert_reading(self, **kwargs):
        """Insert a row into the readings table.

        Keyword arguments match the column names.  Missing keys → NULL.
        """
        columns = [
            "timestamp", "heart_rate", "spo2", "temperature_c", "ambient_temp_c",
            "pressure_hpa", "humidity_rh", "respiratory_rate",
            "systolic_bp", "air_or_oxygen",
            "rr_score", "spo2_score", "temp_score", "hr_score", "bp_score",
            "acvpu_score", "news2_total", "acvpu_code", "acvpu_label",
            "clinical_risk",
        ]
        kwargs.setdefault("timestamp", self._now())
        cols = [c for c in columns if c in kwargs]
        placeholders = ", ".join("?" for _ in cols)
        values = [kwargs[c] for c in cols]
        sql = f"INSERT INTO readings ({', '.join(cols)}) VALUES ({placeholders})"

        with self._lock:
            conn = sqlite3.connect(self.db_path)
            try:
                conn.execute(sql, values)
                conn.commit()
                return conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            finally:
                conn.close()

    def insert_assessment(self, **kwargs):
        """Insert a row into the assessments table."""
        columns = [
            "timestamp", "patient", "assessor", "baseline_mental_state",
            "acvpu", "score", "json_record",
        ]
        kwargs.setdefault("timestamp", self._now())
        cols = [c for c in columns if c in kwargs]
        placeholders = ", ".join("?" for _ in cols)
        values = [kwargs[c] for c in cols]
        sql = f"INSERT INTO assessments ({', '.join(cols)}) VALUES ({placeholders})"

        with self._lock:
            conn = sqlite3.connect(self.db_path)
            try:
                conn.execute(sql, values)
                conn.commit()
                return conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            finally:
                conn.close()

    def insert_sensor_event(self, sensor_name, event_type, message=None):
        """Log a sensor connect / disconnect / error event."""
        with self._lock:
            conn = sqlite3.connect(self.db_path)
            try:
                conn.execute(
                    "INSERT INTO sensor_events (timestamp, sensor_name, event_type, message) "
                    "VALUES (?, ?, ?, ?)",
                    (self._now(), sensor_name, event_type, message))
                conn.commit()
            finally:
                conn.close()

    def insert_patient_profile(self, **kwargs):
        """Insert a row into the patient_profile table.

        Keyword arguments match the column names.  Missing keys → NULL.
        """
        columns = [
            "timestamp", "age", "sex",
            "height_cm", "weight_kg", "bmi", "waist_cm",
            "total_cholesterol", "ldl_cholesterol", "hdl_cholesterol",
            "triglycerides",
            "fasting_glucose", "hba1c",
            "smoking_status", "alcohol_consumption", "exercise_days_per_week",
            "medical_conditions", "notes",
        ]
        kwargs.setdefault("timestamp", self._now())
        cols = [c for c in columns if c in kwargs]
        placeholders = ", ".join("?" for _ in cols)
        values = [kwargs[c] for c in cols]
        sql = f"INSERT INTO patient_profile ({', '.join(cols)}) VALUES ({placeholders})"

        with self._lock:
            conn = sqlite3.connect(self.db_path)
            try:
                conn.execute(sql, values)
                conn.commit()
                return conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            finally:
                conn.close()

    # ------------------------------------------------------------------
    # Query helpers
    # ------------------------------------------------------------------
    def query_readings(self, limit=100, offset=0, since=None, until=None):
        """Return rows from the readings table, newest first.

        Args:
            limit, offset: pagination
            since, until: ISO 8601 datetime strings for filtering
        """
        sql = "SELECT * FROM readings WHERE 1=1"
        params = []
        if since is not None:
            sql += " AND timestamp >= ?"
            params.append(since)
        if until is not None:
            sql += " AND timestamp <= ?"
            params.append(until)
        sql += " ORDER BY timestamp DESC LIMIT ? OFFSET ?"
        params.extend([limit, offset])

        with self._lock:
            conn = sqlite3.connect(self.db_path)
            conn.row_factory = sqlite3.Row
            try:
                rows = conn.execute(sql, params).fetchall()
                return [dict(r) for r in rows]
            finally:
                conn.close()

    def query_assessments(self, limit=100, offset=0):
        """Return assessment rows, newest first."""
        with self._lock:
            conn = sqlite3.connect(self.db_path)
            conn.row_factory = sqlite3.Row
            try:
                rows = conn.execute(
                    "SELECT * FROM assessments ORDER BY timestamp DESC LIMIT ? OFFSET ?",
                    (limit, offset)).fetchall()
                return [dict(r) for r in rows]
            finally:
                conn.close()

    def get_latest_patient_profile(self):
        """Return the most recent patient profile row, or None."""
        with self._lock:
            conn = sqlite3.connect(self.db_path)
            conn.row_factory = sqlite3.Row
            try:
                row = conn.execute(
                    "SELECT * FROM patient_profile ORDER BY id DESC LIMIT 1"
                ).fetchone()
                return dict(row) if row else None
            finally:
                conn.close()

    def get_all_patient_profiles(self, limit=50):
        """Return patient profile rows, newest first."""
        with self._lock:
            conn = sqlite3.connect(self.db_path)
            conn.row_factory = sqlite3.Row
            try:
                rows = conn.execute(
                    "SELECT * FROM patient_profile ORDER BY timestamp DESC LIMIT ?",
                    (limit,)).fetchall()
                return [dict(r) for r in rows]
            finally:
                conn.close()

    def get_patient_profile_by_id(self, profile_id):
        """Return a single patient profile row by primary key, or None."""
        with self._lock:
            conn = sqlite3.connect(self.db_path)
            conn.row_factory = sqlite3.Row
            try:
                row = conn.execute(
                    "SELECT * FROM patient_profile WHERE id = ?",
                    (profile_id,)).fetchone()
                return dict(row) if row else None
            finally:
                conn.close()

    # ------------------------------------------------------------------
    # Food Log CRUD
    # ------------------------------------------------------------------
    def insert_food_log(self, **kwargs):
        """Insert a row into the food_log table."""
        columns = [
            "timestamp", "meal_date", "meal_type", "food_description",
            "scheduled_time", "actual_time", "calories", "notes",
        ]
        kwargs.setdefault("timestamp", self._now())
        cols = [c for c in columns if c in kwargs]
        placeholders = ", ".join("?" for _ in cols)
        values = [kwargs[c] for c in cols]
        sql = f"INSERT INTO food_log ({', '.join(cols)}) VALUES ({placeholders})"

        with self._lock:
            conn = sqlite3.connect(self.db_path)
            try:
                conn.execute(sql, values)
                conn.commit()
                return conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            finally:
                conn.close()

    def query_food_log(self, limit=100, offset=0, since=None, until=None):
        """Return food_log rows, newest first."""
        sql = "SELECT * FROM food_log WHERE 1=1"
        params = []
        if since is not None:
            sql += " AND meal_date >= ?"
            params.append(since)
        if until is not None:
            sql += " AND meal_date <= ?"
            params.append(until)
        sql += " ORDER BY meal_date DESC, timestamp DESC LIMIT ? OFFSET ?"
        params.extend([limit, offset])

        with self._lock:
            conn = sqlite3.connect(self.db_path)
            conn.row_factory = sqlite3.Row
            try:
                rows = conn.execute(sql, params).fetchall()
                return [dict(r) for r in rows]
            finally:
                conn.close()

    def update_food_log(self, food_id, **kwargs):
        """Update fields of a food_log row by id."""
        if not kwargs:
            return
        sets = ", ".join(f"{k} = ?" for k in kwargs)
        values = list(kwargs.values()) + [food_id]
        with self._lock:
            conn = sqlite3.connect(self.db_path)
            try:
                conn.execute(f"UPDATE food_log SET {sets} WHERE id = ?", values)
                conn.commit()
            finally:
                conn.close()

    def delete_food_log(self, food_id):
        """Delete a single food_log row by id."""
        with self._lock:
            conn = sqlite3.connect(self.db_path)
            try:
                conn.execute("DELETE FROM food_log WHERE id = ?", (food_id,))
                conn.commit()
            finally:
                conn.close()

    # ------------------------------------------------------------------
    # Medicine Log CRUD
    # ------------------------------------------------------------------
    def insert_medicine_log(self, **kwargs):
        """Insert a row into the medicine_log table."""
        columns = [
            "timestamp", "medicine_date", "medicine_name", "dosage",
            "scheduled_time", "actual_time", "status", "notes",
        ]
        kwargs.setdefault("timestamp", self._now())
        cols = [c for c in columns if c in kwargs]
        placeholders = ", ".join("?" for _ in cols)
        values = [kwargs[c] for c in cols]
        sql = f"INSERT INTO medicine_log ({', '.join(cols)}) VALUES ({placeholders})"

        with self._lock:
            conn = sqlite3.connect(self.db_path)
            try:
                conn.execute(sql, values)
                conn.commit()
                return conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            finally:
                conn.close()

    def query_medicine_log(self, limit=100, offset=0, since=None, until=None):
        """Return medicine_log rows, newest first."""
        sql = "SELECT * FROM medicine_log WHERE 1=1"
        params = []
        if since is not None:
            sql += " AND medicine_date >= ?"
            params.append(since)
        if until is not None:
            sql += " AND medicine_date <= ?"
            params.append(until)
        sql += " ORDER BY medicine_date DESC, timestamp DESC LIMIT ? OFFSET ?"
        params.extend([limit, offset])

        with self._lock:
            conn = sqlite3.connect(self.db_path)
            conn.row_factory = sqlite3.Row
            try:
                rows = conn.execute(sql, params).fetchall()
                return [dict(r) for r in rows]
            finally:
                conn.close()

    def update_medicine_log(self, med_id, **kwargs):
        """Update fields of a medicine_log row by id."""
        if not kwargs:
            return
        sets = ", ".join(f"{k} = ?" for k in kwargs)
        values = list(kwargs.values()) + [med_id]
        with self._lock:
            conn = sqlite3.connect(self.db_path)
            try:
                conn.execute(f"UPDATE medicine_log SET {sets} WHERE id = ?", values)
                conn.commit()
            finally:
                conn.close()

    def delete_medicine_log(self, med_id):
        """Delete a single medicine_log row by id."""
        with self._lock:
            conn = sqlite3.connect(self.db_path)
            try:
                conn.execute("DELETE FROM medicine_log WHERE id = ?", (med_id,))
                conn.commit()
            finally:
                conn.close()

    def get_todays_medicine_stats(self):
        """Return adherence stats for today's medicine doses.

        Returns dict with taken, late, missed, pending counts and total.
        """
        from datetime import datetime, timezone
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        with self._lock:
            conn = sqlite3.connect(self.db_path)
            try:
                row = conn.execute(
                    "SELECT "
                    "  COUNT(*) AS total, "
                    "  SUM(CASE WHEN status = 'taken' THEN 1 ELSE 0 END) AS taken, "
                    "  SUM(CASE WHEN status = 'late' THEN 1 ELSE 0 END) AS late, "
                    "  SUM(CASE WHEN status = 'missed' THEN 1 ELSE 0 END) AS missed, "
                    "  SUM(CASE WHEN status = 'pending' THEN 1 ELSE 0 END) AS pending "
                    "FROM medicine_log WHERE medicine_date = ?",
                    (today,)
                ).fetchone()
                return {
                    "total": row[0] or 0,
                    "taken": row[1] or 0,
                    "late": row[2] or 0,
                    "missed": row[3] or 0,
                    "pending": row[4] or 0,
                }
            finally:
                conn.close()

    def count_readings(self, since=None, until=None):
        """Return the total number of reading rows."""
        sql = "SELECT COUNT(*) FROM readings WHERE 1=1"
        params = []
        if since is not None:
            sql += " AND timestamp >= ?"
            params.append(since)
        if until is not None:
            sql += " AND timestamp <= ?"
            params.append(until)
        with self._lock:
            conn = sqlite3.connect(self.db_path)
            try:
                return conn.execute(sql, params).fetchone()[0]
            finally:
                conn.close()

    # ------------------------------------------------------------------
    # Maintenance
    # ------------------------------------------------------------------
    def prune_old(self, retention_days=7):
        """Delete readings older than *retention_days*."""
        cutoff = (datetime.now(timezone.utc) - timedelta(days=retention_days))
        cutoff_str = cutoff.isoformat().replace("+00:00", "Z")
        with self._lock:
            conn = sqlite3.connect(self.db_path)
            try:
                conn.execute("DELETE FROM readings WHERE timestamp < ?", (cutoff_str,))
                conn.commit()
            finally:
                conn.close()

    def delete_reading(self, reading_id):
        """Delete a single reading by its primary key."""
        with self._lock:
            conn = sqlite3.connect(self.db_path)
            try:
                conn.execute("DELETE FROM readings WHERE id = ?", (reading_id,))
                conn.commit()
            finally:
                conn.close()

    def delete_readings(self, reading_ids):
        """Delete multiple readings by their primary keys."""
        if not reading_ids:
            return
        with self._lock:
            conn = sqlite3.connect(self.db_path)
            try:
                placeholders = ",".join("?" for _ in reading_ids)
                conn.execute(
                    f"DELETE FROM readings WHERE id IN ({placeholders})",
                    reading_ids)
                conn.commit()
            finally:
                conn.close()

    def clear_all(self):
        """Delete ALL rows from readings, assessments, and sensor_events."""
        with self._lock:
            conn = sqlite3.connect(self.db_path)
            try:
                conn.execute("DELETE FROM readings")
                conn.execute("DELETE FROM assessments")
                conn.execute("DELETE FROM sensor_events")
                conn.commit()
            finally:
                conn.close()

    # ------------------------------------------------------------------
    # PPG Features — aggregated PPG metrics (15-30 s windows)
    # ------------------------------------------------------------------
    def insert_ppg_features(self, **kwargs):
        """Insert an aggregated PPG feature row.

        Expected kwargs match the ppg_features column names.  Timestamp
        defaults to now if not provided.
        """
        columns = [
            "timestamp", "window_start", "window_duration_s",
            "hr_ppg_mean", "hr_ppg_min", "hr_ppg_max",
            "sdnn_mean", "sdnn_min", "sdnn_max",
            "rmssd_mean", "rmssd_min", "rmssd_max",
            "pnn50_mean",
            "pi_mean", "pi_min", "pi_max", "pi_trend",
            "upstroke_ms_mean", "upstroke_slope_mean", "notch_ratio_mean",
            "quality_mean", "quality_min", "quality_max",
            "motion_artifact_pct", "amplitude_cv_mean",
            "ppg_rr_mean", "ppg_rr_min", "ppg_rr_max",
            "poll_count", "source",
        ]
        kwargs.setdefault("timestamp", self._now())
        cols = [c for c in columns if c in kwargs]
        placeholders = ", ".join("?" for _ in cols)
        values = [kwargs[c] for c in cols]
        sql = f"INSERT INTO ppg_features ({', '.join(cols)}) VALUES ({placeholders})"

        with self._lock:
            conn = sqlite3.connect(self.db_path)
            try:
                conn.execute(sql, values)
                conn.commit()
                return conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            finally:
                conn.close()

    def query_ppg_features(self, limit=500, offset=0, since=None, until=None):
        """Return ppg_features rows, newest first."""
        sql = "SELECT * FROM ppg_features WHERE 1=1"
        params = []
        if since is not None:
            sql += " AND timestamp >= ?"
            params.append(since)
        if until is not None:
            sql += " AND timestamp <= ?"
            params.append(until)
        sql += " ORDER BY timestamp DESC LIMIT ? OFFSET ?"
        params.extend([limit, offset])

        with self._lock:
            conn = sqlite3.connect(self.db_path)
            conn.row_factory = sqlite3.Row
            try:
                rows = conn.execute(sql, params).fetchall()
                return [dict(r) for r in rows]
            finally:
                conn.close()

    # ------------------------------------------------------------------
    # Clinical Events — manual incident/deterioration log
    # ------------------------------------------------------------------
    def insert_clinical_event(self, **kwargs):
        """Insert a clinical event row.

        Expected kwargs: timestamp, event_type, event_label, notes,
        confidence, recorded_by, resolution, risk_score_at_event,
        risk_band_at_event, risk_drivers_at_event.
        created_at defaults to now.
        """
        columns = [
            "timestamp", "event_type", "event_label", "notes",
            "confidence", "recorded_by", "created_at", "resolution",
            "risk_score_at_event", "risk_band_at_event",
            "risk_drivers_at_event",
        ]
        kwargs.setdefault("created_at", self._now())
        cols = [c for c in columns if c in kwargs]
        placeholders = ", ".join("?" for _ in cols)
        values = [kwargs[c] for c in cols]
        sql = f"INSERT INTO clinical_events ({', '.join(cols)}) VALUES ({placeholders})"

        with self._lock:
            conn = sqlite3.connect(self.db_path)
            try:
                conn.execute(sql, values)
                conn.commit()
                return conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            finally:
                conn.close()

    def query_clinical_events(self, limit=100, offset=0, since=None, until=None):
        """Return clinical_events rows, newest first."""
        sql = "SELECT * FROM clinical_events WHERE 1=1"
        params = []
        if since is not None:
            sql += " AND timestamp >= ?"
            params.append(since)
        if until is not None:
            sql += " AND timestamp <= ?"
            params.append(until)
        sql += " ORDER BY timestamp DESC LIMIT ? OFFSET ?"
        params.extend([limit, offset])

        with self._lock:
            conn = sqlite3.connect(self.db_path)
            conn.row_factory = sqlite3.Row
            try:
                rows = conn.execute(sql, params).fetchall()
                return [dict(r) for r in rows]
            finally:
                conn.close()

    def delete_clinical_event(self, event_id):
        """Delete a clinical event by id."""
        with self._lock:
            conn = sqlite3.connect(self.db_path)
            try:
                conn.execute("DELETE FROM clinical_events WHERE id = ?", (event_id,))
                conn.commit()
            finally:
                conn.close()

    # ------------------------------------------------------------------
    # Risk Scores — persisted deterioration risk assessments
    # ------------------------------------------------------------------
    def insert_risk_score(self, **kwargs):
        """Insert a deterioration risk score row.

        Expected kwargs: timestamp, score, risk_band, chronic_multiplier,
        driver_summary, news2_total, spo2_current, rmssd_current, pi_current,
        ppg_source, disclaimer.
        """
        columns = [
            "timestamp", "score", "risk_band", "chronic_multiplier",
            "driver_summary", "news2_total", "spo2_current",
            "rmssd_current", "pi_current", "ppg_source", "disclaimer",
        ]
        kwargs.setdefault("timestamp", self._now())
        cols = [c for c in columns if c in kwargs]
        placeholders = ", ".join("?" for _ in cols)
        values = [kwargs[c] for c in cols]
        sql = f"INSERT INTO risk_scores ({', '.join(cols)}) VALUES ({placeholders})"

        with self._lock:
            conn = sqlite3.connect(self.db_path)
            try:
                conn.execute(sql, values)
                conn.commit()
                return conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            finally:
                conn.close()

    def query_risk_scores(self, limit=100, offset=0, since=None, until=None):
        """Return risk_scores rows, newest first."""
        sql = "SELECT * FROM risk_scores WHERE 1=1"
        params = []
        if since is not None:
            sql += " AND timestamp >= ?"
            params.append(since)
        if until is not None:
            sql += " AND timestamp <= ?"
            params.append(until)
        sql += " ORDER BY timestamp DESC LIMIT ? OFFSET ?"
        params.extend([limit, offset])

        with self._lock:
            conn = sqlite3.connect(self.db_path)
            conn.row_factory = sqlite3.Row
            try:
                rows = conn.execute(sql, params).fetchall()
                return [dict(r) for r in rows]
            finally:
                conn.close()

    # ------------------------------------------------------------------
    # Settings (key-value store)
    # ------------------------------------------------------------------
    def get_setting(self, key):
        """Return the value for a setting key, or None."""
        with self._lock:
            conn = sqlite3.connect(self.db_path)
            try:
                row = conn.execute(
                    "SELECT value FROM settings WHERE key = ?", (key,)
                ).fetchone()
                return row[0] if row else None
            finally:
                conn.close()

    def set_setting(self, key, value):
        """Insert or update a setting."""
        with self._lock:
            conn = sqlite3.connect(self.db_path)
            try:
                conn.execute(
                    "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                    (key, value))
                conn.commit()
            finally:
                conn.close()

    def delete_setting(self, key):
        """Remove a setting."""
        with self._lock:
            conn = sqlite3.connect(self.db_path)
            try:
                conn.execute("DELETE FROM settings WHERE key = ?", (key,))
                conn.commit()
            finally:
                conn.close()
