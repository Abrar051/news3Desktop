# NEWS2+ Dataset Inventory

All data points flowing through the system, by category.

---

## 1. Real-Time Vital Signs

| # | Parameter | Source | Units | Rate | Persisted |
|---|-----------|--------|-------|------|-----------|
| 1 | Heart Rate (HR) | MAX30102 Modbus UART | BPM | 4s | `readings` |
| 2 | SpO₂ | MAX30102 Modbus UART | % | 4s | `readings` |
| 3 | Body Temperature | MLX90614 IR | °C | 1s | `readings` |
| 4 | Ambient Temperature | MLX90614 IR | °C | 1s | `readings` |
| 5 | Respiratory Rate (RR) | BME280 → BreathDetector | breaths/min | 50ms | `readings` |
| 6 | Humidity | BME280 | %RH | 50ms | `readings` |
| 7 | Pressure | BME280 | hPa | 50ms | `readings` |
| 8 | Breath Detected | BreathDetector | bool | 50ms | ❌ |
| 9 | Breath State | BreathDetector | `breathing`/`no breath` | 50ms | ❌ |
| 10 | Systolic BP | Manual input | mmHg | on-demand | `readings` |
| 11 | Air or Oxygen | Manual input | `air`/`oxygen` | on-demand | `readings` |

## 2. NEWS2 Scores (computed)

| # | Parameter | Range | Persisted |
|---|-----------|-------|-----------|
| 12 | RR Score | 0–3 | `readings` |
| 13 | SpO₂ Score | 0–3 | `readings` |
| 14 | Temp Score | 0–3 | `readings` |
| 15 | HR Score | 0–3 | `readings` |
| 16 | BP Score | 0–3 | `readings` |
| 17 | ACVPU Score | 0 or 3 | `readings` |
| 18 | NEWS2 Total | 0–20 | `readings` |
| 19 | Clinical Risk | Low/Medium/High | `readings` |

## 3. Cardiovascular / PPG (PPGProcessor)

### Heart Rate Variability
| # | Metric | Unit | Window | Persisted |
|---|--------|------|--------|-----------|
| 20 | SDNN | ms | 60s | ❌ real-time only |
| 21 | RMSSD | ms | 60s | ❌ |
| 22 | pNN50 | % | 60s | ❌ |

### Perfusion Index
| # | Metric | Unit | Persisted |
|---|--------|------|-----------|
| 23 | PI Value | % (AC/DC) | ❌ |
| 24 | PI Trend | rising/falling/stable | ❌ |
| 25 | DC Level | ADC counts | ❌ |
| 26 | AC Level | ADC counts | ❌ |

### Waveform Morphology
| # | Metric | Unit | Persisted |
|---|--------|------|-----------|
| 27 | Upstroke Time | ms | ❌ |
| 28 | Upstroke Slope | normalized | ❌ |
| 29 | Dicrotic Notch Ratio | 0–1 | ❌ |

### Signal Quality
| # | Metric | Unit | Persisted |
|---|--------|------|-----------|
| 30 | Quality Score | 0–100 | ❌ |
| 31 | Motion Artifact | bool | ❌ |
| 32 | Amplitude CV | % | ❌ |

### Respiration from PPG
| # | Metric | Unit | Persisted |
|---|--------|------|-----------|
| 33 | PPG Respiratory Rate | breaths/min (4–40) | ❌ |

### Tachogram
| # | Metric | Unit | Persisted |
|---|--------|------|-----------|
| 34 | IBI List | ms | ❌ |
| 35 | Peak Count | count | ❌ |
| 36 | Peak Times | s | ❌ |

### Raw PPG Waveform
| # | Metric | Unit | Persisted |
|---|--------|------|-----------|
| 37 | IR Buffer | 18-bit ADC, 16s @ 100 Hz | ❌ |
| 38 | Red Buffer | 18-bit ADC, 16s @ 100 Hz | ❌ |
| 39 | Sample Count | running count | ❌ |
| 40 | Source Tag | live/agent/derived/simulated | ❌ |

### RR Cross-Check
| # | Metric | Persisted |
|---|--------|-----------|
| 41 | PPG RR vs BME280 RR agreement | ❌ |

