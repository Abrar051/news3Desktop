"""PPG Agent — reverse-engineers PPG metrics from available clinical parameters.

Until a bare MAX30102 breakout is connected to the I²C bus, this agent
synthesises physiologically plausible PPG waveforms from whatever data is
available and produces the full suite of PPG-derived metrics for the
Cardiovascular tab.

Parameter sources (in priority order — all optional):
    Heart Rate      → max30102.heart_rate         (Modbus sensor)
    SpO₂            → max30102.spo2               (Modbus sensor)
    Systolic BP     → manual_bp.value             (dashboard input)
    Age             → patient_profile.age         (Risk Profile DB)
    Sex             → patient_profile.sex
    Smoking         → patient_profile.smoking_status
    Conditions      → patient_profile.medical_conditions
    BMI             → patient_profile.bmi
    Exercise        → patient_profile.exercise_days_per_week

Physiological parameterisation (when data is available):
    ↑ BP       → taller, sharper systolic peak
    ↑ Age      → broader peak, shallower dicrotic notch (arterial stiffening)
    ↓ SpO₂     → altered Red/IR channel ratio
    Smoking    → reduced perfusion index, increased stiffness
    Diabetes   → reduced HRV, lower perfusion
    ↑ Exercise → higher HRV (SDNN), lower resting HR signature

The agent automatically yields to real I2C MAX30102 hardware when present
(source="live"), so it is safe to always run alongside real sensors.
"""

import time
import json
import random
from collections import deque

from app.config.settings import PPG_SAMPLE_RATE
from app.utils.ppg_analysis import PPGProcessor, PPGReconstructor


