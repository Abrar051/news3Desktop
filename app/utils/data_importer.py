"""Data Importer — CSV-to-Database bulk loader.

Standalone module for uploading synthetic (or real) CSV data into the
NEWS2+ SQLite database.  Works independently of the main Tkinter app —
just needs a path to the database file.

Usage (CLI):
    python3 import_data.py readings.csv --table readings
    python3 import_data.py ppg.csv --table ppg_features
    python3 import_data.py profile.csv --table patient_profile
    python3 import_data.py events.csv --table clinical_events
    python3 import_data.py risks.csv --table risk_scores
    python3 import_data.py food.csv --table food_log
    python3 import_data.py meds.csv --table medicine_log
    python3 import_data.py all_data.csv --auto  # auto-detect table from columns

The CSV column names must match the database column names (same as the
export format).  Extra columns are ignored; missing columns get NULL.
"""

import csv
import os
import sys
from datetime import datetime, timezone

# Ensure project root on path for app imports
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)


# ---------------------------------------------------------------------------
# Table schemas — maps table name → (known columns, insert method name)
# ---------------------------------------------------------------------------

TABLE_SCHEMAS = {
    "readings": {
        "columns": [
            "timestamp", "heart_rate", "spo2", "temperature_c", "ambient_temp_c",
            "pressure_hpa", "humidity_rh", "respiratory_rate",
            "systolic_bp", "air_or_oxygen",
            "rr_score", "spo2_score", "temp_score", "hr_score", "bp_score",
            "acvpu_score", "news2_total", "acvpu_code", "acvpu_label", "clinical_risk",
        ],
        "method": "insert_reading",
    },
    "ppg_features": {
        "columns": [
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
        ],
        "method": "insert_ppg_features",
    },
    "patient_profile": {
        "columns": [
            "timestamp", "age", "sex",
            "height_cm", "weight_kg", "bmi", "waist_cm",
            "total_cholesterol", "ldl_cholesterol", "hdl_cholesterol", "triglycerides",
            "fasting_glucose", "hba1c",
            "smoking_status", "alcohol_consumption", "exercise_days_per_week",
            "medical_conditions", "notes",
        ],
        "method": "insert_patient_profile",
    },
    "clinical_events": {
        "columns": [
            "timestamp", "event_type", "event_label", "notes",
            "confidence", "recorded_by", "created_at", "resolution",
            "risk_score_at_event", "risk_band_at_event", "risk_drivers_at_event",
        ],
        "method": "insert_clinical_event",
    },
    "risk_scores": {
        "columns": [
            "timestamp", "score", "risk_band", "chronic_multiplier",
            "driver_summary", "news2_total", "spo2_current",
            "rmssd_current", "pi_current", "ppg_source", "disclaimer",
        ],
        "method": "insert_risk_score",
    },
    "food_log": {
        "columns": [
            "timestamp", "meal_date", "meal_type", "food_description",
            "scheduled_time", "actual_time", "calories", "notes",
        ],
        "method": "insert_food_log",
    },
    "medicine_log": {
        "columns": [
            "timestamp", "medicine_date", "medicine_name", "dosage",
            "scheduled_time", "actual_time", "status", "notes",
        ],
        "method": "insert_medicine_log",
    },
    "assessments": {
        "columns": [
            "timestamp", "patient", "assessor", "baseline_mental_state",
            "acvpu", "score", "json_record",
        ],
        "method": "insert_assessment",
    },
}


# ---------------------------------------------------------------------------
# Auto-detection — which table does this CSV belong to?
# ---------------------------------------------------------------------------

def detect_table(csv_columns):
    """Return the table name whose known columns best match *csv_columns*.

    Score = number of CSV columns that match known columns for a table.
    Returns (table_name, match_count) or (None, 0) if no good match.
    """
    csv_set = set(csv_columns)
    best_table = None
    best_score = 0

    for table_name, schema in TABLE_SCHEMAS.items():
        known_set = set(schema["columns"])
        score = len(csv_set & known_set)
        if score > best_score:
            best_score = score
            best_table = table_name

    # Require at least 3 matching columns to be confident
    if best_score >= 3:
        return best_table, best_score
    return None, 0


# ---------------------------------------------------------------------------
# Type conversion helpers
# ---------------------------------------------------------------------------

