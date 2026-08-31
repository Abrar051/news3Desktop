# Machine Learning Opportunities for NEWS2+

## Overview

This document surveys machine learning approaches that can be integrated into
the NEWS2+ monitoring dashboard for predicting vital signs, NEWS2 scores, and
clinical deterioration events.  It is separate from the existing
`PREDICT_PREVENT_PLAN.md` (which is purely rule-based and uses only linear
regression slopes).

All approaches below are evaluated for feasibility on a **Raspberry Pi 5**
(quad-core ARM Cortex-A76, 8 GB RAM) using the existing SQLite data store
(~17k–86k readings/day at 1–5 second logging intervals).

---

## 1. Current Data Landscape

### Available features for training

| Category | Features | Update rate | Table |
|----------|----------|-------------|-------|
| **Vitals** | HR, SpO₂, RR, Temp, Systolic BP | 1–4 s | `readings` |
| **NEWS2** | 7 sub-scores + total + clinical risk | Every log interval (1–5 s) | `readings` |
| **PPG-derived** | RMSSD, SDNN, pNN50, PI, morphology, quality, PPG-RR | 20 s aggregated windows | `ppg_features` |
| **Environmental** | Humidity, pressure, ambient temp | 20 Hz (BME280) | `readings` |
| **Patient profile** | Age, sex, BMI, smoking, alcohol, exercise, conditions, cholesterol, glucose, HbA1c | Static (manual entry) | `patient_profile` |
| **Medicine adherence** | Taken/late/missed/pending counts per day | Daily | `medicine_log` |
| **Clinical events** | Event type, label, confidence, risk snapshot | On demand | `clinical_events` |
| **Risk scores** | DRS 0–100 + component breakdown + drivers | Every ~7 s | `risk_scores` |
| **ACVPU** | Consciousness assessment history | On demand | `assessments` |

### Data volume estimates

| Timescale | Readings | Useful for |
|-----------|----------|------------|
| 1 hour | ~720–3,600 rows | Very short-term prediction |
| 24 hours | ~17k–86k rows | Daily pattern learning |
| 7 days | ~120k–600k rows | Weekly pattern + circadian rhythm |
| 30 days | ~500k–2.5M rows | Minimum for seasonal models |

The DB currently retains **7 days** by default (`DATA_RETENTION_DAYS=7`).
For ML training, this should be extended to 30+ days or historical data
should be archived separately.

---

## 2. Feasibility on Raspberry Pi 5

| Constraint | RPi 5 capability | ML implication |
|------------|-----------------|----------------|
| CPU | 4× Cortex-A76 @ 2.4 GHz | Can run inference for small models (<10M params). Training is possible for classical models; deep learning training needs export to a desktop/server. |
| RAM | 8 GB (this unit) | Comfortable for models up to ~50M parameters at inference time. Batch training limited by dataset size in memory. |
| Storage | microSD (this unit) | Fast enough for on-disk datasets up to a few GB. Consider external SSD for larger datasets. |
| GPU | None (CPU only) | No CUDA. ONNX Runtime with CPU execution provider works. CTranslate2 (used by faster-whisper) also works. |
| Power | 15 W peak | 24/7 training feasible; inference is negligible. |
| Python | 3.13 with numpy, pandas, matplotlib | Full scikit-learn, XGBoost, LightGBM, ONNX Runtime, PyTorch (CPU-only) all available via pip. |

**Bottom line:** Inference for small-to-medium models runs fine on RPi 5.
Training of classical ML models (scikit-learn, XGBoost) works directly on-device.
Training of deep learning models should be done on a more powerful machine,
with the trained model exported to ONNX for RPi inference.

---

## 3. ML Approaches by Category

### 3.1 Classical Time-Series Forecasting

These models forecast the next N values of a single vital sign or NEWS2 score.
All run comfortably on RPi 5 for both training and inference.

