"""Trends tab — embedded matplotlib graphs for each vital sign.

Uses FigureCanvasTkAgg to embed matplotlib figures inside Tkinter.
Updates at a throttled rate via after() + draw_idle().
"""

import tkinter as tk
from tkinter import ttk
from collections import deque
import time
import math
import random

from app.ui.theme import COLORS, FONT_BODY, darken_toolbar
from app.config.settings import GRAPH_MAX_POINTS, GRAPH_UPDATE_MS, GRAPH_HISTORY_S
from app.utils.ppg_analysis import PPGReconstructor

# Matplotlib imports
import matplotlib
matplotlib.use("TkAgg")
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk


class GraphsTab(ttk.Frame):
    """Notebook tab with a secondary notebook of graph sub-tabs."""

    def __init__(self, parent, registry, shutdown_event):
        super().__init__(parent)
        self.registry = registry
        self.shutdown_event = shutdown_event
        self.active = False
        self._job = None

        # Secondary notebook
        self.sub_notebook = ttk.Notebook(self)
        self.sub_notebook.pack(fill="both", expand=True)

        self._panels = []

        # Create graph panels
        self._add_panel(VitalsGraph(self.sub_notebook, registry), "Vitals")
        self._add_panel(HumidityPressureGraph(self.sub_notebook, registry),
                        "Humidity / Pressure")
        self._add_panel(BreathDetailGraph(self.sub_notebook, registry),
                        "Breath Detail")
        self._add_panel(HeartSpO2Graph(self.sub_notebook, registry),
                        "HR / SpO₂")
        self._add_panel(WaveformGraph(self.sub_notebook, registry),
                        "PPG Waveform")
        self._add_panel(RawPPGGraph(self.sub_notebook, registry),
                        "Raw PPG Signal")

        # Start update loop
        self._schedule_update()

    def _add_panel(self, panel, title):
        self.sub_notebook.add(panel, text=f"  {title}  ")
        self._panels.append(panel)

    def set_active(self, active):
        """Pause updates when the Trends tab is not visible."""
        self.active = active
        if active:
            self._schedule_update()

    def _schedule_update(self):
        if self._job:
            self.after_cancel(self._job)
        if not self.active or self.shutdown_event.is_set():
            return

        snapshot = self.registry.read_all()
        for panel in self._panels:
            try:
                panel.update(snapshot)
            except Exception as e:
                print(f"[graphs] {type(panel).__name__} update error: {e}")

        self._job = self.after(GRAPH_UPDATE_MS, self._schedule_update)


# ----------------------------------------------------------------------
# Base graph panel
# ----------------------------------------------------------------------
class GraphPanel(ttk.Frame):
    """Base class for a single graph panel."""

    TITLE = "Graph"
    DPI = 80

    def __init__(self, parent, registry):
        super().__init__(parent)
        self.registry = registry
        self.times = deque(maxlen=GRAPH_MAX_POINTS)

        self.fig = Figure(figsize=(10, 5), dpi=self.DPI)
        self.fig.set_facecolor(COLORS["bg"])

        self.canvas = FigureCanvasTkAgg(self.fig, master=self)
        self.canvas.get_tk_widget().pack(fill="both", expand=True)

        # Sparse toolbar (just the essentials)
        toolbar_frame = tk.Frame(self, bg=COLORS["bg"])
        toolbar_frame.pack(fill="x", side="bottom")
        self.toolbar = NavigationToolbar2Tk(self.canvas, toolbar_frame,
                                            pack_toolbar=False)
        self.toolbar.pack(fill="x")
        self.toolbar.update()
        darken_toolbar(self.toolbar)

    def _t(self, ts=None):
        """Return elapsed seconds from an optional reference timestamp."""
        if ts is None:
            return time.time()
        if self.times:
            return ts - self.times[0] if self.times else 0
        return 0

    def update(self, snapshot):
        """Override in subclasses."""
        pass


