"""PPG Signal Processing — extracts predictive features from raw MAX30102 data.

Pure Python, no numpy/scipy.  Consumes raw IR/Red photodiode samples from the
MAX30102 FIFO and produces:

    • Heart rate from PPG peaks
    • HRV metrics (SDNN, RMSSD, pNN50) — autonomic / vagal tone
    • Perfusion Index (AC/DC ratio) — peripheral perfusion marker
    • Waveform morphology — upstroke slope, dicrotic notch ratio
    • Signal quality score — amplitude consistency, SNR, motion artifacts
    • Respiration rate — derived from PPG respiratory modulation

All algorithms are causal (no future-looking), suitable for real-time use.
"""

import math
import random as _random
from collections import deque


# ---------------------------------------------------------------------------
# Simple statistical helpers
# ---------------------------------------------------------------------------
def _mean(vals):
    """Arithmetic mean.  Returns 0 for empty list."""
    n = len(vals)
    if n == 0:
        return 0.0
    return sum(vals) / n


def _std(vals, mean=None):
    """Population standard deviation."""
    n = len(vals)
    if n < 2:
        return 0.0
    if mean is None:
        mean = _mean(vals)
    variance = sum((v - mean) ** 2 for v in vals) / n
    return math.sqrt(variance)


def _ema(new, old, alpha):
    """Exponential moving average: alpha * new + (1-alpha) * old."""
    return alpha * new + (1.0 - alpha) * old


