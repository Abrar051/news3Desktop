# Ethical Considerations — Synthetic PPG Waveform Generation

## Purpose of This Document

This document addresses the ethical, clinical, and regulatory implications of
generating **synthetic photoplethysmogram (PPG) waveforms** from scalar vital
signs in the NEWS2+ patient monitoring dashboard.

The `PPGReconstructor` class in `app/utils/ppg_analysis.py` can produce
physiologically plausible PPG traces from clinical parameters such as heart
rate, blood pressure, age, SpO₂, and perfusion index. This capability raises
important questions about authenticity, transparency, and responsible use
that every developer, clinician, and researcher working with this code should
understand.

---

## What the System Does

Given scalar inputs (HR, BP, SpO₂, age, perfusion index), the reconstructor
generates a **synthetic** IR and Red photodiode signal that:

1. **Looks realistic** — the 4-Gaussian pulse model produces the
   characteristic systolic peak, dicrotic notch, reflection bump, and
   diastolic decay seen in real PPG traces.

2. **Is physiologically parameterized** — the waveform morphology adapts to
   the input parameters:
   - Higher BP → taller, sharper systolic peak
   - Older age → broader peak, shallower notch (arterial stiffening)
   - Lower perfusion → smaller AC amplitude
   - Lower SpO₂ → altered Red/IR channel ratio

3. **Is clearly labelled** — every generated buffer carries `source:
   "synthetic"` or `"derived"` metadata, and the UI displays LIVE / DERIVED /
   SIMULATED badges.

**Crucially, the waveform is NOT measured from the patient.** It is a
mathematical model driven by the same scalar vitals that appear on the
dashboard cards. The waveform adds no new clinical information — it only
visualises what is already known in a different form.

---

## Why This Exists

The synthetic PPG capability serves three legitimate purposes:

| Purpose | Rationale |
|---------|-----------|
| **Development & testing** | Enables full-stack integration testing of the PPG pipeline (sensor → registry → analysis → display) without requiring physical hardware. |
| **Demonstration & training** | Allows the system to show a complete, moving PPG waveform during demonstrations, even when only a Modbus MAX30102 (scalar HR/SpO₂ only) is connected. |
| **Fallback resilience** | Provides visual continuity in the Cardiovascular tab when the direct I2C MAX30102 is absent or disconnected, preventing "blank screen" confusion. |

---

## Risks

### 1. Mistaking Synthetic Data for Real Physiological Data

A clinician viewing the PPG waveform tab or the cardiovascular metrics derived
from it might assume the waveform is a direct measurement from the patient.
The UI mitigates this with mode badges (LIVE / DERIVED / SIMULATED), but:

- Badges can be overlooked in a busy clinical environment.
- "DERIVED" is an ambiguous term — it means "synthetic waveform driven by
  real HR", which is not immediately obvious.
- The waveform *looks* convincing, especially with noise and respiratory
  wander added.

**Mitigation**: The DERIVED and SIMULATED badges use amber/orange text
(`#F57C00`), a colour conventionally associated with "caution" in clinical
UI design. The LIVE badge uses green (`#00E676`). This colour coding creates
an intuitive distinction.

### 2. Clinical Decision-Making Based on Synthetic Waveform Morphology

A clinician might attempt to read the synthetic waveform for diagnostic
features — e.g., "the dicrotic notch looks shallow, is there arterial
stiffness?" — not realising the notch depth was *parameterized from the same
vitals they already have*. This creates a **circular reasoning** risk:
the waveform reflects the inputs, so it cannot independently confirm them.

**Mitigation**: The system should never present PPG-derived metrics (HRV,
morphology, etc.) from synthetic data as independent clinical findings. The
Cardiovascular tab already uses the `source` field to distinguish data
provenance.

### 3. Training Data Contamination

If synthetic PPG data were inadvertently mixed with real PPG data in training
datasets for machine learning models, the resulting models would learn the
4-Gaussian parameterization rather than true PPG physiology. This is a form
of **data leakage** that could degrade model performance in clinical
deployment.

