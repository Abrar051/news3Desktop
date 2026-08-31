"""Deterioration Risk Score — rule-based early-warning composite.

EXPLORATORY AND UNVALIDATED — NOT A CLINICAL DIAGNOSTIC TOOL
-------------------------------------------------------------
This module computes a 0–100 "deterioration risk score" by combining
trends in NEWS2 totals, PPG-derived metrics, and patient chronic risk
factors.  **There is no validated ground truth linking these specific
signals to any particular clinical outcome in this dataset.**  Until
real clinical events are logged and retrospectively reviewed, all
scoring logic is preliminary and for research purposes only.

DO NOT use this score for clinical decision-making.

Usage:
    from app.utils.deterioration_risk import compute_deterioration_risk

    result = compute_deterioration_risk(df)
    # result["score"]       → int 0–100
    # result["risk_band"]   → str  "low" / "moderate" / "elevated" / "high"
    # result["drivers"]     → list[str]  human-readable explanations
    # result["components"]  → dict       individual sub-scores
"""

# ---------------------------------------------------------------------------
# Component weights (must sum to 1.0)
# ---------------------------------------------------------------------------
W_NEWS2_TREND  = 0.25   # high
W_RMSSD_DEV    = 0.25   # high
W_PI_TREND     = 0.20   # medium-high
W_SPO2_TREND   = 0.15   # medium
W_RR_DISAGREE  = 0.10   # low-medium
W_QUALITY_DROP = 0.05   # low (confirmatory only)

# ---------------------------------------------------------------------------
# Chronic risk multiplier tiers
# ---------------------------------------------------------------------------
def _chronic_multiplier(profile_bmi, profile_total_chol, adherence_pct):
    """Return a multiplier (1.0–1.5) based on chronic risk factors.

    Tier logic:
      Tier 1 (baseline): none of the risk factors  → 1.00
      Tier 2 (mild)    : any 1 risk factor          → 1.15
      Tier 3 (moderate): any 2 risk factors         → 1.30
      Tier 4 (high)    : all 3 risk factors         → 1.50

    Risk factors:
      - BMI ≥ 30 kg/m²
      - Total cholesterol ≥ 6.2 mmol/L
      - Medicine adherence < 50 % (over trailing 24 h)
    """
    flags = 0
    if profile_bmi is not None and profile_bmi >= 30:
        flags += 1
    if profile_total_chol is not None and profile_total_chol >= 6.2:
        flags += 1
    if adherence_pct is not None and adherence_pct < 50:
        flags += 1

    if flags == 0:
        return 1.0
    elif flags == 1:
        return 1.15
    elif flags == 2:
        return 1.30
    else:
        return 1.50


# ---------------------------------------------------------------------------
# Per-component scoring functions
# ---------------------------------------------------------------------------