# ---------------------------------------------------------------------------
# PPG Processor
# ---------------------------------------------------------------------------
class PPGProcessor:
    """Stateful real-time PPG signal analyser.

    Usage:
        proc = PPGProcessor(sample_rate=100)

        # In sensor poll loop:
        result = proc.feed(ir_samples, timestamps)
        # result contains hr, hrv, pi, morphology, signal_quality, resp_rr
    """

    # Default sample rate (Hz) — should match FIFO configuration
    SAMPLE_RATE = 100

    # Peak detection
    REFRACTORY_SAMPLES = 30       # 300 ms at 100 sps (HR ≤ 200 BPM)
    PEAK_THRESHOLD_RATIO = 0.55   # fraction of running max for peak threshold
    DC_SMOOTH_SAMPLES = 50        # 0.5 s for DC removal
    FAST_EMA_ALPHA = 0.15         # smoothing for peak detection

    # HRV
    IBI_MIN_MS = 400              # reject intervals < 400 ms (HR > 150)
    IBI_MAX_MS = 2000             # reject intervals > 2000 ms (HR < 30)
    HRV_WINDOW_S = 60             # seconds of IBIs to keep

    # Perfusion Index
    PI_DC_WINDOW_S = 2            # DC smoothing window (seconds)

    # Signal quality
    QUALITY_WINDOW_S = 10

    # Respiration
    RESP_MIN_HZ = 0.10            # 6 breaths/min
    RESP_MAX_HZ = 0.50            # 30 breaths/min
    RESP_EMA_ALPHA = 0.08         # envelope smoothing

    # ------------------------------------------------------------------
    def __init__(self, sample_rate=None):
        if sample_rate is not None:
            self.SAMPLE_RATE = sample_rate

        fs = self.SAMPLE_RATE
        self._refractory = max(1, int(self.REFRACTORY_SAMPLES * fs / 100.0))

        # Raw signal buffers (ring)
        buf_secs = 16
        self._ir = deque(maxlen=fs * buf_secs)
        self._red = deque(maxlen=fs * buf_secs)
        self._times = deque(maxlen=fs * buf_secs)

        # Smoothed / filtered signal (for peak detection)
        self._dc_ema = None          # DC level (slow EMA of raw signal)
        self._ac_smooth = None       # bandpass-like: fast EMA of (raw - DC)

        # Peak tracking
        self._peak_indices = []      # buffer-relative indices of detected peaks
        self._peak_times = []        # absolute timestamps (s)
        self._peak_amps = []         # peak amplitudes (DC-removed)
        self._foot_amps = []         # foot amplitude before each peak
        self._last_peak_idx = -self._refractory
        self._running_max_ac = 0     # running max of smoothed signal (adaptive threshold)

        # IBI history for HRV (ms)
        self._ibi_ms = deque(maxlen=200)

        # Perfusion Index history (one per analysis cycle)
        self._pi_history = deque(maxlen=300)   # 5 min

        # Respiration: beat amplitude envelope
        self._env_times = deque(maxlen=120)    # peak times for envelope
        self._env_amps = deque(maxlen=120)     # peak amplitudes (raw DC)
        self._resp_ema = None                  # smoothed envelope for RR detection
        self._rr_history = deque(maxlen=30)    # recent RR estimates

        # Quality tracking
        self._quality_window_amps = deque(maxlen=fs * self.QUALITY_WINDOW_S)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def feed(self, ir_samples, timestamps=None, red_samples=None):
        """Feed new IR (and optionally Red) samples into the processor.

        Args:
            ir_samples: list of IR ADC values (18-bit, raw from FIFO)
            timestamps: optional list of time.time() values (generated if None)
            red_samples: optional list of Red ADC values

        Returns:
            dict with hr, hrv, pi, morphology, signal_quality, resp_rr, peaks
        """
        if not ir_samples:
            return self._empty_result()

        now = timestamps[-1] if (timestamps and isinstance(timestamps, list)) else None
        n = len(ir_samples)

        # Generate timestamps if not provided
        if timestamps is None or (isinstance(timestamps, list) and len(timestamps) != n):
            dt = 1.0 / self.SAMPLE_RATE
            base = now if now else self._times[-1] + dt if self._times else 0.0
            timestamps = [base + i * dt for i in range(n)]

        # Feed into ring buffers
        self._ir.extend(ir_samples)
        self._times.extend(timestamps)
        if red_samples:
            self._red.extend(red_samples)

        # Process
        self._update_dc_ac(ir_samples)
        self._detect_peaks()
        self._prune_old()

        # Compute derived metrics
        hrv = self._compute_hrv()
        hr = self._compute_hr_from_ibi()
        pi = self._compute_pi()
        morph = self._analyze_morphology()
        quality = self._assess_quality()
        resp_rr = self._estimate_respiration()

        # Update quality amplitude buffer
        for a in ir_samples:
            self._quality_window_amps.append(a)

        return {
            "hr": hr,
            "hr_from_ppg": hr is not None,
            "hrv": hrv,
            "pi": pi,
            "morphology": morph,
            "signal_quality": quality,
            "resp_rr": resp_rr,
            "peaks": list(self._peak_indices),
            "peak_times": list(self._peak_times),
            "peak_count": len(self._peak_times),
            "ibi_list": list(self._ibi_ms),
            "ibi_count": len(self._ibi_ms),
        }

    def _empty_result(self):
        return {"hr": None, "hr_from_ppg": False,
                "hrv": {"sdnn_ms": None, "rmssd_ms": None, "pnn50": None, "ibi_count": 0},
                "pi": {"value": None, "trend": "unknown", "dc_level": None, "ac_level": None},
                "morphology": {"upstroke_ms": None, "upstroke_slope": None, "notch_ratio": None},
                "signal_quality": {"score": 0, "motion_artifact": False, "amplitude_cv": None},
                "resp_rr": {"rr_estimate": None, "method": "none"},
                "peaks": [], "peak_times": [], "peak_count": 0,
                "ibi_list": [], "ibi_count": 0}

    # ------------------------------------------------------------------
    # DC removal and bandpass-like smoothing
    # ------------------------------------------------------------------
    def _update_dc_ac(self, ir_samples):
        """Update DC level and compute smoothed AC signal for peak detection."""
        dc_alpha = 2.0 / self.DC_SMOOTH_SAMPLES  # EMA equivalent to moving average

        for val in ir_samples:
            if self._dc_ema is None:
                self._dc_ema = float(val)
                self._ac_smooth = 0.0
            else:
                self._dc_ema = _ema(val, self._dc_ema, dc_alpha)
                # AC = raw - DC (high-pass), then smooth with fast EMA (low-pass)
                ac_raw = val - self._dc_ema
                self._ac_smooth = _ema(ac_raw, self._ac_smooth, self.FAST_EMA_ALPHA)

    # ------------------------------------------------------------------
    # Peak detection
    # ------------------------------------------------------------------
    def _detect_peaks(self):
        """Scan the AC-smoothed signal for systolic peaks.

        Uses adaptive thresholding: a sample is a peak if it's a local maximum
        above `PEAK_THRESHOLD_RATIO` × running_max, and outside the refractory
        period.  Operates on the last N samples of the buffer.
        """
        if len(self._ir) < 3:
            return

        ir_list = list(self._ir)
        n = len(ir_list)

        # Only check samples near the end (last ~200 ms worth + 5)
        check_window = max(1, int(0.4 * self.SAMPLE_RATE))
        start = max(3, n - check_window)

        for i in range(start, n):
            buf_idx = i  # absolute position in ring buffer
            prev = self._ac_smooth_hist(i - 1)
            curr = self._ac_smooth_hist(i)
            next_ = self._ac_smooth_hist(i + 1) if i + 1 < n else curr

            if curr is None:
                continue

            is_local_max = (prev is not None and next_ is not None and
                           curr > prev and curr >= next_)

            # Update running max (decays slowly)
            self._running_max_ac = max(self._running_max_ac * 0.9995, abs(curr))
            threshold = self._running_max_ac * self.PEAK_THRESHOLD_RATIO
            if threshold < 50:  # minimum threshold floor (ADC units)
                threshold = 50

            above_threshold = curr > threshold
            outside_refractory = (buf_idx - self._last_peak_idx) >= self._refractory

            if is_local_max and above_threshold and outside_refractory:
                self._last_peak_idx = buf_idx
                t = self._times[buf_idx] if buf_idx < len(self._times) else 0.0
                self._peak_indices.append(buf_idx)
                self._peak_times.append(t)
                self._peak_amps.append(curr)

                # Estimate foot amplitude (minimum between previous peak and this one)
                foot = self._find_foot(buf_idx)
                self._foot_amps.append(foot)

                # Compute IBI
                if len(self._peak_times) >= 2:
                    ibi_ms = (self._peak_times[-1] - self._peak_times[-2]) * 1000.0
                    if self.IBI_MIN_MS <= ibi_ms <= self.IBI_MAX_MS:
                        self._ibi_ms.append(ibi_ms)

                # Record envelope for respiration
                # Use raw DC value at peak time (not AC)
                dc_val = self._dc_ema if self._dc_ema else float(ir_list[buf_idx])
                self._env_times.append(t)
                self._env_amps.append(dc_val)

    def _ac_smooth_hist(self, idx):
        """Retrieve historical AC-smoothed value at buffer index.

        We can't practically store all smoothed values, so we approximate
        from the stored IR values and the current DC level.
        """
        if idx < 0 or idx >= len(self._ir):
            return None
        ir_list = list(self._ir)
        if self._dc_ema is None:
            return float(ir_list[idx])
        return float(ir_list[idx]) - self._dc_ema

    def _find_foot(self, peak_idx):
        """Find the signal minimum between the previous peak and this one."""
        ir_list = list(self._ir)
        start = max(0, self._last_peak_idx - self._refractory) if hasattr(self, '_last_peak_idx') else max(0, peak_idx - self._refractory)
        window = ir_list[max(start, peak_idx - int(0.5 * self.SAMPLE_RATE)):peak_idx]
        if not window:
            # Fallback: use start of search window
            search_start = max(0, peak_idx - int(0.5 * self.SAMPLE_RATE))
            return float(ir_list[search_start]) if search_start < len(ir_list) else 0.0
        return float(min(window))

    # ------------------------------------------------------------------
    # HRV metrics
    # ------------------------------------------------------------------
    def _compute_hrv(self):
        """Compute SDNN, RMSSD, pNN50 from valid inter-beat intervals."""
        ibis = list(self._ibi_ms)
        n = len(ibis)
        if n < 2:
            return {"sdnn_ms": None, "rmssd_ms": None, "pnn50": None, "ibi_count": n}

        # SDNN
        sdnn = _std(ibis)

        # RMSSD
        diffs = [abs(ibis[i] - ibis[i - 1]) for i in range(1, n)]
        rmssd = math.sqrt(_mean([d ** 2 for d in diffs]))

        # pNN50
        nn50 = sum(1 for d in diffs if d > 50)
        pnn50 = (nn50 / len(diffs) * 100.0) if diffs else 0.0

        return {"sdnn_ms": round(sdnn, 1), "rmssd_ms": round(rmssd, 1),
                "pnn50": round(pnn50, 1), "ibi_count": n}

    def _compute_hr_from_ibi(self):
        """Estimate HR from mean of recent IBIs."""
        ibis = list(self._ibi_ms)
        if len(ibis) < 3:
            # Fallback: use peak times
            pts = self._peak_times
            if len(pts) >= 3:
                ibis = [(pts[i] - pts[i - 1]) * 1000.0 for i in range(1, len(pts))]
            else:
                return None
        mean_ibi = _mean(ibis)
        if mean_ibi <= 0:
            return None
        hr = 60000.0 / mean_ibi
        if 25 <= hr <= 220:
            return round(hr)
        return None

    # ------------------------------------------------------------------
    # Perfusion Index
    # ------------------------------------------------------------------
    def _compute_pi(self):
        """Compute Perfusion Index: AC/DC ratio of IR signal (%)."""
        ir_list = list(self._ir)
        dc_window = self.PI_DC_WINDOW_S * self.SAMPLE_RATE
        n = min(len(ir_list), int(dc_window))

        if n < 20:
            return {"value": None, "trend": "unknown",
                    "dc_level": None, "ac_level": None}

        recent = ir_list[-n:]
        dc = _mean(recent)
        if dc <= 0:
            return {"value": None, "trend": "unknown",
                    "dc_level": dc, "ac_level": None}

        # AC = std of high-pass filtered signal (pulsatile component)
        # Remove DC to isolate AC
        ac_vals = [v - dc for v in recent]
        ac = _std(ac_vals)

        pi_pct = (ac / dc) * 100.0 if dc > 0 else None
        if pi_pct is not None:
            pi_pct = round(pi_pct, 2)
        self._pi_history.append(pi_pct if pi_pct else 0.0)

        # Trend
        trend = "stable"
        if len(self._pi_history) >= 10:
            recent_pi = [p for p in list(self._pi_history)[-10:] if p is not None]
            if len(recent_pi) >= 5:
                # Simple linear slope over last 10 readings
                older = _mean(recent_pi[:5])
                newer = _mean(recent_pi[-5:])
                delta = newer - older
                if delta > 0.1:
                    trend = "rising"
                elif delta < -0.1:
                    trend = "falling"

        return {"value": pi_pct, "trend": trend,
                "dc_level": round(dc, 0), "ac_level": round(ac, 1)}

    # ------------------------------------------------------------------
    # Waveform morphology
    # ------------------------------------------------------------------
    def _analyze_morphology(self):
        """Analyse pulse waveform shape for the most recent beat."""
        if len(self._peak_times) < 2 or len(self._peak_amps) < 2 or len(self._foot_amps) < 2:
            return {"upstroke_ms": None, "upstroke_slope": None, "notch_ratio": None}

        # Use the last complete beat
        pk_time = self._peak_times[-1]
        pk_amp = self._peak_amps[-1]
        ft_amp = self._foot_amps[-1]

        if self._peak_times[-2]:
            pk_prev_time = self._peak_times[-2]
            upstroke_ms = (pk_time - pk_prev_time) * 1000.0
        else:
            upstroke_ms = None

        # Upstroke slope (normalised to DC level)
        upstroke_slope = None
        if upstroke_ms and upstroke_ms > 0 and self._dc_ema and self._dc_ema > 0:
            amp_diff = pk_amp - ft_amp
            upstroke_slope = round((amp_diff / self._dc_ema) / (upstroke_ms / 1000.0), 3)

        # Dicrotic notch — search IR signal after peak for local minimum
        notch_ratio = self._find_notch_ratio()

        if upstroke_ms is not None:
            upstroke_ms = round(upstroke_ms, 1)

        return {"upstroke_ms": upstroke_ms, "upstroke_slope": upstroke_slope,
                "notch_ratio": notch_ratio}

    def _find_notch_ratio(self):
        """Estimate dicrotic notch depth from the IR signal around the last beat.

        Searches in [15%, 45%] of the cycle after the systolic peak for a local
        minimum.  Returns notch_amplitude / peak_amplitude (0–1), or None.
        """
        if len(self._peak_indices) < 2:
            return None

        pk_idx = self._peak_indices[-1]
        prev_pk_idx = self._peak_indices[-2]
        cycle_len = pk_idx - prev_pk_idx
        if cycle_len < 6:
            return None

        ir_list = list(self._ir)

        # Search window: 15%–45% of cycle after peak
        search_start = pk_idx + int(0.15 * cycle_len)
        search_end = pk_idx + int(0.45 * cycle_len)
        search_end = min(search_end, len(ir_list) - 1)

        if search_end <= search_start or search_start >= len(ir_list):
            return None

        window = ir_list[search_start:search_end]
        if not window:
            return None

        notch_val = min(window)
        pk_val = ir_list[pk_idx] if pk_idx < len(ir_list) else 0

        if pk_val and pk_val > 0:
            ratio = notch_val / pk_val
            return round(ratio, 2)
        return None

    # ------------------------------------------------------------------
    # Signal quality
    # ------------------------------------------------------------------
    def _assess_quality(self):
        """Evaluate signal quality: SNR, amplitude consistency, motion artifacts."""
        ir_list = list(self._ir)
        if len(ir_list) < 20:
            return {"score": 0, "motion_artifact": False, "amplitude_cv": None}

        # Noise floor: std of high-pass filtered signal during "quiet" periods
        recent = ir_list[-min(len(ir_list), self.SAMPLE_RATE * 2):]
        dc = _mean(recent)
        ac = _std(recent)
        noise_floor = ac * 0.3  # rough estimate

        # SNR
        snr = ac / noise_floor if noise_floor > 0 else 0.0

        # Peak amplitude CV over recent beats
        amp_cv = None
        recent_peaks = self._peak_amps[-10:] if len(self._peak_amps) >= 3 else []
        if len(recent_peaks) >= 3:
            avg_pk = _mean(recent_peaks)
            if avg_pk > 0:
                amp_cv = round(_std(recent_peaks, avg_pk) / avg_pk, 3)

        # Motion artifact detection
        motion = False
        if len(ir_list) >= 10:
            recent_10 = ir_list[-10:]
            r_mean = _mean(recent_10)
            r_std = _std(recent_10, r_mean)
            if r_std > r_mean * 0.15:  # >15% of mean → possible motion
                motion = True

        # Quality score (0–100)
        score = 60  # baseline
        if snr > 3:
            score += 20
        elif snr > 1.5:
            score += 10
        if amp_cv is not None:
            if amp_cv < 0.1:
                score += 15
            elif amp_cv < 0.2:
                score += 5
            else:
                score -= 10
        if motion:
            score -= 20
        if dc <= 0:
            score = 0

        score = max(0, min(100, score))

        return {"score": score, "motion_artifact": motion, "amplitude_cv": amp_cv}

    # ------------------------------------------------------------------
    # Respiration rate from PPG modulation
    # ------------------------------------------------------------------
    def _estimate_respiration(self):
        """Estimate RR from beat-amplitude envelope modulation (RSA).

        Tracks the peak-to-peak amplitude envelope of detected beats and
        counts low-frequency oscillations in the 0.1–0.5 Hz band.
        """
        env_times = list(self._env_times)
        env_amps = list(self._env_amps)

        if len(env_times) < 10:
            return {"rr_estimate": None, "method": "insufficient data"}

        # Smooth the amplitude envelope
        for amp in env_amps:
            if self._resp_ema is None:
                self._resp_ema = amp
            else:
                self._resp_ema = _ema(amp, self._resp_ema, self.RESP_EMA_ALPHA)

        if self._resp_ema is None:
            return {"rr_estimate": None, "method": "no envelope"}

        # Detect zero-crossings of the detrended envelope
        # Use a simple peak-counting approach on the envelope
        # Window: last RESP_WINDOW_S seconds
        window_s = 30
        cutoff = env_times[-1] - window_s if env_times else 0
        window_amps = [a for t, a in zip(env_times, env_amps) if t >= cutoff]

        if len(window_amps) < 6:
            return {"rr_estimate": None, "method": "insufficient envelope data"}

        # Find peaks in the envelope (respiratory cycles)
        resp_peaks = 0
        n_env = len(window_amps)
        for i in range(1, n_env - 1):
            if window_amps[i - 1] < window_amps[i] >= window_amps[i + 1]:
                resp_peaks += 1

        if resp_peaks < 2:
            return {"rr_estimate": None, "method": "few resp peaks"}

        rr = resp_peaks * (60.0 / window_s)
        rr = round(rr, 1)

        # Filter to plausible range
        if rr < 4 or rr > 40:
            return {"rr_estimate": None, "method": f"out of range ({rr:.0f})"}

        self._rr_history.append(rr)

        # Smooth result if we have history
        if len(self._rr_history) >= 3:
            rr_smooth = round(_mean(list(self._rr_history)[-3:]), 1)
        else:
            rr_smooth = rr

        return {"rr_estimate": rr_smooth, "method": "beat amplitude envelope"}

    # ------------------------------------------------------------------
    # Maintenance
    # ------------------------------------------------------------------
    def _prune_old(self):
        """Remove old peaks and IBIs outside the HRV window."""
        cutoff = self._peak_times[-1] - self.HRV_WINDOW_S if self._peak_times else 0

        # Prune peak lists
        while self._peak_indices and self._peak_times and self._peak_times[0] < cutoff:
            if self._peak_indices:
                self._peak_indices.pop(0)
            if self._peak_times:
                self._peak_times.pop(0)
            if self._peak_amps:
                self._peak_amps.pop(0)
            if self._foot_amps:
                self._foot_amps.pop(0)

        # Prune IBI history (keep last 2 min worth)
        while len(self._ibi_ms) > 180:
            self._ibi_ms.popleft()

        # Prune envelope
        env_cutoff = cutoff
        while self._env_times and self._env_times[0] < env_cutoff:
            self._env_times.popleft()
            self._env_amps.popleft()

    def reset(self):
        """Clear all state (e.g. on sensor disconnect)."""
        self._ir.clear()
        self._red.clear()
        self._times.clear()
        self._dc_ema = None
        self._ac_smooth = None
        self._peak_indices.clear()
        self._peak_times.clear()
        self._peak_amps.clear()
        self._foot_amps.clear()
        self._last_peak_idx = -self._refractory
        self._running_max_ac = 0
        self._ibi_ms.clear()
        self._pi_history.clear()
        self._env_times.clear()
        self._env_amps.clear()
        self._resp_ema = None
        self._rr_history.clear()
        self._quality_window_amps.clear()


