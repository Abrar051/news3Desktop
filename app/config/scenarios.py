"""Patient simulation scenarios for --simulate mode.

Each scenario defines realistic vital sign parameters for a specific
patient type.  Mock sensors use these to generate data that produces
clinically meaningful NEWS2 scores and deterioration risk patterns.

Scenarios only apply to --simulate mode.  Real sensors always read
actual hardware.
"""

# ---------------------------------------------------------------------------
# Scenario definitions
# ---------------------------------------------------------------------------
# Each scenario is a dict with:
#   label        — human-readable name for the selection dialog
#   description  — one-line summary shown in the selector
#   icon         — emoji for visual distinction
#   vitals       — dict of (baseline, amplitude, period_seconds) for each
#                  mock sensor parameter.  baseline = center value,
#                  amplitude = sine wave swing, period = seconds per cycle.
#   profile      — optional patient_profile overrides (inserted into DB
#                  if the scenario is selected)
#   clinical_note — shown in the status bar on startup

SCENARIOS = {}

# ---------------------------------------------------------------------------
# 1. Stable Adult
# ---------------------------------------------------------------------------
SCENARIOS["stable"] = {
    "label": "Stable Adult",
    "description": "Healthy vitals, NEWS2 ~0-2, low risk — baseline control",
    "icon": "🟢",
    "vitals": {
        "heart_rate":       (72, 5, 15),
        "spo2":             (98, 1, 30),
        "temperature_c":    (36.6, 0.4, 120),
        "respiratory_rate": (14, 2, 20),
        "systolic_bp":      (120, 5, 60),
    },
    "profile": None,
    "clinical_note": "Stable adult — normal vitals, NEWS2 0-2",
}

# ---------------------------------------------------------------------------
# 2. Tachycardic — high heart rate
# ---------------------------------------------------------------------------
SCENARIOS["tachycardic"] = {
    "label": "Tachycardic Patient",
    "description": "HR 100-120 BPM, borderline BP — possible anxiety, sepsis, or cardiac",
    "icon": "🟡",
    "vitals": {
        "heart_rate":       (108, 10, 12),
        "spo2":             (96, 2, 30),
        "temperature_c":    (37.2, 0.6, 90),
        "respiratory_rate": (20, 3, 15),
        "systolic_bp":      (105, 8, 40),
    },
    "profile": None,
    "clinical_note": "Tachycardic — HR 100-120, BP borderline, NEWS2 3-5",
}

# ---------------------------------------------------------------------------
# 3. Hypoxic — desaturating SpO₂
# ---------------------------------------------------------------------------
SCENARIOS["hypoxic"] = {
    "label": "Hypoxic Patient",
    "description": "SpO₂ dropping 88-94%, RR rising — possible respiratory failure",
    "icon": "🟠",
    "vitals": {
        "heart_rate":       (92, 8, 15),
        "spo2":             (91, 3, 25),
        "temperature_c":    (37.0, 0.5, 100),
        "respiratory_rate": (24, 4, 12),
        "systolic_bp":      (115, 6, 50),
    },
    "profile": None,
    "clinical_note": "Hypoxic — SpO₂ 88-94%, RR elevated, NEWS2 4-8",
}

# ---------------------------------------------------------------------------
# 4. Early Sepsis — HR↑ RR↑ Temp↑/↓ BP↓
# ---------------------------------------------------------------------------
SCENARIOS["septic"] = {
    "label": "Early Sepsis (SIRS)",
    "description": "HR↑ RR↑ Temp↑ BP↓ — meets SIRS criteria, high deterioration risk",
    "icon": "🔴",
    "vitals": {
        "heart_rate":       (115, 12, 10),
        "spo2":             (93, 3, 20),
        "temperature_c":    (38.4, 0.8, 60),
        "respiratory_rate": (26, 5, 10),
        "systolic_bp":      (95, 10, 30),
    },
    "profile": {
        "age": 72,
        "bmi": 26.0,
        "medical_conditions": '["Hypertension","Diabetes (Type 2)"]',
    },
    "clinical_note": "SIRS/sepsis — HR↑ RR↑ Temp↑ BP↓, NEWS2 6-12, HIGH risk",
}

# ---------------------------------------------------------------------------
# 5. Hypertensive Crisis
# ---------------------------------------------------------------------------
SCENARIOS["hypertensive"] = {
    "label": "Hypertensive Crisis",
    "description": "BP 170-200 mmHg — severe hypertension with end-organ risk",
    "icon": "🔴",
    "vitals": {
        "heart_rate":       (78, 6, 20),
        "spo2":             (97, 1, 40),
        "temperature_c":    (36.8, 0.3, 120),
        "respiratory_rate": (16, 2, 25),
        "systolic_bp":      (185, 12, 35),
    },
    "profile": {
        "age": 65,
        "bmi": 32.0,
        "total_cholesterol": 6.8,
        "smoking_status": "current",
        "medical_conditions": '["Hypertension","Obesity","Hyperlipidemia"]',
    },
    "clinical_note": "Hypertensive crisis — BP 170-200, NEWS2 3-5, chronic risk HIGH",
}

# ---------------------------------------------------------------------------
# 6. Diabetic Elderly — multi-morbidity
# ---------------------------------------------------------------------------
SCENARIOS["diabetic_elderly"] = {
    "label": "Diabetic Elderly (Complex)",
    "description": "Age 78, DM2, obesity, moderate HR/BP abnormalities, poor perfusion",
    "icon": "🟡",
    "vitals": {
        "heart_rate":       (88, 8, 18),
        "spo2":             (94, 3, 28),
        "temperature_c":    (36.2, 0.5, 100),
        "respiratory_rate": (18, 3, 18),
        "systolic_bp":      (140, 10, 45),
    },
    "profile": {
        "age": 78,
        "sex": "Female",
        "bmi": 34.5,
        "total_cholesterol": 6.2,
        "hdl_cholesterol": 0.9,
        "ldl_cholesterol": 4.1,
        "hba1c": 8.5,
        "fasting_glucose": 9.2,
        "smoking_status": "former",
        "alcohol_consumption": "none",
        "exercise_days_per_week": 0,
        "medical_conditions": '["Diabetes (Type 2)","Hypertension","Obesity","Hyperlipidemia","Osteoarthritis"]',
    },
    "clinical_note": "Diabetic elderly — multi-morbidity, chronic risk 1.5x, NEWS2 3-6",
}

# ---------------------------------------------------------------------------
# 7. Post-Op Recovery — mild abnormalities, trending better
# ---------------------------------------------------------------------------
SCENARIOS["postop"] = {
    "label": "Post-Op Recovery",
    "description": "Mildly elevated HR, BP slightly low — recovering, trending stable",
    "icon": "🟢",
    "vitals": {
        "heart_rate":       (85, 7, 20),
        "spo2":             (95, 2, 35),
        "temperature_c":    (37.4, 0.4, 90),
        "respiratory_rate": (17, 2, 22),
        "systolic_bp":      (108, 6, 55),
    },
    "profile": {
        "age": 45,
        "bmi": 24.0,
        "smoking_status": "never",
        "medical_conditions": '[]',
    },
    "clinical_note": "Post-op recovery — mildly elevated vitals, stable trend, NEWS2 1-3",
}


# ---------------------------------------------------------------------------
# Helper
# ---------------------------------------------------------------------------

def get_scenario(key):
    """Return a scenario dict by key, or None."""
    return SCENARIOS.get(key)


def list_scenarios():
    """Return list of (key, label, description, icon) tuples."""
    return [(k, v["label"], v["description"], v["icon"]) for k, v in SCENARIOS.items()]