def _convert_value(value, column_name):
    """Convert a string CSV value to the appropriate Python type.

    Heuristic based on column name patterns.
    """
    if value is None or value.strip() == "":
        return None

    value = value.strip()

    # Integer columns
    int_patterns = ["heart_rate", "spo2", "systolic_bp", "rr_score", "spo2_score",
                    "temp_score", "hr_score", "bp_score", "acvpu_score",
                    "news2_total", "score", "age", "calories", "poll_count",
                    "exercise_days_per_week", "risk_score_at_event"]
    if column_name in int_patterns:
        try:
            return int(float(value))
        except (ValueError, TypeError):
            return None

    # Float columns
    float_patterns = ["temperature_c", "ambient_temp_c", "pressure_hpa",
                      "humidity_rh", "respiratory_rate",
                      "hr_ppg_mean", "hr_ppg_min", "hr_ppg_max",
                      "sdnn_mean", "sdnn_min", "sdnn_max",
                      "rmssd_mean", "rmssd_min", "rmssd_max",
                      "pnn50_mean",
                      "pi_mean", "pi_min", "pi_max",
                      "upstroke_ms_mean", "upstroke_slope_mean", "notch_ratio_mean",
                      "quality_mean", "quality_min", "quality_max",
                      "motion_artifact_pct", "amplitude_cv_mean",
                      "ppg_rr_mean", "ppg_rr_min", "ppg_rr_max",
                      "chronic_multiplier",
                      "spo2_current", "rmssd_current", "pi_current",
                      "height_cm", "weight_kg", "bmi", "waist_cm",
                      "total_cholesterol", "ldl_cholesterol", "hdl_cholesterol",
                      "triglycerides", "fasting_glucose", "hba1c",
                      "window_duration_s", "confidence",
                      ]
    if column_name in float_patterns:
        try:
            return float(value)
        except (ValueError, TypeError):
            return None

    # Everything else stays as string
    return value


# ---------------------------------------------------------------------------
# Main import function
# ---------------------------------------------------------------------------

def import_csv(db, csv_path, table_name=None, auto_detect=True,
               skip_existing_ids=True):
    """Import a CSV file into the database.

    Args:
        db: Database instance (app.utils.data_logger.Database).
        csv_path: Path to the CSV file.
        table_name: Target table name.  If None, auto-detect from columns.
        auto_detect: If True and table_name is None, detect the table.
        skip_existing_ids: If True, strip the 'id' column (DB auto-increments).

    Returns:
        dict with keys: table, rows_read, rows_inserted, errors, skipped_ids
    """
    if not os.path.exists(csv_path):
        return {"error": f"File not found: {csv_path}"}

    result = {"table": None, "rows_read": 0, "rows_inserted": 0,
              "errors": [], "skipped_ids": 0}

    with open(csv_path, "r", newline="", encoding="utf-8") as f:
        # Sniff delimiter
        sample = f.read(8192)
        f.seek(0)
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
        except csv.Error:
            dialect = csv.excel  # default to comma

        reader = csv.DictReader(f, dialect=dialect)
        if reader.fieldnames is None:
            return {"error": "CSV has no header row"}

        csv_columns = [c.strip() for c in reader.fieldnames]

        # --- Determine target table ---
        if table_name:
            if table_name not in TABLE_SCHEMAS:
                return {"error": f"Unknown table '{table_name}'. "
                        f"Known tables: {', '.join(TABLE_SCHEMAS.keys())}"}
            result["table"] = table_name
        elif auto_detect:
            detected, score = detect_table(csv_columns)
            if detected is None:
                sample_cols = ", ".join(csv_columns[:10])
                return {"error": (
                    "Could not auto-detect table from columns: "
                    f"{sample_cols}...  Use --table to specify.")}
            result["table"] = detected
            print(f"Auto-detected table: {detected} ({score}/{len(csv_columns)} "
                  f"columns matched)")
        else:
            return {"error": "No table specified. Use --table or --auto."}

        schema = TABLE_SCHEMAS[result["table"]]
        known_columns = schema["columns"]
        method_name = schema["method"]
        insert_fn = getattr(db, method_name, None)
        if insert_fn is None:
            return {"error": f"DB method '{method_name}' not found"}

        # --- Process rows ---
        for row in reader:
            result["rows_read"] += 1

            # Strip whitespace from keys
            row = {k.strip(): v for k, v in row.items()}

            # Skip id column (DB auto-increments)
            if skip_existing_ids and "id" in row:
                del row["id"]
                result["skipped_ids"] += 1

            # Build kwargs for the insert method — only include known columns
            kwargs = {}
            for col in known_columns:
                if col in row:
                    val = _convert_value(row[col], col)
                    if val is not None or row[col].strip() == "":
                        kwargs[col] = val
                    else:
                        kwargs[col] = val  # non-empty string stays as-is

            # Add timestamp if missing
            if "timestamp" in known_columns and "timestamp" not in kwargs:
                kwargs["timestamp"] = datetime.now(timezone.utc).isoformat()\
                    .replace("+00:00", "Z")

            try:
                insert_fn(**kwargs)
                result["rows_inserted"] += 1
            except Exception as e:
                result["errors"].append(f"Row {result['rows_read']}: {e}")

    return result