# ===========================================================================
# PPG Waveform Reconstructor — physiologically parameterized synthetic PPG
# ===========================================================================

class PPGReconstructor:
    """Synthesize physiologically plausible PPG waveforms from clinical parameters.

    Given scalar vital signs, generates realistic IR and Red photodiode
    signals using a parameterized 4-Gaussian pulse model.  Pulse morphology
    adapts to blood pressure, age, SpO₂, and perfusion index so the waveform
    "reads true" for the given patient state.

    **IMPORTANT**: This produces SYNTHETIC data for development, testing, and
    demonstration.  It MUST NOT be used for clinical decision-making.
    See ``ETHICAL_CONSIDERATIONS.md``.

    Usage
    -----
        recon = PPGReconstructor(sample_rate=100)
        ir_buf, red_buf, times = recon.generate(
            duration_s=10, hr=72, spo2=97, systolic_bp=120,
            age=55, perfusion_index=2.0, sdnn_ms=45, add_noise=True,
        )
        # Or for incremental / sample-by-sample use:
        val = recon.pulse(phase)               # fixed shape (backward compat)
        val = recon.pulse_parameterized(phase, systolic_bp=140, age=70)
    """

    # ------------------------------------------------------------------
    # Default sample rate
    # ------------------------------------------------------------------
    SAMPLE_RATE = 100  # Hz

    # ------------------------------------------------------------------
    # Baseline pulse morphology — healthy 30-year-old, BP 120/80, PI 2 %
    #
    # The cardiac cycle is modelled as the sum of four Gaussians, each
    # representing a distinct physiological feature of the PPG waveform.
    # Positions and widths are fractions of the cardiac cycle [0, 1).
    # ------------------------------------------------------------------

    # Systolic upstroke + peak (sharp, early in the cycle)
    _S1_AMP = 1.00
    _S1_POS = 0.12
    _S1_SIGMA = 0.035

    # Dicrotic notch — brief dip after aortic valve closure (subtracted)
    _D1_AMP = 0.14
    _D1_POS = 0.33
    _D1_SIGMA = 0.016

    # Dicrotic reflection — small rebound after the notch
    _D2_AMP = 0.08
    _D2_POS = 0.38
    _D2_SIGMA = 0.016

    # Broad diastolic decay — slow return to baseline
    _S2_AMP = 0.10
    _S2_POS = 0.55
    _S2_SIGMA = 0.18

    # ------------------------------------------------------------------
    # Default IR / Red channel ADC levels (18-bit MAX30102 range)
    # ------------------------------------------------------------------
    IR_DC = 60000       # IR DC baseline (ADC counts)
    IR_AC = 2400        # IR AC modulation ≈ 4 % of DC
    RED_DC = 32000      # Red DC baseline
    RED_AC = 2200       # Red AC modulation ≈ 7 % of DC

    # Noise — Gaussian σ in ADC counts
    IR_NOISE = 30
    RED_NOISE = 40

    # ADC clipping range (18-bit)
    ADC_MIN = 0
    ADC_MAX = 0x3FFFF   # 262143

    # ------------------------------------------------------------------
    def __init__(self, sample_rate=None, seed=None):
        """Create a reconstructor.

        Args:
            sample_rate: Hz (default 100).  Must match display expectations.
            seed: optional RNG seed for reproducible noise.
        """
        self.sample_rate = sample_rate or self.SAMPLE_RATE
        self._rng = _random.Random(seed)

    # ------------------------------------------------------------------
    # Fixed-shape pulse (backward compatible with old 4-Gaussian model)
    # ------------------------------------------------------------------
    @staticmethod
    def pulse(phase):
        """Evaluate a fixed-shape PPG pulse at *phase* ∈ [0, 1).

        Returns a normalised AC value with the characteristic systolic
        peak, dicrotic notch, reflection bump, and diastolic decay.

        This is the same 4-Gaussian model previously duplicated in
        ``WaveformGraph._pulse``, ``RawPPGGraph._pulse_ac``, and the
        mock sensor in ``app.py``.
        """
        s1 = PPGReconstructor._S1_AMP * math.exp(
            -((phase - PPGReconstructor._S1_POS) ** 2)
            / (2 * PPGReconstructor._S1_SIGMA ** 2))
        d1 = PPGReconstructor._D1_AMP * math.exp(
            -((phase - PPGReconstructor._D1_POS) ** 2)
            / (2 * PPGReconstructor._D1_SIGMA ** 2))
        d2 = PPGReconstructor._D2_AMP * math.exp(
            -((phase - PPGReconstructor._D2_POS) ** 2)
            / (2 * PPGReconstructor._D2_SIGMA ** 2))
        s2 = PPGReconstructor._S2_AMP * math.exp(
            -((phase - PPGReconstructor._S2_POS) ** 2)
            / (2 * PPGReconstructor._S2_SIGMA ** 2))
        return s1 - d1 + d2 + s2

    # ------------------------------------------------------------------
    # Physiologically parameterized pulse
    # ------------------------------------------------------------------
    def pulse_parameterized(self, phase, systolic_bp=None, diastolic_bp=None,
                            age=None, perfusion_index=None):
        """Evaluate a PPG pulse whose **shape** adapts to patient vitals.

        ====================  ============================================
        Parameter              Effect on waveform
        ====================  ============================================
        *systolic_bp* (mmHg)   Higher → taller, sharper systolic peak
        *age* (years)          Older → broader peak, shallower notch,
                               reduced dicrotic reflection (arterial
                               stiffening)
        *perfusion_index* (%)  Lower → smaller AC amplitude (poor
                               peripheral circulation)
        *diastolic_bp* (mmHg)  Modulates diastolic decay slope
                               (subtle — mainly for completeness)
        ====================  ============================================

        When any parameter is ``None``, the baseline (healthy 30 y/o,
        normotensive) morphology is used.
        """
        # --- Resolve defaults ---
        sbp = systolic_bp if systolic_bp is not None else 120
        dbp = diastolic_bp if diastolic_bp is not None else 80
        age_val = age if age is not None else 30
        pi = perfusion_index if perfusion_index is not None else 2.0

        # Clamp to plausible ranges
        sbp = max(60, min(250, sbp))
        dbp = max(30, min(150, dbp))
        age_val = max(16, min(110, age_val))
        pi = max(0.1, min(15.0, pi))

        # --- Age factor [0, 1] — drives arterial stiffening ---
        age_factor = (age_val - 25.0) / 60.0
        age_factor = max(0.0, min(1.0, age_factor))

        # --- Systolic amplitude: scales with BP ---
        #     Baseline 1.0 at SBP 120.  Hypotensive → smaller,
        #     hypertensive → larger.
        s1_amp = 0.80 + 0.0040 * (sbp - 120.0)

        # --- Systolic peak width: narrows with high BP (stiffer vessels),
        #     broadens with age (less compliant arterial wall) ---
        s1_sigma = self._S1_SIGMA - 0.00015 * (sbp - 120.0)
        s1_sigma += 0.012 * age_factor
        s1_sigma = max(0.018, min(0.065, s1_sigma))

        # --- Dicrotic notch: shallower and shifted right with age ---
        d1_amp = self._D1_AMP * (1.0 - 0.70 * age_factor)
        d1_pos = self._D1_POS + 0.05 * age_factor
        # Also slightly modulated by pulse pressure
        pp = sbp - dbp
        if pp > 60:
            d1_amp *= 1.0 + 0.002 * (pp - 60)  # wider PP → deeper notch

        # --- Dicrotic reflection: fades with age ---
        d2_amp = self._D2_AMP * (1.0 - 0.80 * age_factor)
        d2_pos = self._D2_POS + 0.03 * age_factor

        # --- Diastolic decay: slightly faster with age (stiffer vessels
        #     recoil faster) ---
        s2_sigma = self._S2_SIGMA - 0.04 * age_factor
        s2_sigma = max(0.10, s2_sigma)

        # --- Perfusion Index scales overall AC amplitude ---
        ac_scale = pi / 2.0          # PI 2 % → 1.0
        ac_scale = max(0.1, min(2.0, ac_scale))
        s1_amp *= ac_scale
        d1_amp *= ac_scale
        d2_amp *= ac_scale

        # --- Build the pulse ---
        s1 = s1_amp * math.exp(
            -((phase - self._S1_POS) ** 2) / (2 * s1_sigma ** 2))
        d1 = d1_amp * math.exp(
            -((phase - d1_pos) ** 2) / (2 * self._D1_SIGMA ** 2))
        d2 = d2_amp * math.exp(
            -((phase - d2_pos) ** 2) / (2 * self._D2_SIGMA ** 2))
        s2 = self._S2_AMP * ac_scale * math.exp(
            -((phase - self._S2_POS) ** 2) / (2 * s2_sigma ** 2))

        return s1 - d1 + d2 + s2

    # ------------------------------------------------------------------
    # Channel scaling (SpO₂ → Red/IR ratio)
    # ------------------------------------------------------------------
    def _red_ir_ratio(self, spo2):
        """Empirical Red-to-IR AC ratio for a given SpO₂ value.

        Based on the MAX30102 datasheet calibration:
            R ≈ -0.025 × SpO₂ + 3.5

        At SpO₂ 100 → R ≈ 1.0  (IR and Red AC roughly equal)
        At SpO₂  90 → R ≈ 1.25 (Red AC higher relative to IR → lower SpO₂)
        """
        spo2_val = max(70, min(100, spo2 if spo2 is not None else 97))
        R = -0.025 * spo2_val + 3.5
        return max(0.5, min(2.0, R))

    # ------------------------------------------------------------------
    # Full buffer generation
    # ------------------------------------------------------------------
    def generate(self, duration_s, hr, spo2=None, systolic_bp=None,
                 diastolic_bp=None, age=None, perfusion_index=None,
                 sdnn_ms=None, add_noise=True, respiratory_wander=True):
        """Generate synthetic IR + Red PPG buffers.

        Args:
            duration_s: length of buffer in seconds
            hr: heart rate in BPM (scalar or list of instantaneous HRs)
            spo2: oxygen saturation % (None → default Red/IR ratio)
            systolic_bp: systolic blood pressure mmHg
            diastolic_bp: diastolic blood pressure mmHg
            age: patient age in years
            perfusion_index: Perfusion Index %
            sdnn_ms: HRV — std dev of NN intervals in ms (None → metronomic)
            add_noise: add Gaussian photodetector noise
            respiratory_wander: add low-frequency respiratory baseline wander

        Returns:
            dict with keys:
                ir_buffer    — list of IR ADC values
                red_buffer   — list of Red ADC values
                timestamps   — list of time.time()-relative offsets
                params_used  — dict of the actual parameters used
                source       — "synthetic"
        """
        # --- Sanitise inputs ---
        hr_val = max(25, min(220, hr if isinstance(hr, (int, float)) else 72))
        spo2_val = spo2 if spo2 is not None else 97
        sbp = systolic_bp if systolic_bp is not None else 120
        dbp = diastolic_bp if diastolic_bp is not None else 80
        pi = perfusion_index if perfusion_index is not None else 2.0
        age_val = age if age is not None else 30
        sdnn = sdnn_ms if sdnn_ms is not None else 0.0

        fs = self.sample_rate
        n_total = int(duration_s * fs)
        dt = 1.0 / fs

        # --- Red/IR channel scaling from SpO₂ ---
        R = self._red_ir_ratio(spo2_val)

        # IR AC amplitude is the reference; Red AC = IR_AC × R
        ir_ac = self.IR_AC
        red_ac = self.IR_AC * R

        # --- Generate samples ---
        ir_buf = []
        red_buf = []
        times = []

        # Phase accumulator for respiratory wander
        resp_freq = 0.003  # ~11 breaths/min — baseline wander frequency
        resp_amp_ir = self.IR_DC * 0.008    # ±0.8 % of DC
        resp_amp_red = self.RED_DC * 0.008

        # Beat-to-beat amplitude variation
        amp_var_freq = 0.015  # slow amplitude modulation

        for i in range(n_total):
            t = i * dt

            # --- Beat timing with HRV ---
            # Build a sequence of beat start times, then compute phase
            # within the current beat.  This is pre-computed lazily.
            beat_phase = self._compute_beat_phase(t, hr_val, sdnn, fs)

            # --- Pulse waveform ---
            pulse_val = self.pulse_parameterized(
                beat_phase, systolic_bp=sbp, diastolic_bp=dbp,
                age=age_val, perfusion_index=pi,
            )

            # --- Respiratory baseline wander ---
            if respiratory_wander:
                wander_ir = resp_amp_ir * math.sin(2 * math.pi * resp_freq * t)
                wander_red = resp_amp_red * math.sin(2 * math.pi * resp_freq * t
                                                     + 0.3)  # slight phase offset
            else:
                wander_ir = 0.0
                wander_red = 0.0

            # --- Beat-to-beat amplitude modulation ---
            amp_mod = 1.0 + 0.03 * math.sin(2 * math.pi * amp_var_freq * t)

            # --- Assemble ADC values ---
            ir_val = self.IR_DC + wander_ir + ir_ac * pulse_val * amp_mod
            red_val = self.RED_DC + wander_red + red_ac * pulse_val * amp_mod

            # --- Gaussian photodetector noise ---
            if add_noise:
                ir_val += self._rng.gauss(0, self.IR_NOISE)
                red_val += self._rng.gauss(0, self.RED_NOISE)

            # Clip to 18-bit ADC range
            ir_val = int(max(self.ADC_MIN, min(self.ADC_MAX, ir_val)))
            red_val = int(max(self.ADC_MIN, min(self.ADC_MAX, red_val)))

            ir_buf.append(ir_val)
            red_buf.append(red_val)
            times.append(t)

        return {
            "ir_buffer": ir_buf,
            "red_buffer": red_buf,
            "timestamps": times,
            "params_used": {
                "hr": hr_val, "spo2": spo2_val, "systolic_bp": sbp,
                "diastolic_bp": dbp, "age": age_val,
                "perfusion_index": pi, "sdnn_ms": sdnn,
                "sample_rate": fs, "noise_added": add_noise,
                "respiratory_wander": respiratory_wander,
            },
            "source": "synthetic",
        }

    # ------------------------------------------------------------------
    # Beat timing with HRV
    # ------------------------------------------------------------------
    def _compute_beat_phase(self, t, hr, sdnn_ms, fs):
        """Return the phase within the current cardiac cycle at time *t*.

        When *sdnn_ms* > 0, adds realistic beat-to-beat interval variation
        using a first-order autoregressive model (correlated successive IBIs).

        The phase ramps from 0 → 1 over one cardiac cycle, then resets.
        """
        period = 60.0 / max(25, min(220, hr))  # seconds per beat

        # Which beat number are we in?
        beat_idx = int(t / period) if period > 0 else 0

        # If no HRV, phase is purely metronomic
        if sdnn_ms <= 0:
            return (t % period) / period if period > 0 else 0.0

        # --- AR(1) model for successive IBIs ---
        # We need deterministic beat boundaries for a given (hr, sdnn, t).
        # Strategy: seed a per-beat RNG from the beat index so the result
        # is reproducible and stateless (no stored IBI list).
        beat_rng = _random.Random(beat_idx + int(hr * 1000))
        prev_rng = _random.Random(max(0, beat_idx - 1) + int(hr * 1000))

        # Previous IBI (for AR correlation, ρ ≈ 0.3)
        prev_ibi = period + prev_rng.gauss(0, sdnn_ms / 1000.0)
        prev_ibi = max(period * 0.6, min(period * 1.8, prev_ibi))

        # Current IBI with AR(1): IBI_k = μ + ρ(IBI_{k-1} - μ) + ε
        rho = 0.3
        ibi = period + rho * (prev_ibi - period) + beat_rng.gauss(0, sdnn_ms / 1000.0)
        ibi = max(period * 0.6, min(period * 1.8, ibi))

        # Accumulate beat start times up to this beat
        # (Approximate — for efficiency, only compute current beat boundary)
        beat_start = 0.0
        for b in range(beat_idx):
            br = _random.Random(b + int(hr * 1000))
            pr = _random.Random(max(0, b - 1) + int(hr * 1000))
            prev = period + pr.gauss(0, sdnn_ms / 1000.0)
            prev = max(period * 0.6, min(period * 1.8, prev))
            cur = period + rho * (prev - period) + br.gauss(0, sdnn_ms / 1000.0)
            cur = max(period * 0.6, min(period * 1.8, cur))
            beat_start += cur

        # Phase within current beat
        if ibi > 0:
            phase = (t - beat_start) / ibi
        else:
            phase = 0.0

        # Guard against floating-point edge cases
        if phase < 0:
            phase = 0.0
        elif phase >= 1.0:
            # Tick over into next beat — clamp to just before 1.0
            phase = 0.999

        return phase

    # ------------------------------------------------------------------
    # Convenience: generate a few seconds for display fallback
    # ------------------------------------------------------------------
    def generate_display(self, hr, window_s=8, **params):
        """Shortcut for graph-display use: generate *window_s* of samples.

        Returns (ir_buffer, red_buffer, timestamps) — unpackable tuple.
        """
        result = self.generate(duration_s=window_s, hr=hr, **params)
        return result["ir_buffer"], result["red_buffer"], result["timestamps"]

    # ------------------------------------------------------------------
    # Re-seed the internal RNG
    # ------------------------------------------------------------------
    def reseed(self, seed=None):
        """Replace the internal random generator with a fresh one."""
        self._rng = _random.Random(seed)