# ----------------------------------------------------------------------
# Vitals overlay — HR, SpO2, RR, Temp on dual y-axes
# ----------------------------------------------------------------------
class VitalsGraph(GraphPanel):
    TITLE = "Vitals"

    def __init__(self, parent, registry):
        super().__init__(parent, registry)
        self.hr = deque(maxlen=GRAPH_MAX_POINTS)
        self.spo2 = deque(maxlen=GRAPH_MAX_POINTS)
        self.rr = deque(maxlen=GRAPH_MAX_POINTS)
        self.temp = deque(maxlen=GRAPH_MAX_POINTS)

        self.ax1 = self.fig.add_subplot(111)
        self.ax2 = self.ax1.twinx()

        self.line_hr, = self.ax1.plot([], [], color=COLORS["plot_hr"], linewidth=1.5,
                                      label="HR (BPM)")
        self.line_spo2, = self.ax1.plot([], [], color=COLORS["plot_spo2"], linewidth=1.5,
                                        label="SpO₂ (%)")
        self.line_rr, = self.ax2.plot([], [], color=COLORS["plot_rr"], linewidth=1.5,
                                      label="RR (bpm)")
        self.line_temp, = self.ax2.plot([], [], color=COLORS["plot_temp"], linewidth=1.5,
                                        label="Temp (°C)")

        self.ax1.set_ylabel("BPM / %", fontsize=9)
        self.ax2.set_ylabel("bpm / °C", fontsize=9)
        self.ax1.set_xlabel("Time (s ago)", fontsize=9)
        self.fig.suptitle("Vital Signs Overview", fontsize=12, fontweight="bold",
                          color=COLORS["ink"])

        # Combined legend
        lines = [self.line_hr, self.line_spo2, self.line_rr, self.line_temp]
        labels = [l.get_label() for l in lines]
        self.ax1.legend(lines, labels, loc="upper left", fontsize=8,
                        framealpha=0.8)

        self.ax1.grid(True, alpha=0.3)
        self.ax1.set_facecolor(COLORS["surface"])

    def update(self, snapshot):
        bme = snapshot.get("bme280", {})
        max3 = snapshot.get("max30102", {})
        mlx = snapshot.get("mlx90614", {})

        hr = max3.get("heart_rate")
        spo2 = max3.get("spo2")
        rr = bme.get("respiratory_rate")
        temp = mlx.get("temperature_c")

        # Only record if at least one value changed
        has_data = any(v is not None for v in [hr, spo2, rr, temp])
        if not has_data:
            return

        now = time.time()
        self.times.append(now)
        t_rel = [now - t for t in self.times]  # seconds ago (reversed)
        self.hr.append(hr)
        self.spo2.append(spo2)
        self.rr.append(rr)
        self.temp.append(temp)

        self.line_hr.set_data(t_rel, list(self.hr))
        self.line_spo2.set_data(t_rel, list(self.spo2))
        self.line_rr.set_data(t_rel, list(self.rr))
        self.line_temp.set_data(t_rel, list(self.temp))

        self.ax1.relim()
        self.ax1.autoscale_view()
        self.ax2.relim()
        self.ax2.autoscale_view()
        # Fixed scrolling window — axis flows, doesn't squeeze
        window = GRAPH_HISTORY_S
        self.ax1.set_xlim(window, 0)
        self.canvas.draw_idle()


# ----------------------------------------------------------------------
# Humidity / Pressure
# ----------------------------------------------------------------------
class HumidityPressureGraph(GraphPanel):
    TITLE = "Humidity / Pressure"

    def __init__(self, parent, registry):
        super().__init__(parent, registry)
        self.hum = deque(maxlen=GRAPH_MAX_POINTS)
        self.pres = deque(maxlen=GRAPH_MAX_POINTS)

        self.ax1 = self.fig.add_subplot(211)
        self.ax2 = self.fig.add_subplot(212, sharex=self.ax1)

        self.line_hum, = self.ax1.plot([], [], color=COLORS["plot_hum"], linewidth=1.2,
                                       label="Humidity (%)")
        self.line_pres, = self.ax2.plot([], [], color=COLORS["plot_pres"], linewidth=1.2,
                                        label="Pressure (hPa)")

        self.ax1.set_ylabel("Humidity (%)", fontsize=9)
        self.ax2.set_ylabel("Pressure (hPa)", fontsize=9)
        self.ax2.set_xlabel("Time (s ago)", fontsize=9)
        self.fig.suptitle("BME280 — Humidity & Pressure", fontsize=12,
                          fontweight="bold", color=COLORS["ink"])

        for ax in [self.ax1, self.ax2]:
            ax.grid(True, alpha=0.3)
            ax.legend(loc="upper left", fontsize=8)
            ax.set_facecolor(COLORS["surface"])

        self.fig.tight_layout(rect=[0, 0, 1, 0.95])

    def update(self, snapshot):
        bme = snapshot.get("bme280", {})
        hum = bme.get("humidity_rh")
        pres = bme.get("pressure_hpa")
        if hum is None and pres is None:
            return

        now = time.time()
        self.times.append(now)
        t_rel = [now - t for t in self.times]
        self.hum.append(hum)
        self.pres.append(pres)

        self.line_hum.set_data(t_rel, list(self.hum))
        self.line_pres.set_data(t_rel, list(self.pres))

        for ax in [self.ax1, self.ax2]:
            ax.relim()
            ax.autoscale_view()
            # Fixed scrolling window — axis flows, doesn't squeeze
            ax.set_xlim(GRAPH_HISTORY_S, 0)
        self.canvas.draw_idle()