**Mitigation**: All synthetic data carries unambiguous metadata (`source`
field, `params_used` dict). Database logging should preserve this provenance
information.

### 4. Over-Reliance on Visual Continuity

The synthetic fallback ensures the waveform display never goes blank, which
could mask a genuine sensor disconnection. A clinician who glances at the
waveform and sees movement might assume the sensor is working, when in fact
the Modbus sensor (providing HR) is working but the raw I2C sensor (providing
actual waveform) is not.

**Mitigation**: The DERIVED badge indicates this state. Additional training
or in-app guidance should educate users on the badge meanings.

---

## Design Principles

The `PPGReconstructor` was built with these principles:

1. **Transparency by default** — every generated buffer carries provenance
   metadata. The UI always shows the current data source.

2. **No false precision** — the waveform is generated at 100 Hz, but this
   does not imply 100 Hz of clinical information. The underlying HR is still
   a 0.25 Hz scalar from the Modbus sensor.

3. **Graceful degradation** — when no clinical parameters are available,
   the model falls back to baseline (healthy 30-year-old) morphology rather
   than failing or producing nonsensical output.

4. **Reproducibility** — the reconstructor accepts an optional `seed`
   parameter, making synthetic data generation deterministic for testing.

5. **Separation of concerns** — the reconstructor (`PPGReconstructor`) is
   separate from the analyser (`PPGProcessor`). Synthetic data goes through
   the same analysis pipeline as real data, making it easy to audit what
   happens to synthetic data at each stage.

---

## Regulatory Context

### UK / NHS Context (MHRA)

The NEWS2+ dashboard is a **clinical decision support tool**, not a medical
device that makes diagnoses. Under MHRA guidance, software that *displays*
vital signs and computes standardised scores (NEWS2) is lower-risk than
software that *interprets* or *recommends* clinical actions.

The synthetic PPG feature adds a visualisation layer on top of already-
displayed vital signs. It does not introduce new clinical parameters or
recommendations. However:

- If the Cardiovascular tab's PPG-derived metrics (HRV, morphology) were
  ever used to guide treatment, the synthetic data path would need formal
  validation against real PPG data.
- The DERIVED/SIMULATED badges should be considered part of the clinical
  UI labelling requirements under **MHRA's Human Factors guidance**.

### FDA / US Context

Under FDA guidance for Clinical Decision Support (CDS) software, the
synthetic PPG feature would likely fall under **unenforced discretion**
if it:
1. Displays the synthetic nature clearly (✓ — badges present)
2. Does not make independent clinical recommendations (✓ — only displays)
3. Is intended for use by trained healthcare professionals (✓ — NEWS2 context)

### EU Medical Device Regulation (MDR)

If the software were classified as a medical device under EU MDR, the
synthetic PPG generation would need to be documented in the **technical
file** under software verification and validation, with specific attention
to the synthetic data path and its labelling.

---

## Responsible Use Guidelines

### For Developers

- **Never remove or hide the source badges** (LIVE / DERIVED / SIMULATED).
  They are a safety feature, not a cosmetic element.
- **Preserve provenance metadata** in all data pipelines. The `source` and
  `params_used` fields should propagate through logging, export, and any
  downstream analysis.
- **Test with both paths** — ensure the system behaves correctly with LIVE,
  DERIVED, and SIMULATED data.
- **Document parameterization assumptions** — if the pulse model formula
  changes, update this document and the docstrings in `PPGReconstructor`.
- **Do not train ML models on synthetic data** without explicit labelling
  and careful evaluation of the impact on model performance.

### For Clinicians & Researchers

- **Trust the numbers, not the waveform.** The PPG trace on screen is a
  visualisation — the NEWS2 score, vital sign cards, and trends are the
  clinically validated outputs.
- **Check the badge.** Green LIVE means a real PPG sensor is connected.
  Orange DERIVED or SIMULATED means the waveform is computer-generated.
- **Do not make clinical decisions based on waveform morphology** from
  DERIVED or SIMULATED data. The notch depth, upstroke slope, etc. are
  parameterized from the same vitals you can already see.