# ---------------------------------------------------------------------------
# Direct test data generator (no CSV files needed)
# ---------------------------------------------------------------------------

def generate_test_data(db, num_readings=150):
    """Generate and insert synthetic data directly into the database.

    Useful for quick testing of the Telegram AI agent, risk score, and
    all dashboard tabs without needing CSV files.

    Args:
        db: Database instance.
        num_readings: Number of synthetic readings rows to generate.

    Returns:
        dict with keys: total_rows, tables, errors
    """
    import random as _random
    rng = _random.Random(42)
    now = datetime.now(timezone.utc)
    today = now.strftime("%Y-%m-%d")

    inserted = {}
    errors = []

    # --- Readings ---
    for i in range(num_readings):
        t = now - timedelta(seconds=(num_readings - i) * 120)
        hr = rng.randint(65, 85)
        spo2 = rng.randint(94, 99)
        temp_c = round(rng.uniform(36.0, 37.8), 2)
        rr = round(rng.uniform(12, 18), 1)
        sbp = rng.randint(110, 135)

        # Compute NEWS2 sub-scores
        if rr <= 8: rr_s = 3
        elif rr <= 11: rr_s = 1
        elif rr <= 20: rr_s = 0
        elif rr <= 24: rr_s = 2
        else: rr_s = 3
        if spo2 <= 91: spo2_s = 3
        elif spo2 <= 93: spo2_s = 2
        elif spo2 <= 95: spo2_s = 1
        else: spo2_s = 0
        if temp_c <= 35.0: temp_s = 3
        elif temp_c <= 36.0: temp_s = 1
        elif temp_c <= 38.0: temp_s = 0
        elif temp_c <= 39.0: temp_s = 1
        else: temp_s = 2
        if hr <= 40: hr_s = 3
        elif hr <= 50: hr_s = 1
        elif hr <= 90: hr_s = 0
        elif hr <= 110: hr_s = 1
        elif hr <= 130: hr_s = 2
        else: hr_s = 3
        if sbp <= 90: bp_s = 3
        elif sbp <= 100: bp_s = 2
        elif sbp <= 110: bp_s = 1
        elif sbp <= 219: bp_s = 0
        else: bp_s = 3
        total = rr_s + spo2_s + temp_s + hr_s + bp_s + 0  # ACVPU=0 (alert)
        risk = "Low" if total <= 4 else ("Medium" if total <= 6 else "High")

        # Occasionally spike
        if i > num_readings - 15 and rng.random() < 0.3:
            hr += rng.randint(20, 40)
            spo2 -= rng.randint(3, 6)
            rr += rng.uniform(4, 8)
            total = min(15, total + rng.randint(2, 5))
            risk = "Medium" if total <= 6 else "High"

        try:
            db.insert_reading(
                timestamp=t.isoformat().replace("+00:00", "Z"),
                heart_rate=hr, spo2=spo2, temperature_c=temp_c,
                ambient_temp_c=round(rng.uniform(20, 24), 2),
                pressure_hpa=round(rng.uniform(1005, 1020), 2),
                humidity_rh=round(rng.uniform(45, 65), 2),
                respiratory_rate=rr, systolic_bp=sbp, air_or_oxygen="air",
                rr_score=rr_s, spo2_score=spo2_s, temp_score=temp_s,
                hr_score=hr_s, bp_score=bp_s, acvpu_score=0,
                news2_total=total, acvpu_code="A", acvpu_label="Alert",
                clinical_risk=risk,
            )
        except Exception as e:
            errors.append(f"readings row {i}: {e}")
    inserted["readings"] = num_readings

    # --- PPG Features ---
    ppg_count = num_readings // 2
    for i in range(ppg_count):
        t = now - timedelta(seconds=(ppg_count - i) * 20)
        pi = round(rng.uniform(0.5, 2.5), 2)
        rmssd = round(rng.uniform(15, 40), 1)
        sdnn = round(rng.uniform(35, 60), 1)
        qual = round(rng.uniform(65, 95), 1)
        if i > ppg_count * 0.7:
            pi -= 0.3; rmssd -= 5; qual -= 10
        try:
            db.insert_ppg_features(
                timestamp=t.isoformat().replace("+00:00", "Z"),
                window_start=(t - timedelta(seconds=20)).isoformat().replace("+00:00", "Z"),
                window_duration_s=20.0,
                hr_ppg_mean=round(rng.uniform(68, 82), 1),
                hr_ppg_min=round(rng.uniform(60, 72), 1),
                hr_ppg_max=round(rng.uniform(78, 95), 1),
                sdnn_mean=sdnn,
                sdnn_min=round(sdnn - rng.uniform(5, 10), 1),
                sdnn_max=round(sdnn + rng.uniform(5, 15), 1),
                rmssd_mean=rmssd,
                rmssd_min=round(rmssd - rng.uniform(3, 8), 1),
                rmssd_max=round(rmssd + rng.uniform(3, 10), 1),
                pnn50_mean=round(rng.uniform(5, 25), 1),
                pi_mean=pi, pi_min=round(pi - 0.2, 2),
                pi_max=round(pi + 0.3, 2),
                pi_trend="falling" if i > ppg_count * 0.7 else (
                    "rising" if rng.random() < 0.2 else "stable"),
                upstroke_ms_mean=round(rng.uniform(120, 200), 1),
                upstroke_slope_mean=round(rng.uniform(0.02, 0.06), 3),
                notch_ratio_mean=round(rng.uniform(0.3, 0.7), 2),
                quality_mean=qual,
                quality_min=round(qual - rng.uniform(10, 20), 1),
                quality_max=min(100, round(qual + rng.uniform(0, 5), 1)),
                motion_artifact_pct=round(rng.uniform(0, 0.15), 2),
                amplitude_cv_mean=round(rng.uniform(0.05, 0.2), 3),
                ppg_rr_mean=round(rng.uniform(10, 18), 1),
                ppg_rr_min=round(rng.uniform(8, 14), 1),
                ppg_rr_max=round(rng.uniform(14, 22), 1),
                poll_count=rng.randint(18, 22), source="agent",
            )
        except Exception as e:
            errors.append(f"ppg_features row {i}: {e}")
    inserted["ppg_features"] = ppg_count

    # --- Patient Profile ---
    try:
        db.insert_patient_profile(
            timestamp=now.isoformat().replace("+00:00", "Z"),
            age=67, sex="Male", height_cm=175, weight_kg=88, bmi=28.7,
            waist_cm=102, total_cholesterol=5.8, ldl_cholesterol=3.4,
            hdl_cholesterol=1.1, triglycerides=2.3,
            fasting_glucose=6.8, hba1c=7.2,
            smoking_status="former", alcohol_consumption="moderate",
            exercise_days_per_week=2,
            medical_conditions='["Hypertension","Diabetes (Type 2)","Obesity"]',
            notes="Synthetic profile for testing.")
        inserted["patient_profile"] = 1
    except Exception as e:
        errors.append(f"patient_profile: {e}")

    # --- Clinical Events ---
    events_data = [
        ("auto_flag", "Sustained elevated risk: 3 readings >=50", 0.65, "telegram_bot"),
        ("auto_flag", "Combined autonomic stress + SpO2 decline", 0.75, "ai_agent"),
        ("manual_flag", "Patient reported dizziness", 0.90, "nurse_abrar"),
        ("auto_flag", "NEWS2 escalation: 7", 0.80, "telegram_bot"),
        ("rapid_response_called", "RRT activated due to SpO2 drop", 1.0, "clinician"),
        ("auto_flag", "High deterioration risk: 78/100", 0.85, "ai_agent"),
    ]
    for i, (etype, label, conf, by) in enumerate(events_data):
        t = now - timedelta(hours=len(events_data) - i)
        try:
            db.insert_clinical_event(
                timestamp=t.isoformat().replace("+00:00", "Z"),
                event_type=etype, event_label=label,
                notes=f"Auto-generated event #{i+1}", confidence=conf,
                recorded_by=by,
                created_at=t.isoformat().replace("+00:00", "Z"),
                risk_score_at_event=rng.randint(45, 85),
                risk_band_at_event="moderate" if i < 3 else "high",
                risk_drivers_at_event="NEWS2 trend rising | RMSSD dropping",
            )
        except Exception as e:
            errors.append(f"clinical_events row {i}: {e}")
    inserted["clinical_events"] = len(events_data)

    # --- Risk Scores ---
    risk_count = 30
    base_score = 40
    for i in range(risk_count):
        t = now - timedelta(minutes=(risk_count - i) * 7)
        score = base_score + rng.randint(-10, 15)
        if i > risk_count * 0.7:
            score += 15
        score = max(5, min(95, score))
        band = ("low" if score <= 25 else "moderate" if score <= 50
                else "elevated" if score <= 75 else "high")
        try:
            db.insert_risk_score(
                timestamp=t.isoformat().replace("+00:00", "Z"),
                score=score, risk_band=band, chronic_multiplier=1.15,
                driver_summary="RMSSD dropped | NEWS2 rising | PI falling",
                news2_total=rng.randint(2, 7),
                spo2_current=round(rng.uniform(92, 99), 1),
                rmssd_current=round(rng.uniform(15, 35), 1),
                pi_current=round(rng.uniform(0.5, 2.0), 2),
                ppg_source="agent",
                disclaimer="EXPLORATORY — not a clinical diagnostic tool.",
            )
        except Exception as e:
            errors.append(f"risk_scores row {i}: {e}")
    inserted["risk_scores"] = risk_count

    # --- Food Log ---
    food_data = [
        ("Breakfast", "Oatmeal with banana", 350, "08:15", "08:00"),
        ("Lunch", "Grilled chicken salad", 520, "12:45", "12:30"),
        ("Snack", "Greek yogurt", 180, "15:30", "15:30"),
        ("Dinner", "Baked salmon, quinoa, broccoli", 620, "18:20", "18:00"),
    ]
    for i, (meal_type, desc, cal, actual, sched) in enumerate(food_data):
        try:
            db.insert_food_log(
                timestamp=now.isoformat().replace("+00:00", "Z"),
                meal_date=today, meal_type=meal_type,
                food_description=desc, scheduled_time=sched,
                actual_time=actual, calories=cal, notes="",
            )
        except Exception as e:
            errors.append(f"food_log row {i}: {e}")
    inserted["food_log"] = len(food_data)

    # --- Medicine Log ---
    med_data = [
        ("Metformin", "500mg", "08:00", "08:05", "taken"),
        ("Lisinopril", "10mg", "08:00", "08:02", "taken"),
        ("Atorvastatin", "20mg", "20:00", "20:15", "late"),
        ("Metformin", "500mg", "20:00", None, "missed"),
        ("Aspirin", "75mg", "08:00", "08:03", "taken"),
    ]
    for i, (name, dosage, sched, actual, status) in enumerate(med_data):
        try:
            db.insert_medicine_log(
                timestamp=now.isoformat().replace("+00:00", "Z"),
                medicine_date=today, medicine_name=name, dosage=dosage,
                scheduled_time=sched, actual_time=actual,
                status=status,
                notes="Auto-generated" if status != "taken" else "",
            )
        except Exception as e:
            errors.append(f"medicine_log row {i}: {e}")
    inserted["medicine_log"] = len(med_data)

    total = sum(inserted.values())
    return {
        "total_rows": total,
        "tables": len(inserted),
        "inserted": inserted,
        "errors": errors,
    }


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