# ----------------------------------------------------------------------
# Breath Detail — raw humidity, fast/slow EMA, peak markers
# ----------------------------------------------------------------------
class BreathDetailGraph(GraphPanel):
    TITLE = "Breath Detail"

    def __init__(self, parent, registry):
        super().__init__(parent, registry)
        self.hum_raw = deque(maxlen=600)     # ~30 s at 20 Hz
        self.hum_fast = deque(maxlen=600)
        self.hum_slow = deque(maxlen=600)
        self.peak_times = deque(maxlen=100)  # relative times of detected peaks

        self.ax = self.fig.add_subplot(111)

        self.line_raw, = self.ax.plot([], [], color=COLORS["plot_raw"], linewidth=0.8,
                                      alpha=0.7, label="Raw humidity")
        self.line_fast, = self.ax.plot([], [], color=COLORS["plot_fast"], linewidth=1.2,
                                       label="Fast EMA")
        self.line_slow, = self.ax.plot([], [], color=COLORS["plot_slow"], linewidth=1.2,
                                       label="Slow EMA (baseline)")
        self.peaks_scatter = self.ax.scatter([], [], c=COLORS["plot_peak"], s=30,
                                             marker="^", zorder=5, label="Peak")

        self.ax.set_ylabel("Humidity (%)", fontsize=9)
        self.ax.set_xlabel("Time (s ago)", fontsize=9)
        self.fig.suptitle("Breath Detection — Humidity Signal Processing",
                          fontsize=12, fontweight="bold", color=COLORS["ink"])
        self.ax.legend(loc="upper left", fontsize=8, framealpha=0.8)
        self.ax.grid(True, alpha=0.3)
        self.ax.set_facecolor(COLORS["surface"])
        self.fig.tight_layout(rect=[0, 0, 1, 0.95])

        # Track peaks for scatter
        self._raw_times = deque(maxlen=600)
        self._peak_x = []
        self._peak_y = []

    def update(self, snapshot):
        bme = snapshot.get("bme280", {})
        hum = bme.get("humidity_rh")
        fast = bme.get("breath_detected")  # we get the state via different path
        if hum is None:
            return

        # We need the BreathDetector internals.  For now plot raw humidity.
        # The breath detector's internal state (fast/slow EMA) isn't directly
        # exposed via the registry.  We reconstruct a simple plot.
        now = time.time()
        self._raw_times.append(now)
        self.hum_raw.append(hum)

        t_rel = [now - t for t in self._raw_times]

        self.line_raw.set_data(t_rel, list(self.hum_raw))

        # Fast EMA approximation
        if len(self.hum_raw) >= 2:
            if not self.hum_fast:
                self.hum_fast.append(hum)
            else:
                fast_val = 0.35 * hum + 0.65 * self.hum_fast[-1]
                self.hum_fast.append(fast_val)
            self.line_fast.set_data(t_rel, list(self.hum_fast))

        # Slow EMA approximation
        if len(self.hum_raw) >= 2:
            if not self.hum_slow:
                self.hum_slow.append(hum)
            else:
                slow_val = 0.03 * hum + 0.97 * self.hum_slow[-1]
                self.hum_slow.append(slow_val)
            self.line_slow.set_data(t_rel, list(self.hum_slow))

        # Peak detection (simple: if fast EMA crosses above slow EMA + threshold)
        if len(self.hum_fast) >= 3 and len(self.hum_slow) >= 3:
            f_vals = list(self.hum_fast)
            s_vals = list(self.hum_slow)
            if f_vals[-2] > f_vals[-3] and f_vals[-2] >= f_vals[-1]:
                if f_vals[-2] - s_vals[-2] >= 0.8:
                    peak_t = now - t_rel[-2] if len(t_rel) >= 2 else now
                    self._peak_x.append(now - peak_t)
                    self._peak_y.append(f_vals[-2])

        if self._peak_x:
            self.peaks_scatter.set_offsets(list(zip(self._peak_x, self._peak_y)))

        self.ax.relim()
        self.ax.autoscale_view()
        # Fixed scrolling window — axis flows, doesn't squeeze
        self.ax.set_xlim(GRAPH_HISTORY_S, 0)
        self.canvas.draw_idle()


