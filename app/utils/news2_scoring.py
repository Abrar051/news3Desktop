"""Pure functions for NEWS2 component scoring and aggregation.

Covers all 7 parameters:
    Respiratory Rate, SpO₂ (air or O₂ scale), Temperature, Heart Rate,
    Systolic BP, ACVPU, Air/Oxygen indicator.
"""

from app.config.settings import (
    RR_BANDS, SPO2_AIR_BANDS, SPO2_O2_BANDS,
    TEMP_BANDS, HR_BANDS, BP_BANDS, RISK_BANDS,
)


def _band_score(value, bands):
    """Return (score, band_label) for a value against ordered bands.

    Each band is (upper_bound, score, label). Returns first match.
    If value is None, returns (None, "N/A").
    """
    if value is None:
        return None, "N/A"
    for upper, score, label in bands:
        if value <= upper:
            return score, label
    return bands[-1][1], bands[-1][2]


def rr_score(rr):
    """NEWS2 respiratory rate score.  rr in breaths/min.  Returns (score, band)."""
    return _band_score(rr, RR_BANDS)


def spo2_score(spo2, air_or_oxygen="air"):
    """NEWS2 SpO₂ score.

    Args:
        spo2: SpO₂ in %
        air_or_oxygen: 'air' (Scale 1) or 'oxygen' (Scale 2)
    Returns (score, band).
    """
    bands = SPO2_O2_BANDS if air_or_oxygen == "oxygen" else SPO2_AIR_BANDS
    return _band_score(spo2, bands)


def temp_score(temp_c):
    """NEWS2 temperature score.  temp_c in °C.  Returns (score, band)."""
    return _band_score(temp_c, TEMP_BANDS)


def hr_score(hr):
    """NEWS2 heart-rate score.  hr in BPM.  Returns (score, band)."""
    return _band_score(hr, HR_BANDS)


def bp_score(systolic):
    """NEWS2 systolic blood-pressure score.  systolic in mmHg.  Returns (score, band)."""
    return _band_score(systolic, BP_BANDS)


def acvpu_score(code):
    """NEWS2 ACVPU score.  code is one of A/C/V/P/U.  Returns score (0 or 3)."""
    if code is None:
        return None
    return 0 if code == "A" else 3


def compute_total(*scores):
    """Sum available NEWS2 component scores.

    Accepts 7 positional args:
        (rr_s, spo2_s, temp_s, hr_s, bp_s, acvpu_s, air_oxygen)
    None values are treated as 0 (not assessed).
    Returns the integer total.
    """
    return sum(s or 0 for s in scores)


def clinical_risk(total):
    """Return 'Low' / 'Medium' / 'High' for a NEWS2 total."""
    if total is None:
        return "N/A"
    for upper, band in RISK_BANDS:
        if total <= upper:
            return band
    return "High"


def compute_all(rr=None, spo2=None, temp_c=None, hr=None, systolic_bp=None,
                acvpu_code=None, air_or_oxygen="air"):
    """One-shot: compute all component scores + total + risk for 7 parameters.

    Returns a dict with keys:
        rr_score, rr_band,
        spo2_score, spo2_band,
        temp_score, temp_band,
        hr_score, hr_band,
        bp_score, bp_band,
        acvpu_score,
        air_or_oxygen,
        total, risk
    """
    rr_s, rr_b = rr_score(rr)
    sp_s, sp_b = spo2_score(spo2, air_or_oxygen)
    tp_s, tp_b = temp_score(temp_c)
    hr_s, hr_b = hr_score(hr)
    bp_s, bp_b = bp_score(systolic_bp)
    av_s = acvpu_score(acvpu_code)

    total = compute_total(rr_s, sp_s, tp_s, hr_s, bp_s, av_s)
    return {
        "rr_score": rr_s, "rr_band": rr_b,
        "spo2_score": sp_s, "spo2_band": sp_b,
        "temp_score": tp_s, "temp_band": tp_b,
        "hr_score": hr_s, "hr_band": hr_b,
        "bp_score": bp_s, "bp_band": bp_b,
        "acvpu_score": av_s,
        "air_or_oxygen": air_or_oxygen,
        "total": total,
        "risk": clinical_risk(total),
    }