#### ARIMA / SARIMA
- **What it is:** Autoregressive Integrated Moving Average. SARIMA adds seasonality.
- **Why it fits:** Vital signs have autocorrelation (a reading depends on recent
  readings). HR, SpO₂, and NEWS2 all exhibit short-term temporal structure.
- **Input:** Univariate time series (e.g., last 100 HR readings at 5 s intervals).
- **Output:** Next K readings with confidence intervals.
- **Pros:** Well-understood, interpretable, confidence intervals built-in, fast.
- **Cons:** Univariate only (can't use SpO₂ to help predict HR). Needs manual
  parameter tuning (p, d, q). Assumes linear relationships.
- **RPi fit:** Excellent. `statsmodels` provides ARIMA/SARIMA. Training on
  1k–10k points takes <1 second.
- **Use cases:**
  - Predict NEWS2 total 15 min, 30 min, 1 h ahead
  - Predict HR trend for Early Warning soft thresholds
  - Forecast SpO₂ trajectory on O₂ therapy

#### Prophet (Meta)
- **What it is:** Decomposable time series model (trend + seasonality + holidays).
- **Why it fits:** Vitals have daily seasonality (circadian rhythm). Prophet
  handles missing data gracefully.
- **Input:** Timestamp + value pairs.
- **Output:** Forecast with uncertainty intervals.
- **Pros:** Handles missing data well, automatic seasonality detection,
  interpretable components, robust to outliers.
- **Cons:** Heavier than ARIMA (~100 MB for the Stan backend). Overkill for
  short-horizon predictions. Bayesian — slower inference.
- **RPi fit:** Workable but heavy. Better suited for daily/weekly pattern
  analysis than real-time forecasting.

#### Exponential Smoothing (Holt-Winters)
- **What it is:** Weighted moving average with trend and seasonal components.
- **Why it fits:** Very lightweight. Good for smoothing noisy sensor data
  and short-horizon forecasting.
- **Pros:** Extremely fast, no training needed (online updates), interpretable.
- **Cons:** Only captures exponential trends. No external regressors.
- **RPi fit:** Excellent. Can run on every new reading with near-zero latency.

#### Recommendation
Start with **ARIMA** for univariate forecasting. It's fast, interpretable,
and already well-supported in Python statsmodels. Use Holt-Winters for
real-time smoothing in the UI. Add Prophet later for long-range pattern
discovery if circadian patterns emerge in the data.

---

### 3.2 Tree-Based Regression

These models predict a target (like "NEWS2 score in 30 minutes") from a
feature vector built from recent vital signs, trends, and patient profile.
They handle multivariate inputs and nonlinear relationships.

#### XGBoost
- **What it is:** Gradient-boosted decision trees. Industry standard for
  tabular data.
- **Input features you could build:**
  - Last 10 HR, SpO₂, RR, Temp, BP values (lagged features)
  - Rolling means (1 min, 5 min, 15 min, 1 h) for each vital
  - Rolling standard deviations (volatility)
  - First differences (velocity) and second differences (acceleration)
  - Current NEWS2 sub-scores and total
  - Time of day (hour) for circadian patterns
  - Patient profile (age, BMI, smoking, conditions as one-hot)
  - Recent medicine adherence %
  - Latest PPG features (RMSSD, PI, quality)
- **Output:** Predicted NEWS2 at t+30min, t+1h, t+2h. Or: predicted HR, SpO₂, etc.
- **Pros:** Handles missing values, nonlinear interactions, feature importance
  built-in, very fast inference, small model size (<1 MB typical).
- **Cons:** Needs feature engineering. Doesn't natively handle sequences as
  well as RNNs. Can overfit with small datasets.
- **RPi fit:** Excellent. `xgboost` is pip-installable, inference is <1 ms per
  prediction. Training on ~50k rows with ~100 features takes seconds.

#### LightGBM
- **What it is:** Microsoft's gradient boosting framework. Faster training than
  XGBoost, slightly different tree growth strategy (leaf-wise vs level-wise).
- **Pros:** Faster training than XGBoost, lower memory, handles categorical
  features natively.
- **Cons:** Can overfit on small datasets more easily than XGBoost.
- **RPi fit:** Excellent. Very lightweight inference.

#### Random Forest
- **What it is:** Ensemble of decision trees trained on random subsets.
- **Pros:** Very robust to overfitting, no hyperparameter tuning needed
  for reasonable results, handles mixed data types.
- **Cons:** Larger model size than boosted trees (100 trees × depth = MBs).
  Slower inference than single XGBoost model.
- **RPi fit:** Good. `scikit-learn` RandomForest works fine. Slightly heavier
  than XGBoost at inference but still fast.

#### Recommendation
**XGBoost** is the best starting point for multivariate prediction. Build a
flat feature table from the last 1 hour of readings + patient profile, then
train to predict NEWS2 at t+30min. Feature importance will tell you which
signals matter most.

---

### 3.3 Deep Learning for Sequence Modeling

These models learn temporal patterns directly from raw sequences of vital
signs without manual feature engineering. They're more powerful but heavier.

#### LSTM (Long Short-Term Memory)
- **What it is:** Recurrent neural network designed for long sequences.
- **Input:** Sequence of shape `(batch, timesteps, features)` — e.g., last 128
  readings × 7 vital signs.
- **Output:** Predicted NEWS2 at a future horizon, or next N readings of all vitals.
- **Architecture for this use case:**
  ```
  Input: (128 timesteps, 7 features)
    → LSTM(64 units, return_sequences=True)
    → Dropout(0.2)
    → LSTM(32 units)
    → Dense(16, ReLU)
    → Dense(1)  ← NEWS2 score at t+30min
  ```
  Total params: ~30k–50k. Very small, runs fast on RPi.
- **Pros:** Learns long-range dependencies, handles multivariate sequences
  naturally, small model when kept simple.
- **Cons:** Training needs GPU for speed (but fine on CPU for small models
  with small datasets). Sequential — can't parallelise over timesteps.
- **RPi fit:** Inference is fine for small LSTMs (<100k params). Training
  on-device is possible for small datasets but slow.

#### GRU (Gated Recurrent Unit)
- **What it is:** Simplified LSTM with fewer gates, often similar performance.
- **Pros:** Fewer parameters than LSTM (~25% smaller), faster training.
- **Cons:** Slightly less expressive on very long sequences.
- **RPi fit:** Slightly better than LSTM for RPi due to smaller size.

#### TCN (Temporal Convolutional Network)
- **What it is:** 1D dilated convolutions over time. Parallel over timesteps
  (unlike LSTM/GRU which are sequential).
- **Pros:** Faster training than LSTM (parallel convolutions), stable gradients,
  flexible receptive field via dilation.
- **Cons:** More parameters for equivalent receptive field. Fixed input length.
- **RPi fit:** Good. Faster inference than LSTM for same task.

#### Transformer (Time-Series)
- **What it is:** Self-attention over time steps. Captures global dependencies.
- **Pros:** State-of-the-art for long sequences. Can attend to any point in
  the sequence directly.
- **Cons:** Quadratic in sequence length (`O(n²)`). Overkill for vital sign
  sequences (which are typically 100–500 steps). Needs more data to train
  effectively.
- **RPi fit:** Marginal. Even small transformers (4 layers, 4 heads) have
  ~200k+ params. Inference is fine; training needs a GPU. Probably overkill
  for this use case unless you have months of data.

#### Recommendation
A small **GRU** or **LSTM** (30k–80k params) is the sweet spot. It learns
temporal patterns directly from raw vital sign sequences, has enough capacity
to model physiological dynamics, and runs inference in <10 ms on RPi 5.
Export to ONNX for deployment.

---

### 3.4 Classification Approaches

Instead of regressing the exact NEWS2 score, we can classify the risk level
or predict deterioration events.

#### Binary Classification: "Will NEWS2 ≥ 5 in the next hour?"
- **Model:** XGBoost classifier or small MLP
- **Features:** Same feature table as regression
- **Output:** Probability of crossing the medium-risk threshold
- **Why useful:** This directly answers the clinical question: "Should I
  increase monitoring?"

#### Multi-class Classification: Risk Band Prediction
- **Classes:** Low (NEWS2 0–4), Medium (5–6), High (7+)
- **Model:** XGBoost or LightGBM with `multi:softmax`
- **Output:** Probability distribution over the 3 risk bands at t+1h

#### Event Prediction: "Will a deterioration alert fire in the next 30 min?"
- **Target:** The `auto_flag` events in `clinical_events` table
- **Model:** XGBoost binary classifier
- **Features:** Lagged vitals + PPG features + risk score history
- **Challenge:** Event labels are sparse (few deterioration events).
  May need synthetic oversampling (SMOTE) or cost-sensitive training.

#### Recommendation
Start with **XGBoost binary classification** for "NEWS2 ≥ 5 in 1 hour."
This is the most clinically actionable question and has balanced-enough
classes for reasonable training.

---

### 3.5 Multi-Step Forecasting (Joint Prediction of All Vitals)

Predict the next N values of ALL vital signs simultaneously. This captures
physiological coupling (e.g., HR and SpO₂ move together).

#### Vector Autoregression (VAR)
- **What it is:** Multivariate ARIMA — each variable depends on its own past
  AND the past of all other variables.
- **Pros:** Captures cross-variable dependencies. Interpretable Granger
  causality tests. Fast on small numbers of variables.
- **Cons:** Parameter count grows quadratically with number of variables.
  Assumes linear relationships.
- **RPi fit:** Good for 5–7 variables with short history windows.

#### Seq2Seq LSTM
- **What it is:** Encoder LSTM reads the input sequence, decoder LSTM generates
  the forecast sequence.
- **Input:** Last 128 readings of 7 vitals.
- **Output:** Next 36 readings (30 min at 5 s intervals) of all 7 vitals.
  Or a simplified version: next 6 readings (5 min, 15 min, 30 min, 1 h, 2 h, 4 h).
- **Pros:** Learns joint dynamics. Can forecast variable-length horizons.
- **Cons:** More complex to train. Teacher forcing during training, error
  accumulation during inference.
- **RPi fit:** Feasible with a small model (<200k params).

#### Recommendation
Start with **VAR** for joint short-horizon forecasting. It's interpretable
and fast. Only graduate to Seq2Seq if VAR proves insufficient.

---

## 4. Specific Prediction Targets

### 4.1 NEWS2 Score Prediction

**Why:** NEWS2 is the most clinically meaningful summary. Predicting it gives
clinicians a lead time to intervene before the score actually rises.

| Horizon | Clinical value | Recommended model |
|---------|---------------|-------------------|
| 5 min | Trend confirmation | Holt-Winters exponential smoothing |
| 15 min | Early warning | ARIMA on NEWS2 history |
| 30 min | "Should I check the patient?" | XGBoost with vitals + PPG + profile features |
| 1 hour | "Should I escalate?" | XGBoost or GRU with full feature set |
| 2 hours | "What's the trajectory?" | LSTM on raw vital sign sequences |
| 4+ hours | Strategic planning | Prophet for trend + seasonality decomposition |

**Feature engineering for 30 min NEWS2 prediction (XGBoost):**
```
Time-based:
  - Hour of day (0-23)
  - Minutes since midnight
  
Lagged vitals (last 60 readings at 5 s intervals → 5 min history):
  - HR: mean, std, min, max, last, slope
  - SpO₂: mean, std, min, max, last, slope
  - RR: mean, std, min, max, last, slope
  - Temp: mean, std, last, slope
  - Systolic BP: last (manual, infrequent)
  
Derived:
  - Current NEWS2 total + all 7 sub-scores
  - Current deterioration risk score (0–100)
  - RMSSD (latest from ppg_features)
  - Perfusion Index (latest)
  - Signal quality (latest)
  - RR disagreement (PPG-RR vs BME280-RR)
  
Patient profile (static):
  - Age, BMI, smoking status (one-hot), exercise days/week
  - Diabetes (bool), hypertension (bool), COPD (bool) from conditions JSON
  - Total cholesterol, HDL, LDL, fasting glucose, HbA1c
  
Adherence:
  - Today's medicine adherence %
  
Target:
  - NEWS2 total at t + 1800 seconds (30 min from last reading timestamp)
```

### 4.2 Heart Rate Prediction

**Why:** HR is the most dynamic vital sign and often the first to change in
deterioration (tachycardia in sepsis, bradycardia in vagal episodes).

| Horizon | Use case | Model |
|---------|----------|-------|
| 1–5 min | Immediate trend | Exponential smoothing (no training needed) |
| 15–60 min | Early sepsis detection, post-exercise recovery | ARIMA or XGBoost |
| 1–6 hours | Circadian rhythm analysis | Prophet |

**Additional features specific to HR:**
- Recent HRV metrics (RMSSD, SDNN) — autonomic tone
- Perfusion Index trend — vasoconstriction/dilation
- Temperature trend — fever → tachycardia
- Recent medicine doses (beta blockers lower HR, bronchodilators raise HR)

### 4.3 SpO₂ Prediction

**Why:** SpO₂ deterioration can be rapid and is the hardest vital to rescue
once it drops. Predicting SpO₂ decline gives lead time for O₂ therapy adjustment.

| Horizon | Use case | Model |
|---------|----------|-------|
| 5–15 min | O₂ weaning safety check | ARIMA |
| 30–60 min | Early desaturation warning | XGBoost with RR + HR coupling |

**Additional features specific to SpO₂:**
- Current O₂ delivery status (air vs. supplemental)
- Respiratory rate trend (rising RR + falling SpO₂ = impending failure)
- HR trend (compensatory tachycardia)
- Breath detection pattern (regular vs. irregular)
- PPG signal quality (poor quality masks true SpO₂)

### 4.4 Respiratory Rate Prediction

**Why:** RR is the most sensitive indicator of clinical deterioration and
the most frequently missed in manual assessments.

**Key features:** Breath detector state, humidity trend, PPG-derived RR
cross-check, ACVPU status (depressed consciousness → respiratory depression).

### 4.5 Joint Deterioration Event Prediction

**Why:** The ultimate clinical question — "Will this patient need escalation?"

**Target:** Binary label — any of these within the next 2 hours:
- NEWS2 ≥ 7 (high risk)
- Deterioration risk score ≥ 75
- `auto_flag` event in clinical_events

**Model:** XGBoost classifier trained on all available features.

**Challenge:** This is an imbalanced classification problem. Most of the
time, patients are stable. Mitigations:
- Use `scale_pos_weight` in XGBoost
- SMOTE for synthetic minority oversampling
- Use precision-recall AUC instead of ROC-AUC for evaluation
- Set a low decision threshold (prioritise recall over precision for safety)

---

## 5. Training Strategy

### Phase 1: Offline Training (Desktop/Server)
1. Export historical data from the RPi SQLite DB (CSV dump via History tab).
2. Build feature engineering pipeline in Python (pandas).
3. Train models on a laptop/server with GPU available.
4. Evaluate with time-series cross-validation (walk-forward split, not random).
5. Export trained model to ONNX format (framework-neutral, fast inference).

### Phase 2: On-Device Inference (Raspberry Pi)
1. Load ONNX model at app startup.
2. Run feature engineering on each log cycle (1–5 s).
3. Every N cycles (e.g., every 30 s), run inference to update predictions.
4. Display predictions in the Early Warning tab + send via Telegram.
5. Log predictions to DB for later accuracy tracking.

### Phase 3: Continuous Learning (Optional, Advanced)
1. Periodically retrain on new data (weekly batch).
2. Compare prediction accuracy of old vs. new model.
3. Auto-deploy new model if accuracy improves significantly.
4. Track concept drift (patient condition changes over time).

### Data Retention for ML
The current 7-day retention is insufficient for ML training. Options:
- **Option A:** Extend `DATA_RETENTION_DAYS` to 30 or 90 days.
- **Option B:** Add a separate `ml_training_data` table that stores aggregated
  features (hourly stats) indefinitely while raw readings still expire.
- **Option C:** Export daily CSV archives to external storage, train offline.

Option B is the best balance for RPi storage constraints.

---

## 6. Integration Architecture

```
                               ┌──────────────────────────┐
                               │   ONNX Runtime (CPU)      │
                               │   Loaded model (XGBoost   │
                               │   or small LSTM)          │
                               └──────────┬───────────────┘
                                          │
                    ┌─────────────────────┤
                    │                     │
    ┌───────────────┴──────────┐  ┌──────┴──────────────┐
    │  Feature Pipeline        │  │  Model Registry     │
    │  (build_feature_table()) │  │  - version          │
    │  - lagged vitals         │  │  - accuracy metrics │
    │  - rolling stats         │  │  - last trained     │
    │  - patient profile       │  │  - prediction log   │
    │  - PPG features          │  │                     │
    └───────────┬──────────────┘  └────────────────────┘
                │
    ┌───────────┴──────────────────────────────────────┐
    │  Predictions (every 30 s)                         │
    │  - NEWS2 at t+30min, t+1h, t+2h                  │
    │  - HR, SpO₂, RR forecasts                         │
    │  - Deterioration probability (0–1)                │
    │  - Confidence intervals                           │
    └───────────┬──────────────────────────────────────┘
                │
    ┌───────────┴──────────┬──────────────────┬────────┐
    │  Early Warning Tab    │  Telegram Bot    │  DB    │
    │  - Prediction chart   │  - "Predicted    │  Log   │
    │  - Trend arrow        │    NEWS2≥5 in    │        │
    │  - Confidence band    │    45 min" alert │        │
    └───────────────────────┴──────────────────┴────────┘
```

### New modules to create:
```
app/
├── ml/
│   ├── __init__.py
│   ├── feature_builder.py       # Flat feature table from raw data
│   ├── model_registry.py        # Load/manage ONNX models
│   ├── predictor.py             # Run inference, format predictions
│   └── evaluation.py            # Accuracy tracking, drift detection
├── models/                       # Trained model files (ONNX)
│   └── news2_xgboost_30min.onnx
```

### New DB table:
```sql
CREATE TABLE ml_predictions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    model_name TEXT NOT NULL,
    model_version TEXT,
    target TEXT NOT NULL,           -- "news2_30min", "hr_15min", etc.
    predicted_value REAL,
    confidence_lower REAL,
    confidence_upper REAL,
    input_features_json TEXT,       -- snapshot of features used
    inference_time_ms REAL,
    UNIQUE(timestamp, model_name, target)
);
```

---

## 7. Evaluation Approach

### Time-Series Cross-Validation
Random train/test splits are **invalid** for time series (future data leaks
into training). Use **walk-forward validation**:

```
Train on days 1–7  →  Test on day 8
Train on days 1–8  →  Test on day 9
Train on days 1–9  →  Test on day 10
...
```

### Metrics

| Task | Primary metric | Secondary |
|------|---------------|-----------|
| NEWS2 regression | MAE (Mean Absolute Error) | RMSE, R² |
| Vital sign regression | MAE in native units | MAPE (Mean Abs % Error) |
| Risk band classification | Weighted F1 | Confusion matrix |
| Deterioration event | Precision-Recall AUC | Sensitivity at 90% specificity |

### Baseline Comparison
Always compare ML model against simple baselines:
- **Persistence forecast:** "tomorrow = today" (NEWS2 stays the same)
- **Linear trend:** "continue the current slope"
- **Clinical mean:** "predict the population average for this age/condition"

If the ML model doesn't beat persistence by a meaningful margin, it's not
adding value.

### Minimum viable performance targets

| Prediction | Target MAE | Rationale |
|------------|-----------|-----------|
| NEWS2 at 30 min | ≤ 1.0 points | Clinical significance threshold |
| NEWS2 at 1 h | ≤ 1.5 points | Acceptable for early warning |
| HR at 30 min | ≤ 5 BPM | Within normal HR variability |
| SpO₂ at 30 min | ≤ 2% | Within sensor accuracy range |
| Deterioration event (2 h) | AUPRC ≥ 0.30 | Low bar — sparse events, high value if caught |

---

## 8. Recommended Implementation Path

### Stage 1: Foundation (1–2 weeks)
- [ ] Extend `DATA_RETENTION_DAYS` to 30 for ML training data
- [ ] Build `app/ml/feature_builder.py` — flat feature table from existing DB queries
- [ ] Implement persistence forecast + linear trend baselines
- [ ] Add forecast chart to Trend Analysis tab (baseline only for now)
- [ ] Set up walk-forward validation harness

### Stage 2: Classical ML (2–3 weeks)
- [ ] Train XGBoost for NEWS2 at t+30min (offline on desktop)
- [ ] Export to ONNX, load on RPi
- [ ] Integrate predictions into Early Warning tab
- [ ] Log predictions to `ml_predictions` table
- [ ] Evaluate accuracy over 1 week of live data
- [ ] Train XGBoost classifiers for deterioration event prediction

### Stage 3: Deep Learning (3–4 weeks)
- [ ] Build GRU/LSTM sequence model in PyTorch
- [ ] Train on exported historical data
- [ ] Export to ONNX
- [ ] Compare against XGBoost — use whichever performs better
- [ ] Add multi-step forecasting (predict full vital signs trajectory)

### Stage 4: Productionisation (2–3 weeks)
- [ ] Telegram alerts: "Predicted NEWS2 ≥ 5 in ~45 minutes"
- [ ] Prediction accuracy dashboard
- [ ] Model version management
- [ ] Automated weekly retraining (if enough new data)
- [ ] Concept drift monitoring

---

## 9. Dependencies to Add

```
# requirements-ml.txt (optional, not required for core app)
xgboost>=2.0              # Gradient-boosted trees
lightgbm>=4.0             # Alternative gradient boosting
scikit-learn>=1.3         # Random Forest, metrics, preprocessing
statsmodels>=0.14         # ARIMA/SARIMA
onnxruntime>=1.16         # ONNX model inference (CPU)
skl2onnx>=1.15            # Convert scikit-learn/XGBoost models to ONNX
prophet>=1.1              # Facebook Prophet (optional, heavy)
torch>=2.0                # PyTorch for LSTM/GRU (CPU-only on RPi)
```

All of these are pip-installable on Raspberry Pi 5 (ARM64). PyTorch has
official ARM64 wheels. ONNX Runtime has ARM64 builds via piwheels.

---

## 10. Risks and Limitations

1. **Small historical dataset:** If the patient has only been monitored for
   days, there's not enough data to learn individual patterns. Transfer
   learning from population models may be needed.

2. **Regulatory status:** Any ML-based prediction is EXPLORATORY and must
   carry the same disclaimer as the current deterioration risk score —
   "not a clinical diagnostic tool, no validated ground truth."

3. **Concept drift:** A patient's physiology changes over time (recovery,
   new medications, new conditions). Models trained on last week's data
   may not reflect this week's patient state. Regular retraining is essential.

4. **False reassurance:** A model predicting "stable" when the patient is
   actually deteriorating is worse than no model at all. Set alert
   thresholds conservatively.

5. **Overfitting to simulation data:** Training on `--simulate` mock data
   will NOT generalise to real patients. Must train on real sensor data
   from actual monitoring sessions.

6. **Single patient:** Unlike hospital-wide systems, this dashboard monitors
   ONE patient. The model learns that specific patient's patterns. This is
   both a strength (personalised) and a weakness (no population priors).

---

*Document created 2026-08-09. To be updated as ML features are implemented.*