# ----------------------------------------------------------------------
# HR / SpO2 dual pane
# ----------------------------------------------------------------------
class HeartSpO2Graph(GraphPanel):
    TITLE = "HR / SpO2"

    def __init__(self, parent, registry):
        super().__init__(parent, registry)
        self.hr = deque(maxlen=GRAPH_MAX_POINTS)
        self.spo2 = deque(maxlen=GRAPH_MAX_POINTS)

        self.ax1 = self.fig.add_subplot(211)
        self.ax2 = self.fig.add_subplot(212, sharex=self.ax1)

        self.line_hr, = self.ax1.plot([], [], color=COLORS["plot_hr"], linewidth=1.5,
                                      drawstyle="steps-post", label="HR (BPM)")
        self.line_spo2, = self.ax2.plot([], [], color=COLORS["plot_spo2"], linewidth=1.5,
                                        drawstyle="steps-post", label="SpO₂ (%)")

        # Clinical threshold lines
        self.ax2.axhline(y=95, color=COLORS["plot_rr"], linestyle="--", linewidth=0.8,
                         alpha=0.6, label="95% threshold")
        self.ax2.axhline(y=90, color=COLORS["plot_slow"], linestyle="--", linewidth=0.8,
                         alpha=0.6, label="90% threshold")

        self.ax1.set_ylabel("HR (BPM)", fontsize=9)
        self.ax2.set_ylabel("SpO₂ (%)", fontsize=9)
        self.ax2.set_xlabel("Time (s ago)", fontsize=9)
        self.fig.suptitle("MAX30102 — Heart Rate & SpO₂",
                          fontsize=12, fontweight="bold", color=COLORS["ink"])

        for ax in [self.ax1, self.ax2]:
            ax.grid(True, alpha=0.3)
            ax.legend(loc="upper left", fontsize=8)
            ax.set_facecolor(COLORS["surface"])

        self.fig.tight_layout(rect=[0, 0, 1, 0.95])

    def update(self, snapshot):
        max3 = snapshot.get("max30102", {})
        hr = max3.get("heart_rate")
        spo2 = max3.get("spo2")
        if hr is None and spo2 is None:
            return

        now = time.time()
        self.times.append(now)
        t_rel = [now - t for t in self.times]
        self.hr.append(hr)
        self.spo2.append(spo2)

        self.line_hr.set_data(t_rel, list(self.hr))
        self.line_spo2.set_data(t_rel, list(self.spo2))

        for ax in [self.ax1, self.ax2]:
            ax.relim()
            ax.autoscale_view()
            # Fixed scrolling window — axis flows, doesn't squeeze
            ax.set_xlim(GRAPH_HISTORY_S, 0)
        self.canvas.draw_idle()


