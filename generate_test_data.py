#!/usr/bin/env python3
"""Generate synthetic CSV files for all NEWS2+ database tables.

Run this to create a complete set of synthetic test data that exercises
the Telegram AI agent, deterioration risk score, and all UI tabs.

Usage:
    python3 generate_test_data.py           # writes CSVs to /tmp/news2_test/
    python3 generate_test_data.py --out ./my_test_data/
    python3 generate_test_data.py --rows 500  # default: 200 readings

Then import with:
    python3 import_data.py /tmp/news2_test/readings.csv --table readings
    python3 import_data.py /tmp/news2_test/ppg_features.csv --table ppg_features
    ...etc...
"""

import csv
import os
import sys
import argparse
import random
from datetime import datetime, timezone, timedelta


def generate_readings(rows=200):
    """Generate realistic synthetic NEWS2 readings over the last 24 hours."""
    now = datetime.now(timezone.utc)
    data = []
    rng = random.Random(42)

    for i in range(rows):
        t = now - timedelta(seconds=(rows - i) * 120)  # ~2 min intervals
        hr = rng.randint(65, 85)
        spo2 = rng.randint(94, 99)
        temp_c = round(rng.uniform(36.0, 37.8), 2)
        rr = round(rng.uniform(12, 18), 1)
        sbp = rng.randint(110, 135)
        air_o2 = "air"

        # Compute realistic NEWS2 sub-scores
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

        acvpu_s = 0  # alert
        total = rr_s + spo2_s + temp_s + hr_s + bp_s + acvpu_s

        if total <= 4: risk = "Low"
        elif total <= 6: risk = "Medium"
        else: risk = "High"

        # Occasionally spike NEWS2 for realism
        if i > rows - 10 and rng.random() < 0.3:
            hr += rng.randint(20, 40)
            spo2 -= rng.randint(3, 6)
            rr += rng.uniform(4, 8)
            total = min(15, total + rng.randint(2, 5))
            risk = "Medium" if total <= 6 else "High"

        data.append({
            "timestamp": t.isoformat().replace("+00:00", "Z"),
            "heart_rate": hr,
            "spo2": spo2,
            "temperature_c": temp_c,
            "ambient_temp_c": round(rng.uniform(20, 24), 2),
            "pressure_hpa": round(rng.uniform(1005, 1020), 2),
            "humidity_rh": round(rng.uniform(45, 65), 2),
            "respiratory_rate": rr,
            "systolic_bp": sbp,
            "air_or_oxygen": air_o2,
            "rr_score": rr_s,
            "spo2_score": spo2_s,
            "temp_score": temp_s,
            "hr_score": hr_s,
            "bp_score": bp_s,
            "acvpu_score": acvpu_s,
            "news2_total": total,
            "acvpu_code": "A",
            "acvpu_label": "Alert",
            "clinical_risk": risk,
        })
    return data


def generate_ppg_features(rows=100):
    """Generate synthetic PPG feature windows (20s each)."""
    now = datetime.now(timezone.utc)
    data = []
    rng = random.Random(99)

    for i in range(rows):
        t = now - timedelta(seconds=(rows - i) * 20)
        pi = round(rng.uniform(0.5, 2.5), 2)
        rmssd = round(rng.uniform(15, 40), 1)
        sdnn = round(rng.uniform(35, 60), 1)
        qual = round(rng.uniform(65, 95), 1)

        # Trend: things get worse toward the end
        if i > rows * 0.7:
            pi -= 0.3
            rmssd -= 5
            qual -= 10

        data.append({
            "timestamp": t.isoformat().replace("+00:00", "Z"),
            "window_start": (t - timedelta(seconds=20)).isoformat().replace("+00:00", "Z"),
            "window_duration_s": 20.0,
            "hr_ppg_mean": round(rng.uniform(68, 82), 1),
            "hr_ppg_min": round(rng.uniform(60, 72), 1),
            "hr_ppg_max": round(rng.uniform(78, 95), 1),
            "sdnn_mean": sdnn,
            "sdnn_min": round(sdnn - rng.uniform(5, 10), 1),
            "sdnn_max": round(sdnn + rng.uniform(5, 15), 1),
            "rmssd_mean": rmssd,
            "rmssd_min": round(rmssd - rng.uniform(3, 8), 1),
            "rmssd_max": round(rmssd + rng.uniform(3, 10), 1),
            "pnn50_mean": round(rng.uniform(5, 25), 1),
            "pi_mean": pi,
            "pi_min": round(pi - rng.uniform(0.1, 0.3), 2),
            "pi_max": round(pi + rng.uniform(0.1, 0.4), 2),
            "pi_trend": "falling" if i > rows * 0.7 else (
                "rising" if rng.random() < 0.2 else "stable"),
            "upstroke_ms_mean": round(rng.uniform(120, 200), 1),
            "upstroke_slope_mean": round(rng.uniform(0.02, 0.06), 3),
            "notch_ratio_mean": round(rng.uniform(0.3, 0.7), 2),
            "quality_mean": qual,
            "quality_min": round(qual - rng.uniform(10, 20), 1),
            "quality_max": min(100, round(qual + rng.uniform(0, 5), 1)),
            "motion_artifact_pct": round(rng.uniform(0, 0.15), 2),
            "amplitude_cv_mean": round(rng.uniform(0.05, 0.2), 3),
            "ppg_rr_mean": round(rng.uniform(10, 18), 1),
            "ppg_rr_min": round(rng.uniform(8, 14), 1),
            "ppg_rr_max": round(rng.uniform(14, 22), 1),
            "poll_count": rng.randint(18, 22),
            "source": "agent",
        })
    return data