- **If in doubt, verify with a real sensor.** The system supports direct
  I2C MAX30102 connection for genuine PPG waveform capture.

### For Patients & the Public

- The PPG waveform shown on the dashboard is either:
  - A **real measurement** from a light-based finger sensor (LIVE), or
  - A **computer-generated visualisation** based on the patient's heart
    rate and other vitals (DERIVED/SIMULATED).
- In both cases, the **numerical values** (heart rate, oxygen level,
  NEWS2 score) are what matter clinically.
- No clinical decisions should be based solely on how the waveform *looks*.

---

## Data Provenance Tracking

The system tags all data with provenance information:

| Field | Values | Meaning |
|-------|--------|---------|
| `source` | `"live"` | Real I2C MAX30102 FIFO data. Direct photodiode readout. |
| `source` | `"derived"` | Synthetic PPG generated from real HR (from Modbus MAX30102). Pulse timing is real; pulse shape is modelled. |
| `source` | `"synthetic"` | Fully synthetic. No sensor input. Used when HR is also unavailable. |
| `params_used` | dict | Records the exact clinical parameters fed to the reconstructor. Enables audit and reproducibility. |

**Recommendation**: Future versions should write the `source` field to the
SQLite database (`readings` or a new `waveform_sessions` table) so that
historical data provenance can be audited.

---

## Comparison with Real PPG Data

| Aspect | Real MAX30102 I2C | Synthetic (PPGReconstructor) |
|--------|-------------------|------------------------------|
| Pulse timing | Actual cardiac cycles | Driven by HR scalar + optional HRV model |
| Pulse morphology | Patient's actual waveform | Parameterized from vitals (BP, age, PI) |
| Noise | Real photodetector noise, ambient light, motion | Gaussian noise model + respiratory wander |
| Dicrotic notch | Real aortic valve closure | Parameterized by age factor |
| Clinical value | Genuine PPG for analysis | Visualisation only — no new clinical information |
| Artifact handling | Real motion artifacts | No artifacts (only modelled noise) |

**The synthetic model will never capture:**
- Arrhythmias (unless explicitly modelled)
- Ectopic beats
- Motion artifacts from patient movement
- Ambient light interference
- Individual anatomical variation in vasculature
- Pathological waveform shapes (e.g., pulsus paradoxus, pulsus alternans)

---

## Future Considerations

1. **Real-time HRV feed**: If the Modbus sensor evolves to provide
   beat-to-beat intervals, the synthetic model could use real IBI timing
   while still modelling the pulse shape. This would narrow the gap between
   DERIVED and LIVE.

2. **Multi-wavelength models**: Current implementation models IR and Red
   channels. A future Green-channel model (for reflectance PPG at the wrist)
   would require different DC/AC baselines and a different pulse morphology.

3. **Pathological waveform library**: A library of parameterized pathological
   waveforms (atrial fibrillation irregularity, pulsus paradoxus in asthma,
   etc.) could make the synthetic data more useful for training and testing.

4. **Validation study**: A formal comparison of synthetic PPG morphology
   against a clinical PPG dataset (e.g., MIMIC-III, PPG-BP database) to
   quantify how well the 4-Gaussian model approximates real human PPG across
   age, BP, and perfusion ranges.

5. **Provenance in the database**: Extend the SQLite schema to store the
   `source` field with each reading, enabling retrospective audit of which
   readings used real vs. synthetic PPG data.

---

## Summary

The synthetic PPG reconstructor is a **development and demonstration tool**
that produces physiologically plausible visualisations from scalar vital
signs. It is designed with transparency as a core principle — every generated
sample carries provenance metadata, and the UI clearly distinguishes LIVE,
DERIVED, and SIMULATED data.

Used responsibly, it enables testing, training, and interface continuity
without misleading clinicians or patients about what is real and what is
modelled.

**The waveform tells you what you already know. The numbers are what matter.**

---

*Document version 1.0 — 2026-07-22*
*Maintainer: NEWS2+ development team*
*Review cadence: re-assess whenever the pulse model parameterization changes*
