#!/usr/bin/env python3
"""Standalone CSV data importer for NEWS2+ database.

Upload synthetic (or real) data into the NEWS2+ SQLite database without
launching the full dashboard.  Useful for testing the Telegram AI agent
and deterioration risk score with historical / synthetic data.

Usage:
    # Auto-detect table from CSV columns
    python3 import_data.py my_readings.csv

    # Specify table explicitly
    python3 import_data.py ppg_data.csv --table ppg_features
    python3 import_data.py profile.csv --table patient_profile
    python3 import_data.py events.csv --table clinical_events
    python3 import_data.py risks.csv --table risk_scores
    python3 import_data.py food.csv --table food_log
    python3 import_data.py meds.csv --table medicine_log

    # Custom database path
    python3 import_data.py data.csv --db-path /tmp/custom_news2.db

    # Keep the CSV 'id' column (normally stripped — DB auto-increments)
    python3 import_data.py data.csv --keep-ids

CSV Format:
    The first row MUST be a header with column names matching the database
    schema (same format as the History tab's JSON/CSV export).  Extra columns
    are ignored; missing columns become NULL.

Table schemas (column names expected):
    readings:        timestamp,heart_rate,spo2,temperature_c,ambient_temp_c,
                     pressure_hpa,humidity_rh,respiratory_rate,systolic_bp,
                     air_or_oxygen,rr_score,spo2_score,temp_score,hr_score,
                     bp_score,acvpu_score,news2_total,acvpu_code,acvpu_label,
                     clinical_risk

    ppg_features:    timestamp,window_start,window_duration_s,hr_ppg_mean,
                     hr_ppg_min,hr_ppg_max,sdnn_mean,sdnn_min,sdnn_max,
                     rmssd_mean,rmssd_min,rmssd_max,pnn50_mean,pi_mean,
                     pi_min,pi_max,pi_trend,upstroke_ms_mean,upstroke_slope_mean,
                     notch_ratio_mean,quality_mean,quality_min,quality_max,
                     motion_artifact_pct,amplitude_cv_mean,ppg_rr_mean,
                     ppg_rr_min,ppg_rr_max,poll_count,source

    patient_profile: timestamp,age,sex,height_cm,weight_kg,bmi,waist_cm,
                     total_cholesterol,ldl_cholesterol,hdl_cholesterol,
                     triglycerides,fasting_glucose,hba1c,smoking_status,
                     alcohol_consumption,exercise_days_per_week,
                     medical_conditions,notes

    clinical_events: timestamp,event_type,event_label,notes,confidence,
                     recorded_by,created_at,resolution,risk_score_at_event,
                     risk_band_at_event,risk_drivers_at_event

    risk_scores:     timestamp,score,risk_band,chronic_multiplier,
                     driver_summary,news2_total,spo2_current,rmssd_current,
                     pi_current,ppg_source,disclaimer

    food_log:        timestamp,meal_date,meal_type,food_description,
                     scheduled_time,actual_time,calories,notes

    medicine_log:    timestamp,medicine_date,medicine_name,dosage,
                     scheduled_time,actual_time,status,notes

    assessments:     timestamp,patient,assessor,baseline_mental_state,
                     acvpu,score,json_record
"""

import sys
import os

# Ensure the project root is on the path
PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from app.utils.data_importer import main

if __name__ == "__main__":
    main()
