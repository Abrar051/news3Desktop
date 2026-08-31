"""Abstract base class for sensors and a reusable polling thread."""

import threading
import time


class SensorBase:
    """Base class for all NEWS2 sensor drivers.

    Subclasses must implement:
        poll() -> dict   Return a dict with sensor values and optional 'error'.
        name   (property or class attribute)
        poll_interval_s  (float, seconds between polls)
    """

    name = "base"
    poll_interval_s = 1.0

    def __init__(self, registry, shutdown_event):
        """
        Args:
            registry: SensorRegistry instance (thread-safe).
            shutdown_event: threading.Event — set to signal stop.
        """
        self.registry = registry
        self.shutdown_event = shutdown_event
        self._connected = False

    @property
    def is_connected(self):
        return self._connected

    def poll(self):
        """Read the sensor.  Must be overridden.

        Returns:
            dict with sensor-specific keys plus optional 'error' (None on success).
        """
        raise NotImplementedError("Subclasses must implement poll()")

    def run(self):
        """Main polling loop.  Runs in a dedicated thread until shutdown."""
        while not self.shutdown_event.is_set():
            try:
                data = self.poll()
                data.setdefault("timestamp", time.time())
                self._connected = (data.get("error") is None)
            except Exception as e:
                data = {
                    "error": str(e),
                    "timestamp": time.time(),
                }
                self._connected = False

            self.registry.update(self.name, data)
            self.shutdown_event.wait(self.poll_interval_s)


class MockSensor(SensorBase):
    """A sensor that generates synthetic data for testing / demo mode.

    Override poll() with a custom generator, or use the built-in
    sine-wave helpers.

    Set `name` and `poll_interval_s` as class attributes on subclasses;
    they are read on init.  You can also pass them explicitly.
    """

    def __init__(self, registry, shutdown_event, name=None, interval=None):
        super().__init__(registry, shutdown_event)
        if name is not None:
            self.name = name
        if interval is not None:
            self.poll_interval_s = interval
        self._t0 = time.time()

    def _elapsed(self):
        return time.time() - self._t0

    @staticmethod
    def _sine(t, period=10, lo=0, hi=100):
        """Smooth sine between lo and hi with given period (seconds)."""
        import math
        mid = (lo + hi) / 2
        amp = (hi - lo) / 2
        return mid + amp * math.sin(2 * math.pi * t / period)

    @staticmethod
    def _jitter(base, pct=0.05):
        """Add ±pct random noise to base."""
        import random
        return base * (1 + random.uniform(-pct, pct))