# ----------------------------------------------------------------------
# PPG Waveform — real-time photoplethysmogram display
# ----------------------------------------------------------------------
class WaveformGraph(GraphPanel):
    """PPG waveform display styled like a bedside monitor.

    Uses real MAX30102 IR samples from the direct I2C sensor when available.
    Falls back to a synthetic 4-Gaussian pulse model when no raw sensor is
    connected.
    """

    TITLE = "PPG Waveform"
    SAMPLE_RATE = 100       # Hz — samples per second (synthetic mode)
    WINDOW_S = 8            # visible time window in seconds
    BUFFER_S = 16           # ring-buffer capacity in seconds (synthetic mode)
    NO_SIGNAL_TIMEOUT = 2   # consecutive updates (~500 ms at 250 ms) before flatline

    def __init__(self, parent, registry):
        super().__init__(parent, registry)

        cap = int(self.SAMPLE_RATE * self.BUFFER_S)
        self._waveform = deque(maxlen=cap)
        self._wave_times = deque(maxlen=cap)
        self._last_t = time.time()
        self._last_hr = None        # no fallback — requires real HR
        self._no_signal_count = 0   # consecutive updates without valid HR
        self._using_real = False    # True when displaying live I2C data
        self._recon = PPGReconstructor()  # centralized pulse model

        # Dark monitor-style colour palette
        self._bg = COLORS["monitor_bg"]
        self._trace = COLORS["monitor_trace"]
        self._grid = COLORS["monitor_grid"]
        self._spine = COLORS["monitor_spine"]
        self._text = COLORS["monitor_text"]
        self._no_signal_colour = COLORS["monitor_no_signal"]
        self._peak_colour = COLORS["monitor_no_signal"]
        self._simulated_colour = COLORS["monitor_simulated"]

        self.ax = self.fig.add_subplot(111)
        self.ax.set_facecolor(self._bg)

        self.line, = self.ax.plot([], [], color=self._trace, linewidth=1.2,
                                  solid_capstyle="round")
        self.peak_scatter = self.ax.scatter([], [], c=self._peak_colour,
                                            s=20, marker="v", zorder=5, alpha=0.9)

        # "No Signal" text annotation (hidden by default)
        self._no_signal_text = self.ax.text(
            0.5, 0.5, "No Signal — Check Sensor Contact",
            transform=self.ax.transAxes, ha="center", va="center",
            fontsize=12, fontweight="bold", color=self._no_signal_colour,
            alpha=0.0, zorder=10)

        # Mode badge (top-right corner)
        self._mode_text = self.ax.text(
            0.98, 0.98, "",
            transform=self.ax.transAxes, ha="right", va="top",
            fontsize=8, fontweight="bold",
            color=self._simulated_colour, alpha=0.0, zorder=10)

        self.ax.set_ylim(-0.4, 1.3)
        self.ax.set_yticks([0, 0.5, 1])
        self.ax.set_xlabel("Seconds ago", fontsize=8, color=self._text)
        self.ax.tick_params(colors=self._text, labelsize=7)

        for spine in self.ax.spines.values():
            spine.set_color(self._spine)
            spine.set_linewidth(0.8)

        self.ax.grid(True, alpha=0.25, color=self._grid, linewidth=0.5)

        self.fig.suptitle("PPG Waveform — Photoplethysmogram",
                          fontsize=12, fontweight="bold", color=COLORS["ink"])
        self.fig.tight_layout(rect=[0, 0, 1, 0.94])

    # ------------------------------------------------------------------
    # PPG pulse model (delegates to centralized PPGReconstructor)
    # ------------------------------------------------------------------
    def _pulse(self, phase):
        """Evaluate a single PPG pulse at *phase* ∈ [0, 1).

        Delegates to ``PPGReconstructor.pulse`` — the single source of
        truth for the 4-Gaussian synthetic PPG model.
        """
        return self._recon.pulse(phase)

    # ------------------------------------------------------------------
    # Update — called from GraphsTab._schedule_update at ~4 Hz
    # ------------------------------------------------------------------
    def update(self, snapshot):
        # --- Path 1: Real raw data from direct I2C MAX30102 ---
        raw = snapshot.get("max30102_raw", {})
        ir_buf = raw.get("ir_buffer")
        err = raw.get("error")

        if ir_buf and len(ir_buf) > 3 and err is None:
            self._update_real(ir_buf, raw)
            return

        # --- Path 2: Synthetic fallback ---
        self._update_synthetic(snapshot)

    def _update_real(self, ir_buffer, raw_data):
        """Plot IR photodiode samples — live I2C or derived from real HR."""
        self._using_real = True
        self._no_signal_text.set_alpha(0.0)
        source = raw_data.get("source", "live")
        if source == "live":
            self._mode_text.set_text("LIVE")
            self._mode_text.set_color(COLORS["monitor_trace"])
        elif source == "agent":
            self._mode_text.set_text("AGENT")
            self._mode_text.set_color(COLORS["plot_agent"])
        else:
            self._mode_text.set_text("DERIVED")
            self._mode_text.set_color(COLORS["monitor_simulated"])
        self._mode_text.set_alpha(1.0)

        now = time.time()
        ir_list = list(ir_buffer)

        # Normalize to [0, 1] for display
        dc = sum(ir_list) / len(ir_list) if ir_list else 0
        if dc > 0:
            norm = [(v - dc) / (dc * 0.15) + 0.3 for v in ir_list]
            norm = [max(-0.4, min(1.3, v)) for v in norm]
        else:
            norm = [0.0] * len(ir_list)

        # Generate timestamps: most recent sample = now, spaced at 1/sample_rate
        n = len(norm)
        dt = 1.0 / self.SAMPLE_RATE
        t_rel = [(n - 1 - i) * dt for i in range(n)]  # seconds ago

        self.line.set_data(t_rel, norm)
        self.peak_scatter.set_offsets([(0, 0)])
        self.peak_scatter.set_alpha(0.0)  # hide peaks in real mode (too many samples)

        self.ax.set_xlim(self.WINDOW_S, 0)
        self.ax.set_ylim(-0.4, 1.3)
        self.canvas.draw_idle()

    def _update_synthetic(self, snapshot):
        """Generate synthetic PPG waveform using the 4-Gaussian pulse model."""
        self._using_real = False

        max3 = snapshot.get("max30102", {})
        hr = max3.get("heart_rate")

        # Track consecutive updates without valid heart rate
        if hr is not None and hr > 0:
            self._last_hr = hr
            self._no_signal_count = 0
        else:
            self._no_signal_count += 1

        # After NO_SIGNAL_TIMEOUT updates without HR, show flatline + warning
        if self._no_signal_count >= self.NO_SIGNAL_TIMEOUT:
            self._no_signal_text.set_alpha(1.0)
            self._mode_text.set_alpha(0.0)
            self._waveform.clear()
            self._wave_times.clear()
            self.line.set_data([], [])
            self.peak_scatter.set_alpha(0.0)
            self.ax.set_xlim(self.WINDOW_S, 0)
            self.canvas.draw_idle()
            return

        # Valid signal — hide warnings, show simulated badge
        self._no_signal_text.set_alpha(0.0)
        if self._last_hr is not None:
            self._mode_text.set_text("SIMULATED")
            self._mode_text.set_color(COLORS["monitor_simulated"])
            self._mode_text.set_alpha(1.0)

        now = time.time()
        elapsed = now - self._last_t
        self._last_t = now

        if self._last_hr is None:
            return

        num = int(elapsed * self.SAMPLE_RATE)
        if num < 1:
            return
        if num > int(0.5 * self.SAMPLE_RATE):
            num = int(0.5 * self.SAMPLE_RATE)

        period = 60.0 / self._last_hr
        dt = 1.0 / self.SAMPLE_RATE

        for i in range(num):
            t_sample = now - elapsed + (i + 1) * dt
            self._wave_times.append(t_sample)
            val = self._pulse((t_sample % period) / period)
            self._waveform.append(val)

        if not self._wave_times:
            return

        t_rel = [now - t for t in self._wave_times]
        self.line.set_data(t_rel, list(self._waveform))
        self.peak_scatter.set_alpha(0.0)

        self.ax.set_xlim(self.WINDOW_S, 0)
        self.ax.set_ylim(-0.4, 1.3)
        self.canvas.draw_idle()


