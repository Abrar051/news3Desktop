# PREDICT & PREVENT — Feature Plan for NEWS2+

## Data Inventory

| Parameter | Source | Update Rate | Type |
|---|---|---|---|
| Heart Rate (BPM) | MAX30102 | 4 s | Sensor |
| SpO₂ (%) | MAX30102 | 4 s | Sensor |
| Respiratory Rate (bpm) | BME280 + BreathDetector | 20 Hz → smoothed | Sensor |
| Temperature (°C) | MLX90614 | 1 s | Sensor |
| Systolic BP (mmHg) | Manual input | On demand | Manual |
| ACVPU | Assessment wizard | On demand | Manual |
| Air / O₂ | Manual toggle | On demand | Manual |
| Humidity (% RH) | BME280 | 20 Hz | Sensor |
| Pressure (hPa) | BME280 | 20 Hz | Sensor |
| Ambient Temp (°C) | MLX90614 | 1 s | Sensor |
| NEWS2 Total | Computed | Every log interval | Derived |
| Clinical Risk | Computed | Every log interval | Derived |

**Logging interval:** configurable 1–5 seconds → ~17k–86k rows/day
**Current DB:** 66 readings over ~17 h

---

## PREDICT — Features

### P1. Deterioration Risk Score (DRS)

**What:** A single 0–100 score answering "how likely is this patient to deteriorate in the next 2 hours?"

**How it works:**
- For each of the 5 continuous parameters (HR, SpO₂, RR, Temp, BP), compute:
  - **Velocity** — rate of change over the last 15 min, 30 min, 1 h (linear regression slope)
  - **Acceleration** — is the rate of change itself increasing?
  - **Proximity** — how close to a NEWS2 band boundary?
- Weight each signal by clinical significance:
  - SpO₂ dropping = highest weight
  - HR rising + BP falling together = multiplicative risk (pre-shock pattern)
  - RR rising = moderate weight
  - Temp rising = lower weight (slow to change)
- Combine into a single DRS with color bands:
  - **0–30 Green** — stable, no predicted change
  - **31–60 Amber** — deteriorating slowly, increase monitoring frequency
  - **61–85 Orange** — deteriorating, prepare for escalation
  - **86–100 Red** — rapid deterioration predicted, escalate now

**Implementation:**
- New module: `app/utils/deterioration.py`
- New UI element: DRS badge on the Dashboard tab
- Uses pure Python statistics (same `linear_regression` from `trend_analysis_tab.py`)

**Files to create/modify:**
- **New:** `app/utils/deterioration.py` — scoring algorithm
- **Modify:** `app/ui/dashboard_tab.py` — DRS badge widget
- **Modify:** `app/ui/app.py` — wire DRS into log cycle

---

### P2. Early Warning Threshold Engine

**What:** "Soft alerts" that fire *before* a parameter crosses the NEWS2 scoring boundary.

**Examples:**

| Parameter | Soft Warning | Hard NEWS2 Threshold |
|---|---|---|
| SpO₂ (on air) | Trending below 96% at ≥1%/10min | Score 1 at ≤95% |
| SpO₂ (on O₂) | Trending below 98% at ≥1%/10min | Score 1 at ≤97% |
| Heart Rate | Trending above 85 BPM at ≥3 BPM/10min | Score 1 at ≥91 |
| Heart Rate | Trending below 55 BPM at ≥3 BPM/10min | Score 1 at ≤50 |
| RR | Trending above 19 bpm at ≥2 bpm/10min | Score 1 at ≥21 |
| Temp | Trending above 37.5°C at ≥0.3°C/10min | Score 1 at ≥38.1 |
| Systolic BP | Trending below 115 mmHg at ≥5 mmHg/10min | Score 1 at ≤110 |

**How it works:**
- Computes linear regression on a sliding 15-minute window
- If the trend line crosses a soft threshold before the next scheduled reading, fires a warning
- Hysteresis: once warned, don't re-warn for the same parameter for 30 minutes
- Multi-parameter: if 2+ parameters fire simultaneously → escalate to "combined alert"

**Implementation:**
- New module: `app/utils/early_warning.py`
- New UI: warning indicators on affected VitalCards (amber pulsing border)
- Status bar message on warning
- All warnings logged to DB for audit

**Files to create/modify:**
- **New:** `app/utils/early_warning.py` — rule engine
- **Modify:** `app/ui/widgets.py` — VitalCard warning state
- **Modify:** `app/ui/dashboard_tab.py` — wire warnings into refresh cycle
- **Modify:** `app/ui/app.py` — status bar integration

---

### P3. Time-to-Escalate (TTE) Estimator

**What:** "At current rate, patient crosses from Low→Medium or Medium→High risk in approximately X minutes."

**How it works:**
- Fit a linear model to the NEWS2 total score over the last 30 minutes
- Project forward until it crosses 5 (Medium) or 7 (High)
- Display as countdown or "stable" if no crossing in next 4 hours
- Accounts for uncertainty: shows confidence band (±)