class PPGAgent:
    """Reverse-engineer PPG metrics from available clinical parameters.

    Runs in a background thread.  Reads the registry each cycle for the
    latest vitals, optionally pulls the most recent patient profile from
    the database, generates a personalised synthetic PPG waveform, runs
    it through PPGProcessor for analysis, and publishes the result to the
    registry under ``max30102_raw`` — exactly where the Cardiovascular tab
    and graph panels expect it.

    Usage (in app.py or main)::

        agent = PPGAgent(registry, db, shutdown_event)
        thread = threading.Thread(target=agent.run, daemon=True)
        thread.start()
    """

    name = "ppg_agent"  # for _launch_sensor thread naming

    # ------------------------------------------------------------------
    def __init__(self, registry, db=None, shutdown_event=None,
                 sample_rate=None):
        self.registry = registry
        self.db = db
        self.shutdown_event = shutdown_event
        self.sample_rate = sample_rate or PPG_SAMPLE_RATE

        # Core engines
        self._reconstructor = PPGReconstructor(sample_rate=self.sample_rate)
        self._processor = PPGProcessor(sample_rate=self.sample_rate)

        # Ring buffers (16 seconds at sample rate)
        buf_cap = self.sample_rate * 16
        self._ir_buffer = deque(maxlen=buf_cap)
        self._red_buffer = deque(maxlen=buf_cap)

        # Phase accumulator for continuous waveform
        self._phase = 0.0

        # Cached patient profile (re-read periodically)
        self._cached_profile = None
        self._profile_ts = 0.0
        self._profile_ttl = 30.0  # re-read every 30s

        # Tracking
        self._sample_count = 0
        self._connected = False

    # ==================================================================
    # Main loop
    # ==================================================================
    def run(self):
        """Run the agent in a background loop (~16 Hz).

        Automatically yields to real I2C MAX30102 hardware when present.
        """
        poll_interval = 0.060  # 60 ms

        while not (self.shutdown_event and self.shutdown_event.is_set()):
            try:
                # --- Check if real I2C hardware is active ---
                if self._real_hardware_active():
                    # Real sensor owns the registry key — stay silent
                    self.shutdown_event.wait(poll_interval)
                    continue

                # --- Collect parameters from all sources ---
                params = self._collect_params()

                # --- Generate & analyse ---
                if params.get("hr") and params["hr"] > 0:
                    data = self._generate_cycle(params)
                    self._connected = True
                else:
                    # No HR — emit empty with error so graphs show "No Signal"
                    data = self._empty_cycle()
                    self._connected = False

                data.setdefault("timestamp", time.time())
                self.registry.update("max30102_raw", data)

            except Exception:
                # Survive any error — don't crash the agent thread
                pass

            if self.shutdown_event:
                self.shutdown_event.wait(poll_interval)
            else:
                time.sleep(poll_interval)

    # ==================================================================
    # Parameter collection
    # ==================================================================
    def _collect_params(self):
        """Gather all available parameters from registry and database.

        Returns a dict — every key is optional (None when unavailable).
        """
        snap = self.registry.read_all()

        # --- Real-time vitals (Modbus MAX30102) ---
        max3 = snap.get("max30102", {}) or {}
        hr = max3.get("heart_rate")
        spo2 = max3.get("spo2")

        # --- Blood pressure (dashboard manual input) ---
        mbp = snap.get("manual_bp", {}) or {}
        sbp = mbp.get("value")

        # --- Patient profile (Risk Profile DB, cached) ---
        profile = self._get_profile()

        params = {
            "hr": hr if hr and hr > 0 else None,
            "spo2": spo2 if spo2 and spo2 > 0 else None,
            "systolic_bp": sbp if sbp and sbp > 0 else None,
            "age": profile.get("age") if profile else None,
            "sex": profile.get("sex") if profile else None,
            "bmi": profile.get("bmi") if profile else None,
            "smoking": profile.get("smoking_status") if profile else None,
            "conditions": self._parse_conditions(profile),
            "exercise_days": profile.get("exercise_days_per_week") if profile else None,
        }

        # Track what's available for the status display
        params["_sources_available"] = sum(
            1 for k, v in params.items() if v is not None and not k.startswith("_"))
        return params

    def _get_profile(self):
        """Return the latest patient profile dict, cached for TTL seconds."""
        now = time.time()
        if self._cached_profile and (now - self._profile_ts) < self._profile_ttl:
            return self._cached_profile

        if self.db:
            try:
                self._cached_profile = self.db.get_latest_patient_profile()
                self._profile_ts = now
            except Exception:
                pass
        return self._cached_profile

    @staticmethod
    def _parse_conditions(profile):
        """Extract medical conditions list from a profile dict."""
        if not profile:
            return []
        raw = profile.get("medical_conditions")
        if not raw:
            return []
        try:
            return json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            return []

    # ==================================================================
    # Real hardware detection
    # ==================================================================
    def _real_hardware_active(self):
        """Return True if a real I2C MAX30102 is providing live FIFO data."""
        existing = self.registry.read("max30102_raw")
        if existing is None:
            return False
        return (existing.get("error") is None
                and existing.get("source") == "live"
                and len(existing.get("ir_buffer", [])) > 0)

    # ==================================================================
    # Generation cycle
    # ==================================================================
    def _generate_cycle(self, params):
        """Generate one poll cycle of synthetic PPG and analyse it.

        Returns the same dict structure as MAX30102RawSensor.poll() so the
        Cardiovascular tab and graph panels can consume it transparently.
        """
        hr = params["hr"]
        spo2 = params.get("spo2") or 97
        sbp = params.get("systolic_bp")
        age = params.get("age")
        bmi = params.get("bmi")
        smoking = params.get("smoking")
        conditions = params.get("conditions", [])
        exercise = params.get("exercise_days")

        # --- Derive physiological modifiers from available params ---
        # Perfusion Index: starts at 2%, modified by smoking, diabetes, BMI
        pi = 2.0
        if smoking == "current":
            pi -= 0.6
        elif smoking == "former":
            pi -= 0.2
        if "Diabetes (Type 2)" in conditions or "Diabetes (Type 1)" in conditions:
            pi -= 0.4
        if bmi and bmi > 30:
            pi -= 0.3
        pi = max(0.3, pi)

        # HRV (SDNN): starts at 45ms, modified by age, exercise, diabetes
        sdnn = 45.0
        if age and age > 50:
            sdnn -= (age - 50) * 0.3
        if exercise and exercise >= 4:
            sdnn += 10
        if "Diabetes (Type 2)" in conditions:
            sdnn -= 8
        sdnn = max(10, min(120, sdnn))

        # Arterial stiffness (age factor for PPGReconstructor)
        effective_age = age if age else 35
        if smoking == "current":
            effective_age += 10  # smoking ages arteries ~10 years
        elif smoking == "former":
            effective_age += 3

        # --- Generate samples ---
        period_s = 60.0 / max(30, min(180, hr))
        dt = 1.0 / self.sample_rate
        n_samples = max(1, int(0.060 * self.sample_rate))  # match poll interval

        ir_new, red_new = [], []
        for _ in range(n_samples):
            self._phase += dt / period_s
            phase = self._phase % 1.0

            # Use parameterized pulse when BP is available, else basic
            if sbp:
                pulse_val = self._reconstructor.pulse_parameterized(
                    phase, systolic_bp=sbp, age=effective_age,
                    perfusion_index=pi)
            else:
                pulse_val = self._reconstructor.pulse(phase)

            # Channel scaling from SpO₂
            R = self._reconstructor._red_ir_ratio(spo2)

            # ADC values with noise
            ir_ac = self._reconstructor.IR_AC
            red_ac = ir_ac * R

            ir_val = int(self._reconstructor.IR_DC
                         + ir_ac * pulse_val
                         + random.gauss(0, self._reconstructor.IR_NOISE))
            red_val = int(self._reconstructor.RED_DC
                          + red_ac * pulse_val
                          + random.gauss(0, self._reconstructor.RED_NOISE))

            ir_new.append(max(0, min(0x3FFFF, ir_val)))
            red_new.append(max(0, min(0x3FFFF, red_val)))

        # --- Accumulate in ring buffers ---
        self._ir_buffer.extend(ir_new)
        self._red_buffer.extend(red_new)

        # --- Analyse ---
        analysis = self._processor.feed(ir_new, red_samples=red_new)

        # --- Build source description for transparency ---
        source_parts = ["hr"]
        if sbp:
            source_parts.append("bp")
        if spo2 != 97:
            source_parts.append("spo2")
        if age:
            source_parts.append("age")
        if smoking:
            source_parts.append("smoking")
        if conditions:
            source_parts.append("conditions")

        return {
            "ir_samples": ir_new,
            "red_samples": red_new,
            "sample_count": len(ir_new),
            "ir_buffer": list(self._ir_buffer),
            "red_buffer": list(self._red_buffer),
            "buffer_size": len(self._ir_buffer),
            "analysis": analysis,
            "error": None,
            "source": "agent",  # "agent" = smarter than "derived"
            "source_detail": "+".join(source_parts),
            "params_used": {
                "hr": hr, "spo2": spo2, "systolic_bp": sbp,
                "effective_age": effective_age, "perfusion_index": round(pi, 1),
                "sdnn_modeled": round(sdnn, 1),
                "conditions_modeled": conditions,
            },
            "timestamp": time.time(),
        }

    def _empty_cycle(self):
        """Return an empty/error cycle when no HR is available."""
        self._ir_buffer.clear()
        self._red_buffer.clear()
        self._processor.reset()
        self._phase = 0.0
        return {
            "ir_samples": [], "red_samples": [], "sample_count": 0,
            "ir_buffer": [], "red_buffer": [], "buffer_size": 0,
            "analysis": self._processor.feed([]),
            "error": "Awaiting heart rate — no finger detected on sensor",
            "source": "agent",
            "source_detail": "no_hr",
            "timestamp": time.time(),
        }

    # ==================================================================
    # Introspection (for UI status display)
    # ==================================================================
    def status(self):
        """Return a human-readable summary of the agent's current state."""
        params = self._collect_params()
        available = []
        missing = []
        for key, label in [
            ("hr", "Heart Rate"), ("spo2", "SpO₂"),
            ("systolic_bp", "Blood Pressure"), ("age", "Age"),
            ("smoking", "Smoking Status"), ("conditions", "Medical History"),
        ]:
            if params.get(key):
                available.append(label)
            else:
                missing.append(label)

        real_active = self._real_hardware_active()
        return {
            "mode": "YIELDING" if real_active else "ACTIVE",
            "available_params": available,
            "missing_params": missing,
            "param_count": len(available),
            "total_possible": len(available) + len(missing),
        }
