"""Thread-safe sensor data registry.

Sits between sensor threads and the Tkinter UI.  Sensor threads write
via update(); the main thread reads via read_all() or subscribes
callbacks that fire on root.after().
"""

import threading
import time


class SensorRegistry:
    """Thread-safe store for the latest reading from each sensor.

    Usage:
        registry = SensorRegistry(root)   # root = tk.Tk
        registry.update("bme280", {"temperature_c": 36.7, "error": None, ...})
        snap = registry.read_all()
    """

    def __init__(self, root):
        self._lock = threading.Lock()
        self._data = {}           # {sensor_name: data_dict}
        self._errors = {}         # {sensor_name: consecutive_error_count}
        self._callbacks = []
        self._root = root
        self._ui_interval = 250   # ms
        self._ui_scheduled = False

    # ------------------------------------------------------------------
    # Write (called from any thread)
    # ------------------------------------------------------------------
    def update(self, name, data):
        """Store a sensor reading.

        Args:
            name: sensor name string (e.g. 'bme280')
            data: dict — must include 'timestamp' and 'error' keys.
        """
        with self._lock:
            self._data[name] = data

        # Track consecutive errors
        if data.get("error"):
            self._errors[name] = self._errors.get(name, 0) + 1
        else:
            self._errors[name] = 0

        # Schedule UI push (avoids flooding the main thread)
        self._schedule_ui_push()

    def _schedule_ui_push(self):
        """Rate-limited UI callback scheduling."""
        if not self._ui_scheduled:
            self._ui_scheduled = True
            try:
                self._root.after(self._ui_interval, self._push_to_ui)
            except Exception:
                pass  # root may be destroyed during shutdown

    def _push_to_ui(self):
        """Fire all registered callbacks with a snapshot of current data."""
        self._ui_scheduled = False
        try:
            snapshot = self.read_all()
        except Exception:
            return
        for cb in self._callbacks:
            try:
                cb(snapshot)
            except Exception as e:
                print(f"[registry] callback error: {e}")

    # ------------------------------------------------------------------
    # Read
    # ------------------------------------------------------------------
    def read(self, name):
        """Return the latest data dict for one sensor, or None."""
        with self._lock:
            return self._data.get(name)

    def read_all(self):
        """Return a shallow copy of all sensor data."""
        with self._lock:
            return dict(self._data)

    def error_count(self, name):
        """Return the consecutive error count for a sensor."""
        with self._lock:
            return self._errors.get(name, 0)

    # ------------------------------------------------------------------
    # Subscriptions
    # ------------------------------------------------------------------
    def subscribe(self, callback):
        """Register a callback(snapshot_dict) — called on the main thread."""
        self._callbacks.append(callback)

    def unsubscribe(self, callback):
        """Remove a previously registered callback."""
        try:
            self._callbacks.remove(callback)
        except ValueError:
            pass