**Implementation:**
- Add to `trend_analysis_tab.py` as a summary stat at top of the tab
- Or add as a small widget on the Dashboard

**Files to modify:**
- **Modify:** `app/ui/trend_analysis_tab.py` or `app/ui/dashboard_tab.py`

---

## PREVENT — Features

### P4. Smart Alerting System

**What:** Configurable, persistent alerts with hysteresis, acknowledgement, and audit trail.

**Alert types:**
1. **Threshold alert** — parameter crosses a configurable boundary
2. **Trend alert** — parameter changing faster than configurable rate
3. **Combination alert** — two or more parameters simultaneously abnormal
4. **NEWS2 alert** — total score ≥5 (Medium) or ≥7 (High)
5. **Missing data alert** — parameter not updated for >N minutes

**Behavior:**
- **Hysteresis:** alert fires on crossing threshold going *into* danger, clears only after *N* consecutive normal readings
- **Acknowledgement:** clinician must click "Acknowledge" — logged with timestamp and username
- **Escalation:** unacknowledged alerts re-fire at increasing intervals
- **DB-backed:** all alerts stored in a new `alerts` table

**Implementation:**
- New DB table: `alerts`
- New module: `app/utils/alert_engine.py`
- New UI: alert banner at top of dashboard + alert history sub-tab

**Files to create/modify:**
- **New:** `app/utils/alert_engine.py`
- **Modify:** `app/utils/data_logger.py` — `CREATE TABLE alerts`
- **New:** `app/ui/alert_banner.py` — top-of-screen alert bar
- **Modify:** `app/ui/app.py` — integrate alert engine

---

### P5. Clinical Pattern Recognition

**What:** Rule-based detection of known dangerous patterns.

**Patterns detected:**

| Pattern | Signals | Clinical Meaning |
|---|---|---|
| **Pre-shock** | HR↑ + BP↓ + RR↑ | Compensated shock — imminent decompensation |
| **Early sepsis** | HR↑ + RR↑ + Temp↑ or Temp↓ | SIRS criteria met |
| **Respiratory failure** | SpO₂↓ + RR↑ + HR↑ | Impending desaturation crisis |
| **Silent hypoxia** | SpO₂↓ but RR normal | Atypical pneumonia / COVID pattern |
| **NEWS2 spike** | Total ↑ by ≥3 in ≤30 min | Rapid deterioration |

**How it works:**
- Runs each log cycle
- Checks parameter combinations against pattern rules
- Fires a high-priority alert on match
- Suggests specific clinical actions

**Implementation:**
- Add pattern rules to `alert_engine.py`

---

### P6. Post-Intervention Trend Analyzer

**What:** "Did the last clinical intervention improve the patient's trajectory?"

**How it works:**
- Clinician marks a timestamp as "intervention" (button on Dashboard)
- System compares:
  - Trend slope in 30 min *before* intervention
  - Trend slope in 30 min *after* intervention
- Reports: "Improving ✓" / "No change —" / "Still deteriorating ✗"
- Shows before/after trend slopes for each parameter
- Logged for audit

**Implementation:**
- New button: "Mark Intervention" on Dashboard
- New analysis: `app/utils/intervention_analyzer.py`
- Results shown in a popup or in the AI Analysis tab

**Files to create/modify:**
- **New:** `app/utils/intervention_analyzer.py`
- **Modify:** `app/ui/dashboard_tab.py` — intervention button
- **Modify:** `app/utils/data_logger.py` — `CREATE TABLE interventions`

---

## Implementation Priority

| # | Feature | Impact | Effort | Priority |
|---|---|---|---|---|
| P1 | Deterioration Risk Score | High | Medium | **1st** |
| P4 | Smart Alerting System | High | Medium | **2nd** |
| P2 | Early Warning Threshold Engine | Medium | Low | **3rd** |
| P5 | Clinical Pattern Recognition | High | Low | **4th** |
| P3 | Time-to-Escalate Estimator | Medium | Low | **5th** |
| P6 | Post-Intervention Analyzer | Medium | Medium | **6th** |

---

## Architecture

```
app/
├── utils/
│   ├── deterioration.py          ← P1: DRS scoring
│   ├── early_warning.py          ← P2: soft threshold engine
│   ├── alert_engine.py           ← P4 + P5: alerts + patterns
│   └── intervention_analyzer.py  ← P6: before/after analysis
├── ui/
│   ├── dashboard_tab.py          ← DRS badge, warning states, intervention btn
│   ├── alert_banner.py           ← P4: top-of-screen alerts
│   └── widgets.py                ← VitalCard warning animation
├── data/
│   └── news2.db                  ← +alerts table, +interventions table
```

Everything stays pure Python — no numpy, scipy, or ML frameworks. All models are linear regression + rule-based. Works on Raspberry Pi.