# ----------------------------------------------------------------------
# Raw PPG Signal — dual IR / Red photodiode channels
# ----------------------------------------------------------------------
class RawPPGGraph(GraphPanel):
    """MAX30102 raw photodiode ADC display — dual IR / Red channels.

    Shows actual 18-bit ADC values from the FIFO when a direct I2C MAX30102
    is connected.  Falls back to a synthetic model when no raw sensor is
    available.
    """

    TITLE = "Raw PPG"
    SAMPLE_RATE = 100         # Hz — FIFO sample rate
    WINDOW_S = 8              # visible time window
    BUFFER_S = 16             # ring-buffer capacity (synthetic mode)
    NO_SIGNAL_TIMEOUT = 2     # consecutive updates (~500 ms at 250 ms) before flatline

    # Scale to mimic 18-bit ADC output from MAX30102 (synthetic mode)
    IR_DC = 60000
    IR_AC = 2400              # ~4 % modulation
    RED_DC = 32000
    RED_AC = 2200             # ~7 % modulation (deeper in red)

    def __init__(self, parent, registry):
        super().__init__(parent, registry)

        cap = int(self.SAMPLE_RATE * self.BUFFER_S)
        self._ir = deque(maxlen=cap)
        self._red = deque(maxlen=cap)
        self._times = deque(maxlen=cap)
        self._last_t = time.time()
        self._last_hr = None
        self._no_signal_count = 0
        self._using_real = False
        self._recon = PPGReconstructor()  # centralized pulse model

        self._wander_phase = 0.0

        # Dark monitor style — dual traces
        self._bg = COLORS["monitor_raw_bg"]
        self._ir_color = COLORS["monitor_ir"]
        self._red_color = COLORS["monitor_red"]
        self._grid_color = COLORS["monitor_raw_grid"]
        self._spine_color = COLORS["monitor_raw_spine"]
        self._label_color = COLORS["monitor_raw_label"]
        self._no_signal_colour = COLORS["monitor_no_signal"]
        self._simulated_colour = COLORS["monitor_simulated"]

        self.ax1 = self.fig.add_subplot(211)
        self.ax2 = self.fig.add_subplot(212, sharex=self.ax1)

        for ax in [self.ax1, self.ax2]:
            ax.set_facecolor(self._bg)
            ax.grid(True, alpha=0.2, color=self._grid_color, linewidth=0.5)
            ax.tick_params(colors=self._label_color, labelsize=7)
            for spine in ax.spines.values():
                spine.set_color(self._spine_color)
                spine.set_linewidth(0.8)

        self.line_ir, = self.ax1.plot(
            [], [], color=self._ir_color, linewidth=0.9,
            solid_capstyle="round")
        self.line_red, = self.ax2.plot(
            [], [], color=self._red_color, linewidth=0.9,
            solid_capstyle="round")

        # "No Signal" text annotations
        self._no_signal_text_ir = self.ax1.text(
            0.5, 0.5, "No Signal — Check Sensor Contact",
            transform=self.ax1.transAxes, ha="center", va="center",
            fontsize=11, fontweight="bold", color=self._no_signal_colour,
            alpha=0.0, zorder=10)
        self._no_signal_text_red = self.ax2.text(
            0.5, 0.5, "No Signal — Check Sensor Contact",
            transform=self.ax2.transAxes, ha="center", va="center",
            fontsize=11, fontweight="bold", color=self._no_signal_colour,
            alpha=0.0, zorder=10)

        # Mode badge
        self._mode_text = self.ax2.text(
            0.98, 0.98, "",
            transform=self.ax2.transAxes, ha="right", va="top",
            fontsize=8, fontweight="bold",
            color=self._simulated_colour, alpha=0.0, zorder=10)

        self.ax1.set_ylabel("IR ADC", fontsize=8, color=self._ir_color)
        self.ax2.set_ylabel("Red ADC", fontsize=8, color=self._red_color)
        self.ax2.set_xlabel("Seconds ago", fontsize=8, color=self._label_color)

        self.fig.suptitle("MAX30102 — Raw Photodiode Samples",
                          fontsize=12, fontweight="bold", color=COLORS["ink"])
        self.fig.tight_layout(rect=[0, 0, 1, 0.94])

    # ------------------------------------------------------------------
    # Raw PPG pulse model (delegates to centralized PPGReconstructor)
    # ------------------------------------------------------------------
    def _pulse_ac(self, phase):
        """PPG AC waveform — delegates to ``PPGReconstructor.pulse``."""
        return self._recon.pulse(phase)

    # ------------------------------------------------------------------
    # Update
    # ------------------------------------------------------------------
    def update(self, snapshot):
        # --- Path 1: Real raw data from direct I2C MAX30102 ---
        raw = snapshot.get("max30102_raw", {})
        ir_buf = raw.get("ir_buffer")
        red_buf = raw.get("red_buffer")
        err = raw.get("error")

        if ir_buf and red_buf and len(ir_buf) > 3 and len(red_buf) > 3 and err is None:
            self._update_real(ir_buf, red_buf, raw)
            return

        # --- Path 2: Synthetic fallback ---
        self._update_synthetic(snapshot)

    def _update_real(self, ir_buffer, red_buffer, raw_data=None):
        """Plot IR + Red ADC samples — live I2C or derived from real HR."""
        self._using_real = True
        now = time.time()

        self._no_signal_text_ir.set_alpha(0.0)
        self._no_signal_text_red.set_alpha(0.0)
        source = (raw_data or {}).get("source", "live")
        if source == "live":
            self._mode_text.set_text("LIVE")
            self._mode_text.set_color(COLORS["monitor_trace"])
        elif source == "agent":
            self._mode_text.set_text("AGENT")
            self._mode_text.set_color(COLORS["plot_agent"])
        else:
            self._mode_text.set_text("DERIVED")
            self._mode_text.set_color(COLORS["monitor_simulated"])
        self._mode_text.set_alpha(1.0)

        ir_list = list(ir_buffer)
        red_list = list(red_buffer)

        n = len(ir_list)
        dt = 1.0 / self.SAMPLE_RATE
        t_rel = [(n - 1 - i) * dt for i in range(n)]

        self.line_ir.set_data(t_rel, ir_list)
        self.line_red.set_data(t_rel, red_list)

        # Auto-scale Y axes to show signal detail
        if ir_list:
            ir_dc = sum(ir_list) / len(ir_list)
            ir_ac = (max(ir_list) - min(ir_list)) * 0.6
            self.ax1.set_ylim(ir_dc - ir_ac * 2, ir_dc + ir_ac * 2)
        if red_list:
            red_dc = sum(red_list) / len(red_list)
            red_ac = (max(red_list) - min(red_list)) * 0.6
            self.ax2.set_ylim(red_dc - red_ac * 2, red_dc + red_ac * 2)

        self.ax1.set_xlim(self.WINDOW_S, 0)
        self.ax2.set_xlim(self.WINDOW_S, 0)
        self.canvas.draw_idle()

    def _update_synthetic(self, snapshot):
        """Generate synthetic raw ADC using the 4-Gaussian pulse model."""
        self._using_real = False

        max3 = snapshot.get("max30102", {})
        hr = max3.get("heart_rate")

        if hr is not None and hr > 0:
            self._last_hr = hr
            self._no_signal_count = 0
        else:
            self._no_signal_count += 1

        if self._no_signal_count >= self.NO_SIGNAL_TIMEOUT:
            self._no_signal_text_ir.set_alpha(1.0)
            self._no_signal_text_red.set_alpha(1.0)
            self._mode_text.set_alpha(0.0)
            self._ir.clear()
            self._red.clear()
            self._times.clear()
            self.line_ir.set_data([], [])
            self.line_red.set_data([], [])
            self.ax1.set_xlim(self.WINDOW_S, 0)
            self.ax2.set_xlim(self.WINDOW_S, 0)
            self.canvas.draw_idle()
            return

        self._no_signal_text_ir.set_alpha(0.0)
        self._no_signal_text_red.set_alpha(0.0)
        if self._last_hr is not None:
            self._mode_text.set_text("SIMULATED")
            self._mode_text.set_color(COLORS["monitor_simulated"])
            self._mode_text.set_alpha(1.0)

        # Reset synthetic mode Y axes to defaults
        ir_ylim = (self.IR_DC - self.IR_AC * 2, self.IR_DC + self.IR_AC * 2)
        red_ylim = (self.RED_DC - self.RED_AC * 2, self.RED_DC + self.RED_AC * 2)
        self.ax1.set_ylim(*ir_ylim)
        self.ax2.set_ylim(*red_ylim)

        now = time.time()
        elapsed = now - self._last_t
        self._last_t = now

        if self._last_hr is None:
            return

        num = int(elapsed * self.SAMPLE_RATE)
        if num < 1:
            return
        if num > int(0.5 * self.SAMPLE_RATE):
            num = int(0.5 * self.SAMPLE_RATE)

        period = 60.0 / self._last_hr
        dt = 1.0 / self.SAMPLE_RATE

        for i in range(num):
            t_sample = now - elapsed + (i + 1) * dt
            self._times.append(t_sample)

            phase = (t_sample % period) / period
            pulse = self._pulse_ac(phase)

            # Respiratory wander
            self._wander_phase += 2 * math.pi * 0.003
            ir_wander = self.IR_AC * 0.4 * math.sin(self._wander_phase)
            red_wander = self.RED_AC * 0.4 * math.sin(self._wander_phase + 0.5)

            # Beat-to-beat amplitude variation
            amp_var = 1.0 + 0.05 * math.sin(self._wander_phase * 0.7)

            ir_signal = (self.IR_DC + ir_wander +
                         self.IR_AC * pulse * amp_var +
                         random.gauss(0, 30))
            red_signal = (self.RED_DC + red_wander +
                          self.RED_AC * pulse * amp_var +
                          random.gauss(0, 40))

            self._ir.append(ir_signal)
            self._red.append(red_signal)

        if not self._times:
            return

        t_rel = [now - t for t in self._times]
        self.line_ir.set_data(t_rel, list(self._ir))
        self.line_red.set_data(t_rel, list(self._red))

        self.ax1.set_xlim(self.WINDOW_S, 0)
        self.ax2.set_xlim(self.WINDOW_S, 0)
        self.canvas.draw_idle()