## 4. Patient Risk Profile

### Demographics
| # | Field | Type | Persisted |
|---|-------|------|-----------|
| 42 | Age | int (years) | `patient_profile` |
| 43 | Sex | Male/Female/Other | `patient_profile` |

### Physical Measurements
| # | Field | Type/Unit | Persisted |
|---|-------|-----------|-----------|
| 44 | Height | float (cm) | `patient_profile` |
| 45 | Weight | float (kg) | `patient_profile` |
| 46 | BMI | float (kg/m², auto) | `patient_profile` |
| 47 | BMI Category | Underweight/Normal/Overweight/Obese | `patient_profile` |
| 48 | Waist Circumference | float (cm) | `patient_profile` |

### Lipid Panel
| # | Field | Unit | Persisted |
|---|-------|------|-----------|
| 49 | Total Cholesterol | mmol/L | `patient_profile` |
| 50 | LDL Cholesterol | mmol/L | `patient_profile` |
| 51 | HDL Cholesterol | mmol/L | `patient_profile` |
| 52 | Triglycerides | mmol/L | `patient_profile` |

### Glucose
| # | Field | Unit | Persisted |
|---|-------|------|-----------|
| 53 | Fasting Glucose | mmol/L | `patient_profile` |
| 54 | HbA1c | % | `patient_profile` |

### Lifestyle
| # | Field | Options | Persisted |
|---|-------|---------|-----------|
| 55 | Smoking Status | Never/Former/Current | `patient_profile` |
| 56 | Alcohol Consumption | None/Occasional/Moderate/Heavy | `patient_profile` |
| 57 | Exercise | days/week | `patient_profile` |

### Medical History
| # | Field | Type | Persisted |
|---|-------|------|-----------|
| 58 | Medical Conditions | JSON list (10 conditions) | `patient_profile` |
| 59 | Notes | free text | `patient_profile` |
| 60 | Timestamp | UTC ISO 8601 (audit trail) | `patient_profile` |

## 5. ACVPU Assessment

| # | Field | Type | Persisted |
|---|-------|------|-----------|
| 61 | Patient Name | string | `assessments` |
| 62 | Assessor Name | string | `assessments` |
| 63 | Baseline Confusion | string | `assessments` |
| 64 | ACVPU Code | A/C/V/P/U | `assessments` |
| 65 | ACVPU Label | string | `assessments` |
| 66 | Score | 0 or 3 | `assessments` |
| 67 | Full Record | JSON | `assessments` |

## 6. Food / Nutrition Tracking

| # | Field | Type | Persisted |
|---|-------|------|-----------|
| 68 | Meal Date | YYYY-MM-DD | `food_log` |
| 69 | Meal Type | Breakfast/Lunch/Dinner/Snack | `food_log` |
| 70 | Food Description | text | `food_log` |
| 71 | Scheduled Time | HH:MM | `food_log` |
| 72 | Actual Time | HH:MM | `food_log` |
| 73 | Calories | int (kcal) | `food_log` |
| 74 | Notes | text | `food_log` |

## 7. Medicine Tracking

| # | Field | Type | Persisted |
|---|-------|------|-----------|
| 75 | Medicine Date | YYYY-MM-DD | `medicine_log` |
| 76 | Medicine Name | string | `medicine_log` |
| 77 | Dosage | string | `medicine_log` |
| 78 | Scheduled Time | HH:MM | `medicine_log` |
| 79 | Actual Time | HH:MM or null | `medicine_log` |
| 80 | Status | pending/taken/late/missed (auto) | `medicine_log` |
| 81 | Notes | text | `medicine_log` |

### Daily Adherence (computed, not stored)
| # | Metric | Description |
|---|--------|-------------|
| 82 | Total Doses | today's scheduled count |
| 83 | Taken on Time | ≤30 min late |
| 84 | Late | 30–120 min late |
| 85 | Missed | past due, no actual time |
| 86 | Pending | still pending today |
| 87 | Adherence % | taken / total × 100 |

## 8. Schedule Configuration (JSON in `settings`)