def _score_news2_trend(df, recent_s=600):
    """Score based on the slope of NEWS2 total over the most recent window.

    Returns (sub_score 0–100, driver_text or None).
    """
    if "news2_total" not in df.columns or len(df) < 3:
        return 0.0, None

    # Work on the tail of the DataFrame (most recent *recent_s* seconds)
    if "ts" in df.columns:
        cutoff = df["ts"].max() - pd.Timedelta(seconds=recent_s)
        recent = df[df["ts"] >= cutoff]
    else:
        recent = df.tail(max(3, len(df) // 3))

    if len(recent) < 3:
        return 0.0, None

    vals = recent["news2_total"].dropna().values
    if len(vals) < 3:
        return 0.0, None

    # Simple linear slope in NEWS2 points per minute
    t = (recent["ts"] - recent["ts"].iloc[0]).dt.total_seconds() / 60.0
    slope = _simple_slope(t.values[:len(vals)], vals)

    if slope is None or slope <= 0:
        return max(0.0, min(100.0, abs(slope or 0) * 20)), None

    # Rising NEWS2 → concern. Map slope to 0–100.
    # slope 0.1 pts/min → ~20, slope 0.5 pts/min → ~100
    sub = min(100.0, slope * 200)
    driver = (
        f"NEWS2 total rising ({slope:+.2f} pts/min over "
        f"{recent_s // 60} min) — score was {vals[-1]:.0f}"
    )
    return round(sub, 1), driver


def _score_rmssd_deviation(df, recent_s=300):
    """Score based on RMSSD drop from recent rolling baseline.

    A sharp drop in RMSSD may indicate autonomic stress (sympathetic
    activation).  Returns (sub_score 0–100, driver_text or None).
    """
    col = "ppg_rmssd_mean"
    if col not in df.columns:
        return 0.0, None

    vals = df[col].dropna().values
    if len(vals) < 4:
        return 0.0, None

    # Split: earliest half = baseline, latest half = current
    mid = len(vals) // 2
    baseline = float(vals[:mid].mean())
    current = float(vals[mid:].mean())

    if baseline <= 0:
        return 0.0, None

    pct_change = (current - baseline) / baseline * 100  # negative = drop

    if pct_change >= -5:
        return 0.0, None  # no meaningful drop

    # Map: -5% → ~10, -20% → ~60, -40%+ → 100
    sub = min(100.0, abs(pct_change) * 2.5)
    driver = (
        f"RMSSD dropped {pct_change:+.0f}% from baseline "
        f"({baseline:.0f}→{current:.0f} ms) — possible autonomic stress"
    )
    return round(sub, 1), driver


def _score_pi_trend(df):
    """Score based on falling Perfusion Index trend.

    A falling PI suggests peripheral vasoconstriction / poor perfusion.
    Returns (sub_score 0–100, driver_text or None).
    """
    col_val = "ppg_pi_mean"
    col_trend = "ppg_pi_trend"
    if col_val not in df.columns:
        return 0.0, None

    vals = df[col_val].dropna().values
    if len(vals) < 3:
        return 0.0, None

    # Trend from recent values
    first = float(vals[:max(1, len(vals) // 2)].mean())
    last = float(vals[-max(1, len(vals) // 3):].mean())

    if first <= 0:
        return 0.0, None

    pct_change = (last - first) / first * 100

    if pct_change >= -3:
        return 0.0, None  # stable or rising

    # Map: -3% → ~15, -10% → ~50, -20%+ → 100
    sub = min(100.0, abs(pct_change) * 5)
    driver = (
        f"Perfusion Index falling ({pct_change:+.0f}% — "
        f"{first:.1f}→{last:.1f}%) — possible peripheral vasoconstriction"
    )
    return round(sub, 1), driver


def _score_spo2_trend(df, recent_s=300):
    """Score based on downward SpO₂ trend.

    Returns (sub_score 0–100, driver_text or None).
    """
    if "spo2" not in df.columns or len(df) < 3:
        return 0.0, None

    if "ts" in df.columns:
        cutoff = df["ts"].max() - pd.Timedelta(seconds=recent_s)
        recent = df[df["ts"] >= cutoff]
    else:
        recent = df.tail(max(3, len(df) // 3))

    if len(recent) < 3:
        return 0.0, None

    vals = recent["spo2"].dropna().values
    if len(vals) < 3:
        return 0.0, None

    t = (recent["ts"] - recent["ts"].iloc[0]).dt.total_seconds() / 60.0
    slope = _simple_slope(t.values[:len(vals)], vals)

    if slope is None or slope >= 0:
        return 0.0, None

    # Map: -0.1 %/min → ~15, -1.0 %/min → ~100
    sub = min(100.0, abs(slope) * 100)
    driver = (
        f"SpO₂ trending down ({slope:+.2f} %/min over "
        f"{recent_s // 60} min) — current {vals[-1]:.0f}%"
    )
    return round(sub, 1), driver


def _score_rr_disagreement(df):
    """Score based on PPG-RR vs BME280-RR disagreement.

    Large divergence may indicate respiratory decompensation.
    Returns (sub_score 0–100, driver_text or None).
    """
    ppg_col = "ppg_ppg_rr_mean"
    bme_col = "respiratory_rate"

    if ppg_col not in df.columns or bme_col not in df.columns:
        return 0.0, None

    ppg_vals = df[ppg_col].dropna()
    bme_vals = df[bme_col].dropna()

    if len(ppg_vals) < 2 or len(bme_vals) < 2:
        return 0.0, None

    ppg = float(ppg_vals.iloc[-1])
    bme = float(bme_vals.iloc[-1])

    delta = abs(ppg - bme)

    if delta <= 4:
        return 0.0, None

    # Map: 5 bpm → ~15, 10 bpm → ~50, 20 bpm → 100
    sub = min(100.0, delta * 5)
    driver = (
        f"PPG-RR ({ppg:.0f}) disagrees with BME280-RR ({bme:.0f}) "
        f"by {delta:.0f} breaths/min — possible respiratory decompensation"
    )
    return round(sub, 1), driver


def _score_quality_drop(df):
    """Score based on signal quality drop (confirmatory only).

    Returns (sub_score 0–100, driver_text or None).
    """
    col = "ppg_quality_mean"
    if col not in df.columns:
        return 0.0, None

    vals = df[col].dropna().values
    if len(vals) < 4:
        return 0.0, None

    mid = len(vals) // 2
    baseline = float(vals[:mid].mean())
    current = float(vals[mid:].mean())

    if baseline <= 0:
        return 0.0, None

    pct_change = (current - baseline) / baseline * 100

    if pct_change >= -10:
        return 0.0, None

    # Small contribution — only fires on clear drops
    sub = min(100.0, abs(pct_change) * 1.5)
    driver = (
        f"Signal quality dropped {pct_change:+.0f}% — "
        "confirmatory only (may indicate sensor dislodgement or patient movement)"
    )
    return round(sub, 1), driver


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _simple_slope(x, y):
    """Ordinary least-squares slope.  Returns None on failure."""
    try:
        n = len(x)
        if n < 2:
            return None
        mean_x = sum(x) / n
        mean_y = sum(y) / n
        num = sum((xi - mean_x) * (yi - mean_y) for xi, yi in zip(x, y))
        den = sum((xi - mean_x) ** 2 for xi in x)
        return num / den if den != 0 else 0.0
    except (TypeError, ZeroDivisionError):
        return None


# ---------------------------------------------------------------------------
# Main public function
# ---------------------------------------------------------------------------

def compute_deterioration_risk(df, baseline_window_s=600):
    """Compute a rule-based deterioration risk score (0–100).

    THIS FUNCTION IS EXPLORATORY AND UNVALIDATED.  It is NOT a clinical
    diagnostic tool.  The score has NOT been calibrated against real
    clinical events.  All interpretations are preliminary hypotheses only.

    Args:
        df: pandas DataFrame from ``build_feature_table()``, containing
            readings + ppg_features + patient_profile + adherence columns.
        baseline_window_s: seconds of history used for NEWS2 trend baseline.

    Returns:
        dict with keys:
            - score: int 0–100
            - risk_band: str  "low" / "moderate" / "elevated" / "high"
            - drivers: list[str]  human-readable explanations (empty if
              no risk signals detected)
            - components: dict  individual sub-scores keyed by component name
            - chronic_multiplier: float  the multiplier applied
            - disclaimer: str  mandatory regulatory disclaimer
    """
    if df.empty:
        return {
            "score": 0,
            "risk_band": "low",
            "drivers": [],
            "components": {},
            "chronic_multiplier": 1.0,
            "disclaimer": (
                "EXPLORATORY — not a clinical diagnostic tool. "
                "No validated ground truth."
            ),
        }

    # ------------------------------------------------------------------
    # Compute each component sub-score (0–100)
    # ------------------------------------------------------------------
    components = {}
    drivers = []

    s_news2, d_news2 = _score_news2_trend(df, recent_s=baseline_window_s)
    components["news2_trend"] = s_news2
    if d_news2:
        drivers.append(d_news2)

    s_rmssd, d_rmssd = _score_rmssd_deviation(df)
    components["rmssd_deviation"] = s_rmssd
    if d_rmssd:
        drivers.append(d_rmssd)

    s_pi, d_pi = _score_pi_trend(df)
    components["pi_trend"] = s_pi
    if d_pi:
        drivers.append(d_pi)

    s_spo2, d_spo2 = _score_spo2_trend(df)
    components["spo2_trend"] = s_spo2
    if d_spo2:
        drivers.append(d_spo2)

    s_rr, d_rr = _score_rr_disagreement(df)
    components["rr_disagreement"] = s_rr
    if d_rr:
        drivers.append(d_rr)

    s_qual, d_qual = _score_quality_drop(df)
    components["quality_drop"] = s_qual
    if d_qual:
        drivers.append(d_qual)

    # ------------------------------------------------------------------
    # Weighted composite
    # ------------------------------------------------------------------
    raw = (
        W_NEWS2_TREND  * components["news2_trend"]
        + W_RMSSD_DEV    * components["rmssd_deviation"]
        + W_PI_TREND     * components["pi_trend"]
        + W_SPO2_TREND   * components["spo2_trend"]
        + W_RR_DISAGREE  * components["rr_disagreement"]
        + W_QUALITY_DROP * components["quality_drop"]
    )

    # ------------------------------------------------------------------
    # Chronic risk multiplier
    # ------------------------------------------------------------------
    bmi = df.get("profile_bmi")
    chol = df.get("profile_total_cholesterol")
    adh = df.get("adherence_24h_pct")

    # If these are Series (broadcast from a scalar), take the first value
    if hasattr(bmi, "iloc"):
        bmi = float(bmi.iloc[0]) if not bmi.dropna().empty else None
    if hasattr(chol, "iloc"):
        chol = float(chol.iloc[0]) if not chol.dropna().empty else None
    if hasattr(adh, "iloc"):
        adh = float(adh.iloc[0]) if not adh.dropna().empty else None

    multiplier = _chronic_multiplier(bmi, chol, adh)
    final = min(100.0, round(raw * multiplier))

    # ------------------------------------------------------------------
    # Risk band
    # ------------------------------------------------------------------
    if final <= 25:
        band = "low"
    elif final <= 50:
        band = "moderate"
    elif final <= 75:
        band = "elevated"
    else:
        band = "high"

    # Sort drivers so the most impactful component comes first
    ranked = sorted(components.items(), key=lambda kv: kv[1], reverse=True)
    driver_order = [k for k, _ in ranked]
    drivers.sort(key=lambda d: _driver_rank(d, driver_order))

    return {
        "score": int(final),
        "risk_band": band,
        "drivers": drivers,
        "components": {k: round(v, 1) for k, v in components.items()},
        "chronic_multiplier": multiplier,
        "disclaimer": (
            "EXPLORATORY — not a clinical diagnostic tool. "
            "No validated ground truth."
        ),
    }


def _driver_rank(driver_text, order):
    """Return a sort key for a driver string based on component order."""
    keywords = {
        "news2_trend": "NEWS2",
        "rmssd_deviation": "RMSSD",
        "pi_trend": "Perfusion",
        "spo2_trend": "SpO₂",
        "rr_disagreement": "PPG-RR",
        "quality_drop": "Signal quality",
    }
    for i, comp in enumerate(order):
        if keywords.get(comp, "") in driver_text:
            return i
    return 99


# Late import to avoid circular dependency at module level
import pandas as pd  # noqa: E402
