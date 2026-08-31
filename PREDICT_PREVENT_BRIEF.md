# NEWS2+ — Predict & Prevent

Brief overview of planned predictive and preventative features for the NEWS2 Patient Monitoring Dashboard.

## Data

The system logs 7 NEWS2 parameters (HR, SpO₂, RR, Temp, BP, ACVPU, Air/O₂) plus environmental data (humidity, pressure, ambient temp) every 1–5 seconds. This generates ~17k–86k timestamped readings per day stored in SQLite.

## PREDICT — Forecasting Deterioration

### Deterioration Risk Score (DRS)
A 0–100 score computed from the velocity and acceleration of each vital sign:
- Fits linear regression over 15/30/60 min rolling windows
- Weights by clinical significance (SpO₂ dropping = highest)
- Detects dangerous combinations (HR↑ + BP↓ = pre-shock)
- Color-banded: Green (0–30) → Amber (31–60) → Orange (61–85) → Red (86–100)

### Early Warning Threshold Engine
Soft thresholds that fire *before* a NEWS2 band boundary is crossed (e.g., warn when SpO₂ is trending toward 95%, not after it hits 95%). Hysteresis prevents alert fatigue.

### Time-to-Escalate Estimator
Projects the NEWS2 total score forward to estimate when the patient will cross a risk boundary (Low→Medium or Medium→High).

## PREVENT — Alerting & Intervention

### Smart Alerting System
Configurable alerts (threshold, trend, combination, NEWS2, missing data) with:
- Acknowledgement workflow + audit trail
- Escalation for unacknowledged alerts
- Persistent DB-backed history

### Clinical Pattern Recognition
Rule-based detection of known dangerous patterns:
- **Pre-shock**: HR↑ + BP↓ + RR↑
- **Early sepsis (SIRS)**: HR↑ + RR↑ + Temp↑ or Temp↓
- **Respiratory failure**: SpO₂↓ + RR↑ + HR↑
- **Silent hypoxia**: SpO₂↓ with normal RR
- **NEWS2 spike**: Total ↑ by ≥3 in ≤30 min

### Post-Intervention Analyzer
Compare 30-min trends before vs. after a clinical intervention to determine if the patient is improving.

## Implementation

All features use **pure Python** (linear regression + rule-based logic). No numpy, scipy, or ML frameworks required. Runs on Raspberry Pi.