| # | Setting | Contents | Persisted |
|---|---------|----------|-----------|
| 88 | Meal Schedule | breakfast/lunch/dinner times + snacks[] | `settings` |
| 89 | Medicine Schedule | [{name, dosage, times[]}] | `settings` |

## 9. Sensor & System Events

| # | Field | Persisted |
|---|-------|-----------|
| 90 | Sensor Name | `sensor_events` |
| 91 | Event Type | `sensor_events` |
| 92 | Message | `sensor_events` |
| 93 | Timestamp | `sensor_events` |

## 10. AI Analysis Inputs (on-demand, not persisted)

| # | Input | Source |
|---|-------|--------|
| 94 | Vitals statistical summary | DB query over time window |
| 95 | Patient profile snapshot | `patient_profile` (latest) |
| 96 | Recent history | `readings` (last N rows) |

## 11. PPG Features (aggregated, persisted every ~20s)

| # | Field | Type | Persisted |
|---|-------|------|-----------|
| 97 | Window Start | UTC ISO 8601 | `ppg_features` |
| 98 | Window Duration | seconds | `ppg_features` |
| 99 | HR PPG (mean/min/max) | BPM | `ppg_features` |
| 100 | SDNN (mean/min/max) | ms | `ppg_features` |
| 101 | RMSSD (mean/min/max) | ms | `ppg_features` |
| 102 | pNN50 (mean) | % | `ppg_features` |
| 103 | PI (mean/min/max) | % | `ppg_features` |
| 104 | PI Trend | rising/falling/stable | `ppg_features` |
| 105 | Upstroke Time (mean) | ms | `ppg_features` |
| 106 | Upstroke Slope (mean) | /s | `ppg_features` |
| 107 | Notch Ratio (mean) | 0–1 | `ppg_features` |
| 108 | Quality (mean/min/max) | 0–100 | `ppg_features` |
| 109 | Motion Artifact % | 0.0–1.0 | `ppg_features` |
| 110 | Amplitude CV (mean) | ratio | `ppg_features` |
| 111 | PPG RR (mean/min/max) | breaths/min | `ppg_features` |
| 112 | Poll Count | int | `ppg_features` |
| 113 | Source | live/agent/derived/simulated | `ppg_features` |

## 12. Clinical Events (manual log)

| # | Field | Type | Persisted |
|---|-------|------|-----------|
| 114 | Event Type | rapid_response_called/code_blue/fall/manual_flag/other | `clinical_events` |
| 115 | Event Label | free text | `clinical_events` |
| 116 | Notes | free text | `clinical_events` |
| 117 | Confidence | 0.0–1.0 | `clinical_events` |
| 118 | Recorded By | free text | `clinical_events` |
| 119 | Created At | UTC ISO 8601 | `clinical_events` |
| 120 | Resolution | free text | `clinical_events` |

---

## Summary

| Category | # Params | Stored in DB |
|----------|----------|--------------|
| Vital Signs | 11 | ✅ (8 in `readings`) |
| NEWS2 Scores | 8 | ✅ |
| Cardiovascular / PPG (real-time) | 22 | ❌ (in-memory ring buffers) |
| PPG Features (aggregated) | 17 | ✅ `ppg_features` (every ~20s) |
| Patient Risk Profile | 19 | ✅ (versioned audit trail) |
| ACVPU Assessment | 7 | ✅ |
| Food Tracking | 7 | ✅ |
| Medicine Tracking | 7 + 6 computed | ✅ |
| Schedule Config | 2 (JSON) | ✅ |
| Sensor Events | 4 | ✅ |
| Clinical Events | 7 | ✅ `clinical_events` |
| AI Inputs | 3 | ❌ (ephemeral) |
| **Total** | **~120** | |

### Notes

- **PPG metrics** are now persisted in `ppg_features` as **aggregated windows** (mean/min/max every ~20s). The raw 100 Hz waveform is still real-time only (too large to store continuously).
- **Clinical events** are manually logged — there is no automated event detection yet. These provide ground-truth labels for retrospective validation of the deterioration risk score.
- The **deterioration risk score** itself is computed live and displayed in the Early Warning tab but not stored in the DB (it can be recomputed from `ppg_features` + `readings` at any time).