def main():
    """Command-line entry point for the data importer."""
    import argparse

    parser = argparse.ArgumentParser(
        description="Import CSV data into the NEWS2+ database.")
    parser.add_argument("csv_file", help="Path to the CSV file to import")
    parser.add_argument("--table", "-t", default=None,
                        help="Target table name (readings, ppg_features, "
                             "patient_profile, clinical_events, risk_scores, "
                             "food_log, medicine_log, assessments)")
    parser.add_argument("--auto", "-a", action="store_true", default=True,
                        help="Auto-detect table from CSV columns (default)")
    parser.add_argument("--no-auto", action="store_false", dest="auto",
                        help="Disable auto-detection")
    parser.add_argument("--db-path", "-d", default=None,
                        help="Path to SQLite database (default: app/data/news2.db)")
    parser.add_argument("--keep-ids", action="store_true", default=False,
                        help="Keep 'id' column from CSV (default: strip it)")

    args = parser.parse_args()

    # Late import to keep --help fast
    from app.utils.data_logger import Database

    db = Database(args.db_path)
    db.setup()

    result = import_csv(
        db, args.csv_file,
        table_name=args.table,
        auto_detect=args.auto,
        skip_existing_ids=not args.keep_ids,
    )

    if "error" in result:
        print(f"ERROR: {result['error']}")
        sys.exit(1)

    print(f"\n{'='*50}")
    print(f"Table:        {result['table']}")
    print(f"Rows read:    {result['rows_read']}")
    print(f"Rows inserted:{result['rows_inserted']}")
    if result["skipped_ids"]:
        print(f"ID cols dropped: {result['skipped_ids']}")
    if result["errors"]:
        print(f"Errors:       {len(result['errors'])}")
        for err in result["errors"][:10]:
            print(f"  • {err}")
        if len(result["errors"]) > 10:
            print(f"  … and {len(result['errors']) - 10} more")
    print(f"{'='*50}")


if __name__ == "__main__":
    main()