def generate_patient_profile():
    """Generate a single realistic patient profile."""
    return [{
        "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "age": 67,
        "sex": "Male",
        "height_cm": 175,
        "weight_kg": 88,
        "bmi": 28.7,
        "waist_cm": 102,
        "total_cholesterol": 5.8,
        "ldl_cholesterol": 3.4,
        "hdl_cholesterol": 1.1,
        "triglycerides": 2.3,
        "fasting_glucose": 6.8,
        "hba1c": 7.2,
        "smoking_status": "former",
        "alcohol_consumption": "moderate",
        "exercise_days_per_week": 2,
        "medical_conditions": '["Hypertension","Diabetes (Type 2)","Obesity"]',
        "notes": "Synthetic test profile for Telegram AI agent testing.",
    }]


def generate_clinical_events(rows=6):
    """Generate a few realistic clinical events."""
    now = datetime.now(timezone.utc)
    events = [
        ("auto_flag", "Sustained elevated risk: 3 readings >=50", 0.65, "telegram_bot"),
        ("auto_flag", "Combined autonomic stress + SpO2 decline", 0.75, "ai_agent"),
        ("manual_flag", "Patient reported dizziness", 0.90, "nurse_abrar"),
        ("auto_flag", "NEWS2 escalation: 7", 0.80, "telegram_bot"),
        ("rapid_response_called", "RRT activated due to SpO2 drop to 88%", 1.0, "clinician"),
        ("auto_flag", "High deterioration risk: 78/100", 0.85, "ai_agent"),
    ]
    data = []
    for i, (etype, label, conf, by) in enumerate(events):
        t = now - timedelta(hours=len(events) - i)
        data.append({
            "timestamp": t.isoformat().replace("+00:00", "Z"),
            "event_type": etype,
            "event_label": label,
            "notes": f"Synthetic test event #{i+1}. {label}",
            "confidence": conf,
            "recorded_by": by,
            "created_at": t.isoformat().replace("+00:00", "Z"),
            "resolution": None if etype != "rapid_response_called" else "Resolved after O2 therapy",
            "risk_score_at_event": random.Random(i).randint(45, 85),
            "risk_band_at_event": "moderate" if i < 3 else "high",
            "risk_drivers_at_event": "NEWS2 trend rising | RMSSD dropping",
        })
    return data


def generate_risk_scores(rows=50):
    """Generate synthetic risk score history."""
    now = datetime.now(timezone.utc)
    data = []
    rng = random.Random(77)
    base_score = 40
    for i in range(rows):
        t = now - timedelta(minutes=(rows - i) * 7)
        score = base_score + rng.randint(-10, 15)
        if i > rows * 0.7:
            score += 15  # deterioration toward the end
        score = max(5, min(95, score))
        if score <= 25: band = "low"
        elif score <= 50: band = "moderate"
        elif score <= 75: band = "elevated"
        else: band = "high"

        data.append({
            "timestamp": t.isoformat().replace("+00:00", "Z"),
            "score": score,
            "risk_band": band,
            "chronic_multiplier": 1.15,
            "driver_summary": "RMSSD dropped 15% from baseline | "
                              "NEWS2 total rising (+0.12 pts/min) | "
                              "Perfusion Index falling (-8%)",
            "news2_total": rng.randint(2, 7),
            "spo2_current": round(rng.uniform(92, 99), 1),
            "rmssd_current": round(rng.uniform(15, 35), 1),
            "pi_current": round(rng.uniform(0.5, 2.0), 2),
            "ppg_source": "agent",
            "disclaimer": "EXPLORATORY — not a clinical diagnostic tool.",
        })
    return data


