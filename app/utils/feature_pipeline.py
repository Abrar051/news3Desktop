"""Feature-join pipeline — merges multi-table data into one analysis DataFrame.

Usage:
    from app.utils.feature_pipeline import build_feature_table

    df = build_feature_table(db, window_start="2026-07-23T00:00:00Z",
                             window_end="2026-07-23T12:00:00Z")
    # df has one row per readings timestamp, with ppg_features,
    # patient_profile, and medicine adherence joined in.
"""

import pandas as pd
from datetime import datetime, timezone, timedelta


def build_feature_table(db, window_start, window_end):
    """Build a unified feature DataFrame for exploratory analysis.

    Joins together, for a given time window:
      - ``readings``            — vitals + NEWS2 scores (one row per reading)
      - ``ppg_features``        — aggregated PPG metrics (nearest row in time)
      - ``patient_profile``     — latest profile (broadcast to all rows)
      - ``medicine_adherence``  — 24 h trailing adherence % (broadcast scalar)

    Args:
        db: Database instance (app.utils.data_logger.Database).
        window_start: ISO 8601 string for the start of the window.
        window_end:   ISO 8601 string for the end of the window.

    Returns:
        pandas.DataFrame with all columns from the four sources merged.
        Returns an empty DataFrame if no readings exist in the window.

    Notes:
        This pipeline is for **exploratory analysis only**.  The resulting
        DataFrame is intended to feed the deterioration risk score and any
        retrospective review of PPG trends against logged clinical events.
        There is no validated ground truth for these features in this dataset.
    """
    # ------------------------------------------------------------------
    # 1. Readings — the backbone (one row per timestamp)
    # ------------------------------------------------------------------
    readings_rows = db.query_readings(limit=100_000, since=window_start,
                                      until=window_end)
    if not readings_rows:
        return pd.DataFrame()

    df = pd.DataFrame(readings_rows)
    # Ensure a datetime column for merging
    df["ts"] = pd.to_datetime(df["timestamp"], utc=True)
    df = df.sort_values("ts").reset_index(drop=True)

    # ------------------------------------------------------------------
    # 2. PPG features — nearest-row in time
    # ------------------------------------------------------------------
    ppg_rows = db.query_ppg_features(limit=100_000, since=window_start,
                                     until=window_end)
    if ppg_rows:
        ppg_df = pd.DataFrame(ppg_rows)
        ppg_df["ts_ppg"] = pd.to_datetime(ppg_df["timestamp"], utc=True)
        ppg_df = ppg_df.sort_values("ts_ppg").reset_index(drop=True)

        # Merge-asof: for each reading, grab the most recent ppg_features row
        # that is at or before the reading timestamp, within a 60 s tolerance.
        df = pd.merge_asof(
            df,
            ppg_df.add_prefix("ppg_"),
            left_on="ts",
            right_on="ppg_ts_ppg",
            direction="backward",
            tolerance=pd.Timedelta("60s"),
        )
    else:
        # No PPG data — add empty columns so the DataFrame shape is consistent
        ppg_cols = [
            "ppg_id", "ppg_timestamp", "ppg_window_start", "ppg_window_duration_s",
            "ppg_hr_ppg_mean", "ppg_hr_ppg_min", "ppg_hr_ppg_max",
            "ppg_sdnn_mean", "ppg_sdnn_min", "ppg_sdnn_max",
            "ppg_rmssd_mean", "ppg_rmssd_min", "ppg_rmssd_max",
            "ppg_pnn50_mean",
            "ppg_pi_mean", "ppg_pi_min", "ppg_pi_max", "ppg_pi_trend",
            "ppg_upstroke_ms_mean", "ppg_upstroke_slope_mean", "ppg_notch_ratio_mean",
            "ppg_quality_mean", "ppg_quality_min", "ppg_quality_max",
            "ppg_motion_artifact_pct", "ppg_amplitude_cv_mean",
            "ppg_ppg_rr_mean", "ppg_ppg_rr_min", "ppg_ppg_rr_max",
            "ppg_poll_count", "ppg_source", "ppg_ts_ppg",
        ]
        for col in ppg_cols:
            df[col] = None

    # ------------------------------------------------------------------
    # 3. Patient profile — latest snapshot, broadcast to all rows
    # ------------------------------------------------------------------
    profile = db.get_latest_patient_profile()
    if profile:
        for key, val in profile.items():
            df[f"profile_{key}"] = val
    else:
        # Set key profile columns to None so downstream code can reference them
        for col in ("age", "sex", "bmi", "smoking_status",
                     "total_cholesterol", "hdl_cholesterol",
                     "ldl_cholesterol", "triglycerides",
                     "fasting_glucose", "hba1c",
                     "exercise_days_per_week", "alcohol_consumption",
                     "medical_conditions"):
            df[f"profile_{col}"] = None

    # ------------------------------------------------------------------
    # 4. Medicine adherence — 24 h trailing, single scalar broadcast
    # ------------------------------------------------------------------
    adherence = _compute_24h_adherence(db, window_end)
    df["adherence_24h_pct"] = adherence

    return df


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _compute_24h_adherence(db, reference_iso):
    """Return medicine adherence % over the 24 hours before *reference_iso*.

    Queries all medicine_log rows from the day before and the day of the
    reference timestamp, counts only those whose scheduled_time falls within
    the 24-hour window, and computes ``taken / total * 100``.

    Returns None when there are no scheduled doses in the window.
    """
    try:
        ref_dt = datetime.fromisoformat(reference_iso.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        ref_dt = datetime.now(timezone.utc)

    start_dt = ref_dt - timedelta(hours=24)
    start_date_str = start_dt.strftime("%Y-%m-%d")
    end_date_str = ref_dt.strftime("%Y-%m-%d")

    # Fetch rows covering the two possible calendar dates
    rows = []
    for date_str in (start_date_str, end_date_str):
        rows.extend(db.query_medicine_log(limit=5000, since=date_str,
                                          until=date_str))

    taken = 0
    late = 0
    total = 0

    for r in rows:
        scheduled = r.get("scheduled_time", "")
        med_date = r.get("medicine_date", "")
        if not scheduled or not med_date:
            continue

        # Combine medicine_date + scheduled_time into a full datetime
        try:
            sched_dt = datetime.fromisoformat(f"{med_date}T{scheduled}:00+00:00")
        except (ValueError, TypeError):
            continue

        # Only count doses whose scheduled time lies within the 24 h window
        if not (start_dt <= sched_dt <= ref_dt):
            continue

        total += 1
        status = r.get("status", "pending")
        if status == "taken":
            taken += 1
        elif status == "late":
            late += 1

    if total == 0:
        return None

    # "Compliant" = taken on time (you could also include late, but we treat
    # late as non-compliant for a stricter adherence metric)
    return round(taken / total * 100, 1)
