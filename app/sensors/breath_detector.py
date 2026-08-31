"""Breath detection algorithm — extracted from br_sp_news2.py.

Processes a live humidity signal using dual exponential moving averages
(fast / slow), peak detection above a threshold, and a refractory period
to avoid double-counting.  Outputs respiratory rate in breaths/min.
"""

import time
from collections import deque
from app.config.settings import (
    BREATH_FAST_ALPHA, BREATH_SLOW_ALPHA, BREATH_THRESH_RH,
    BREATH_MIN_INTERVAL, BREATH_TIMEOUT, BREATH_RR_WINDOW,
)


class BreathDetector:
    """Stateful breath detector.

    Usage:
        bd = BreathDetector()
        while True:
            humidity = read_sensor()
            detected, rr, state = bd.feed(humidity)
    """

    def __init__(self):
        self.reset()

    def reset(self):
        """Clear all internal state."""
        self.rh_fast = None
        self.rh_slow = None
        self.last_peak_t = -999.0
        self.hist = deque(maxlen=600)     # recent (t, rh_fast) points
        self.peak_times = deque()          # timestamps of recent peaks
        self._breath_just_detected = False

    def feed(self, humidity):
        """Process one humidity sample.

        Args:
            humidity: float — relative humidity in %

        Returns:
            (breath_detected: bool, rr: float, rh_fast: float or None,
             rh_slow: float or None, state: str)
        """
        t = time.time()

        # Initialise EMAs on first call
        if self.rh_fast is None:
            self.rh_fast = humidity
            self.rh_slow = humidity
        else:
            self.rh_fast = (BREATH_FAST_ALPHA * humidity +
                            (1 - BREATH_FAST_ALPHA) * self.rh_fast)
            self.rh_slow = (BREATH_SLOW_ALPHA * humidity +
                            (1 - BREATH_SLOW_ALPHA) * self.rh_slow)

        # Append to history
        self.hist.append((t, self.rh_fast))

        # Prune old peaks outside the RR window
        while self.peak_times and (t - self.peak_times[0] > BREATH_RR_WINDOW):
            self.peak_times.popleft()

        # Peak detection (needs at least 3 points)
        breath_detected = False
        if len(self.hist) >= 3:
            _t0, h0 = self.hist[-3]
            t1, h1 = self.hist[-2]
            _t2, h2 = self.hist[-1]

            is_peak = (h1 > h0) and (h1 >= h2)
            above_baseline = (h1 - self.rh_slow) >= BREATH_THRESH_RH
            outside_refractory = (t1 - self.last_peak_t) >= BREATH_MIN_INTERVAL

            if is_peak and above_baseline and outside_refractory:
                self.peak_times.append(t1)
                self.last_peak_t = t1
                breath_detected = True

        # Compute respiratory rate
        rr = 0.0
        state = "no breath"

        if t - self.last_peak_t <= BREATH_TIMEOUT:
            if len(self.peak_times) >= 2:
                intervals = [self.peak_times[i] - self.peak_times[i - 1]
                             for i in range(1, len(self.peak_times))]
                mean_interval = sum(intervals) / len(intervals)
                rr = 60.0 / mean_interval if mean_interval > 0 else 0.0
            state = "breathing"
        else:
            rr = 0.0
            state = "timeout / no recent breath"

        return breath_detected, rr, self.rh_fast, self.rh_slow, state