def generate_food_log(rows=8):
    """Generate today's food log entries."""
    now = datetime.now(timezone.utc)
    today = now.strftime("%Y-%m-%d")
    meals = [
        ("Breakfast", "Oatmeal with banana and honey", 350, "08:15", "08:00"),
        ("Lunch", "Grilled chicken salad, whole wheat bread", 520, "12:45", "12:30"),
        ("Snack", "Greek yogurt with almonds", 180, "15:30", "15:30"),
        ("Dinner", "Baked salmon, quinoa, steamed broccoli", 620, "18:20", "18:00"),
        ("Breakfast", "Scrambled eggs, toast, orange juice", 410, "08:05", "08:00"),
        ("Lunch", "Tuna sandwich, vegetable soup", 480, "12:35", "12:30"),
        ("Snack", "Apple and peanut butter", 220, "15:45", "15:30"),
        ("Dinner", "Chicken stir-fry with brown rice", 580, "18:10", "18:00"),
    ]
    data = []
    for i, (meal_type, desc, cal, actual, sched) in enumerate(meals[:rows]):
        t = now - timedelta(hours=rows - i)
        data.append({
            "timestamp": t.isoformat().replace("+00:00", "Z"),
            "meal_date": today,
            "meal_type": meal_type,
            "food_description": desc,
            "scheduled_time": sched,
            "actual_time": actual,
            "calories": cal,
            "notes": "",
        })
    return data


def generate_medicine_log(rows=10):
    """Generate today's medicine log entries."""
    now = datetime.now(timezone.utc)
    today = now.strftime("%Y-%m-%d")
    entries = [
        ("Metformin", "500mg", "08:00", "08:05", "taken"),
        ("Lisinopril", "10mg", "08:00", "08:02", "taken"),
        ("Atorvastatin", "20mg", "20:00", "20:15", "late"),
        ("Metformin", "500mg", "20:00", None, "missed"),
        ("Metformin", "500mg", "08:00", "08:10", "taken"),
        ("Lisinopril", "10mg", "08:00", "08:00", "taken"),
        ("Aspirin", "75mg", "08:00", "08:03", "taken"),
        ("Atorvastatin", "20mg", "20:00", "20:05", "taken"),
        ("Metformin", "500mg", "20:00", "20:30", "late"),
        ("Aspirin", "75mg", "08:00", None, "pending"),
    ]
    data = []
    for i, (name, dosage, sched, actual, status) in enumerate(entries[:rows]):
        t = now - timedelta(hours=rows - i)
        data.append({
            "timestamp": t.isoformat().replace("+00:00", "Z"),
            "medicine_date": today,
            "medicine_name": name,
            "dosage": dosage,
            "scheduled_time": sched,
            "actual_time": actual,
            "status": status,
            "notes": "Synthetic test data" if status != "taken" else "",
        })
    return data


# ---------------------------------------------------------------------------
# Write helper
# ---------------------------------------------------------------------------

def write_csv(filepath, rows):
    """Write a list of dicts to a CSV file."""
    if not rows:
        return
    os.makedirs(os.path.dirname(filepath), exist_ok=True)
    with open(filepath, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=rows[0].keys())
        w.writeheader()
        w.writerows(rows)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="Generate synthetic CSV test data for NEWS2+")
    parser.add_argument("--out", "-o", default="/tmp/news2_test",
                        help="Output directory (default: /tmp/news2_test)")
    parser.add_argument("--rows", "-r", type=int, default=200,
                        help="Number of readings rows (default: 200)")
    args = parser.parse_args()

    out = args.out
    os.makedirs(out, exist_ok=True)

    tables = {
        "readings": generate_readings(args.rows),
        "ppg_features": generate_ppg_features(args.rows // 2),
        "patient_profile": generate_patient_profile(),
        "clinical_events": generate_clinical_events(),
        "risk_scores": generate_risk_scores(50),
        "food_log": generate_food_log(),
        "medicine_log": generate_medicine_log(),
    }

    total_rows = 0
    for table_name, rows in tables.items():
        filepath = os.path.join(out, f"{table_name}.csv")
        write_csv(filepath, rows)
        total_rows += len(rows)
        print(f"  {filepath} — {len(rows)} rows")

    print(f"\nGenerated {total_rows} rows across {len(tables)} tables.")
    print(f"\nImport with:")
    for table_name in tables:
        filepath = os.path.join(out, f"{table_name}.csv")
        print(f"  python3 import_data.py {filepath} --table {table_name}")


if __name__ == "__main__":
    main()
