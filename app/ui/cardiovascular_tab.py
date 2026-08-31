"""Cardiovascular tab — PPG-derived predictive features beyond NEWS2.

Displays metrics extracted from raw MAX30102 photoplethysmogram data:
  • HRV (SDNN, RMSSD, pNN50) — autonomic nervous system / vagal tone
  • Perfusion Index — peripheral perfusion marker
  • Waveform Morphology — upstroke slope, dicrotic notch ratio
  • Signal Quality — SNR, amplitude consistency, motion artifacts
  • RR Cross-check — respiration rate from PPG vs BME280 sensor

All metrics update at ~1 Hz from the SensorRegistry.
"""

import tkinter as tk
from tkinter import ttk
import time
from collections import deque

from app.ui.theme import COLORS, FONT_BODY, FONT_MONO, FONT_DISPLAY, score_colors
from app.ui.widgets import (FlatButton, make_card, ScrollableTab, tab_header)

# Matplotlib for tachogram
import matplotlib
matplotlib.use("TkAgg")
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg


# ---------------------------------------------------------------------------
# Threshold helpers
# ---------------------------------------------------------------------------
def _hrv_color_sdnn(sdnn):
    """Color SDNN by clinical concern."""
    if sdnn is None:
        return COLORS["ink_muted"]
    if sdnn >= 50:
        return COLORS["score0_ink"]   # good
    if sdnn >= 30:
        return COLORS["score1_ink"]   # borderline
    return COLORS["score3_ink"]       # low — concerning


def _hrv_color_rmssd(rmssd):
    """Color RMSSD by clinical concern."""
    if rmssd is None:
        return COLORS["ink_muted"]
    if rmssd >= 25:
        return COLORS["score0_ink"]
    if rmssd >= 15:
        return COLORS["score1_ink"]
    return COLORS["score3_ink"]


def _pi_color(pi):
    """Color Perfusion Index by clinical concern."""
    if pi is None:
        return COLORS["ink_muted"]
    if pi >= 1.0:
        return COLORS["score0_ink"]
    if pi >= 0.5:
        return COLORS["score1_ink"]
    return COLORS["score3_ink"]


def _trend_arrow(trend):
    return {"rising": "▲", "falling": "▼", "stable": "—"}.get(trend, "?")


# ---------------------------------------------------------------------------
# Cardiovascular Tab
# ---------------------------------------------------------------------------
class CardiovascularTab(ScrollableTab):
    """Notebook tab displaying all PPG-derived cardiovascular metrics."""

    REFRESH_MS = 1000   # update rate

    def __init__(self, parent, registry, db=None):
        super().__init__(parent)
        self.registry = registry
        self.db = db

        # History for sparklines
        self._hr_history = deque(maxlen=120)
        self._pi_history = deque(maxlen=120)
        self._sdnn_history = deque(maxlen=120)
        self._quality_history = deque(maxlen=120)
        self._ibi_history = deque(maxlen=200)

        tab_header(self.body, "CARDIOVASCULAR",
                   "PPG-Derived Predictive Features")
        self._build_hrv_panel()
        self._build_pi_panel()
        self._build_morphology_panel()
        self._build_quality_panel()
        self._build_rr_crosscheck_panel()
        self._build_tachogram()
        self._build_ppg_features_table()
        self._build_status()

        self._schedule_refresh()

    # ------------------------------------------------------------------
    # HRV Panel
    # ------------------------------------------------------------------
    def _build_hrv_panel(self):
        outer, inner = make_card(self._inner, "Heart Rate Variability")
        outer.pack(fill="x", padx=20, pady=(0, 10))

        desc = tk.Label(inner, text="Beat-to-beat interval variation — "
                        "reduced HRV predicts cardiac events & autonomic dysfunction",
                        font=(FONT_BODY, 8), fg=COLORS["ink_muted"],
                        bg=COLORS["surface"], anchor="w", justify="left")
        desc.pack(fill="x", pady=(0, 10))

        grid = tk.Frame(inner, bg=COLORS["surface"])
        grid.pack(fill="x")
        grid.grid_columnconfigure(0, weight=1)
        grid.grid_columnconfigure(1, weight=1)
        grid.grid_columnconfigure(2, weight=1)

        self._hrv_sdnn = self._make_metric(grid, "SDNN", "ms",
                                            "Global variability\n≥50 good, <30 low", 0, 0)
        self._hrv_rmssd = self._make_metric(grid, "RMSSD", "ms",
                                            "Vagal tone proxy\n≥25 good, <15 low", 0, 1)
        self._hrv_pnn50 = self._make_metric(grid, "pNN50", "%",
                                            "Prop. diffs >50ms\nHigher = better", 0, 2)

    # ------------------------------------------------------------------
    # Perfusion Index Panel
    # ------------------------------------------------------------------
    def _build_pi_panel(self):
        outer, inner = make_card(self._inner, "Perfusion Index")
        outer.pack(fill="x", padx=20, pady=(0, 10))

        desc = tk.Label(inner, text="Ratio of pulsatile to non-pulsatile blood flow — "
                        "dropping PI signals peripheral shutdown (pre-shock)",
                        font=(FONT_BODY, 8), fg=COLORS["ink_muted"],
                        bg=COLORS["surface"], anchor="w", justify="left")
        desc.pack(fill="x", pady=(0, 10))

        grid = tk.Frame(inner, bg=COLORS["surface"])
        grid.pack(fill="x")
        grid.grid_columnconfigure(0, weight=1)
        grid.grid_columnconfigure(1, weight=1)
        grid.grid_columnconfigure(2, weight=1)
        grid.grid_columnconfigure(3, weight=1)

        self._pi_val = self._make_metric(grid, "PI", "%",
                                          "AC/DC × 100\n≥1% normal, <0.5% low", 0, 0)
        self._pi_trend = self._make_metric(grid, "Trend", "",
                                            "Direction over\nlast 5 min", 0, 1)
        self._pi_dc = self._make_metric(grid, "DC Level", "",
                                         "Tissue absorption\nbaseline", 0, 2)
        self._pi_ac = self._make_metric(grid, "AC Level", "",
                                         "Pulsatile\namplitude", 0, 3)

    # ------------------------------------------------------------------
    # Morphology Panel
    # ------------------------------------------------------------------
    def _build_morphology_panel(self):
        outer, inner = make_card(self._inner, "Waveform Morphology")
        outer.pack(fill="x", padx=20, pady=(0, 10))

        desc = tk.Label(inner, text="Pulse wave shape reflects vascular tone "
                        "& stroke volume — flattening signals declining cardiac output",
                        font=(FONT_BODY, 8), fg=COLORS["ink_muted"],
                        bg=COLORS["surface"], anchor="w", justify="left")
        desc.pack(fill="x", pady=(0, 10))

        grid = tk.Frame(inner, bg=COLORS["surface"])
        grid.pack(fill="x")
        grid.grid_columnconfigure(0, weight=1)
        grid.grid_columnconfigure(1, weight=1)
        grid.grid_columnconfigure(2, weight=1)

        self._morph_upstroke = self._make_metric(
            grid, "Upstroke", "ms", "Systolic rise time\nshorter = stiffer vessels", 0, 0)
        self._morph_slope = self._make_metric(
            grid, "Slope", "/s", "Normalised upstroke\nhigher = stronger pulse", 0, 1)
        self._morph_notch = self._make_metric(
            grid, "Notch Ratio", "", "Dicrotic notch depth\nreflects vascular tone", 0, 2)

    # ------------------------------------------------------------------
    # Signal Quality Panel
    # ------------------------------------------------------------------
    def _build_quality_panel(self):
        outer, inner = make_card(self._inner, "Signal Quality")
        outer.pack(fill="x", padx=20, pady=(0, 10))

        desc = tk.Label(inner, text="Dropping signal amplitude can be the earliest "
                        "visible change — before HR or SpO₂ move",
                        font=(FONT_BODY, 8), fg=COLORS["ink_muted"],
                        bg=COLORS["surface"], anchor="w", justify="left")
        desc.pack(fill="x", pady=(0, 10))

        # Quality bar
        bar_row = tk.Frame(inner, bg=COLORS["surface"])
        bar_row.pack(fill="x", pady=(0, 8))

        tk.Label(bar_row, text="Quality Score:", font=(FONT_BODY, 9, "bold"),
                 fg=COLORS["ink_muted"], bg=COLORS["surface"]).pack(side="left", padx=(0, 8))

        self._quality_bar = tk.Canvas(bar_row, bg=COLORS["border"],
                                       height=18, highlightthickness=0)
        self._quality_bar.pack(side="left", fill="x", expand=True)
        self._quality_fill = self._quality_bar.create_rectangle(
            0, 0, 0, 18, fill=COLORS["score0_ink"], width=0)

        self._quality_lbl = tk.Label(bar_row, text="--", font=(FONT_MONO, 10, "bold"),
                                      fg=COLORS["ink"], bg=COLORS["surface"], width=6)
        self._quality_lbl.pack(side="left", padx=8)

        # Motion artifact indicator
        self._motion_lbl = tk.Label(inner, text="Motion: --",
                                     font=(FONT_BODY, 9),
                                     fg=COLORS["ink_muted"], bg=COLORS["surface"])
        self._motion_lbl.pack(anchor="w")

        self._amp_cv_lbl = tk.Label(inner, text="Amplitude CV: --",
                                     font=(FONT_BODY, 9),
                                     fg=COLORS["ink_muted"], bg=COLORS["surface"])
        self._amp_cv_lbl.pack(anchor="w")

    # ------------------------------------------------------------------
    # RR Cross-check Panel
    # ------------------------------------------------------------------
    def _build_rr_crosscheck_panel(self):
        outer, inner = make_card(self._inner, "Respiration Rate Cross-Check")
        outer.pack(fill="x", padx=20, pady=(0, 10))

        desc = tk.Label(inner, text="PPG-derived RR from respiratory sinus arrhythmia "
                        "modulation — cross-checked against BME280 breath detector",
                        font=(FONT_BODY, 8), fg=COLORS["ink_muted"],
                        bg=COLORS["surface"], anchor="w", justify="left")
        desc.pack(fill="x", pady=(0, 10))

        grid = tk.Frame(inner, bg=COLORS["surface"])
        grid.pack(fill="x")
        grid.grid_columnconfigure(0, weight=1)
        grid.grid_columnconfigure(1, weight=1)
        grid.grid_columnconfigure(2, weight=1)

        self._rr_ppg = self._make_metric(grid, "PPG RR", "bpm",
                                          "From beat amplitude\nenvelope", 0, 0)
        self._rr_bme = self._make_metric(grid, "BME280 RR", "bpm",
                                          "From humidity\nbreath detection", 0, 1)
        self._rr_agree = self._make_metric(grid, "Agreement", "",
                                            "Δ < 3 bpm = ✓\ndisagreement = ⚠", 0, 2)

    # ------------------------------------------------------------------
    # Tachogram (IBI scatter plot)
    # ------------------------------------------------------------------
    def _build_tachogram(self):
        outer, inner = make_card(self._inner, "Beat Interval Tachogram")
        outer.pack(fill="x", padx=20, pady=(0, 10))

        self._tacho_fig = Figure(figsize=(8, 2.2), dpi=100)
        self._tacho_fig.patch.set_facecolor(COLORS["surface"])
        self._tacho_ax = self._tacho_fig.add_subplot(111)
        self._tacho_ax.set_facecolor(COLORS["field_bg"])
        self._tacho_ax.set_ylabel("IBI (ms)", fontsize=8, color=COLORS["ink_muted"])
        self._tacho_ax.set_xlabel("Beat #", fontsize=8, color=COLORS["ink_muted"])
        self._tacho_ax.tick_params(labelsize=7, colors=COLORS["ink_muted"])
        self._tacho_ax.grid(True, alpha=0.2, color=COLORS["border"])
        self._tacho_ax.set_ylim(400, 1400)

        self._tacho_line, = self._tacho_ax.plot([], [], color=COLORS["plot_spo2"],
                                                  linewidth=1.2, marker=".",
                                                  markersize=3)
        self._tacho_fig.tight_layout(pad=1.2)

        canvas = FigureCanvasTkAgg(self._tacho_fig, master=inner)
        canvas.draw()
        canvas.get_tk_widget().pack(fill="x")

    # ------------------------------------------------------------------
    # Status bar
    # ------------------------------------------------------------------
    def _build_status(self):
        self._status_lbl = tk.Label(self._inner, text="",
                                     font=(FONT_BODY, 8), fg=COLORS["ink_muted"],
                                     bg=COLORS["bg"], anchor="w")
        self._status_lbl.pack(fill="x", padx=20, pady=(0, 12))

    # ------------------------------------------------------------------
    # Metric helper
    # ------------------------------------------------------------------
    def _make_metric(self, parent, label, units, help_text, row, col):
        """Create a large metric display tile."""
        frame = tk.Frame(parent, bg=COLORS["surface"], padx=8, pady=8)
        frame.grid(row=row, column=col, sticky="nsew", padx=3, pady=3)

        tk.Label(frame, text=label, font=(FONT_MONO, 8, "bold"),
                 fg=COLORS["ink_muted"], bg=COLORS["surface"]).pack(anchor="w")

        val_frame = tk.Frame(frame, bg=COLORS["surface"])
        val_frame.pack(fill="x")

        val_lbl = tk.Label(val_frame, text="--", font=(FONT_DISPLAY, 24, "bold"),
                            fg=COLORS["ink"], bg=COLORS["surface"])
        val_lbl.pack(side="left")

        units_lbl = tk.Label(val_frame, text=units, font=(FONT_BODY, 10),
                              fg=COLORS["ink_muted"], bg=COLORS["surface"])
        units_lbl.pack(side="left", padx=(4, 0), pady=(10, 0))

        help_lbl = tk.Label(frame, text=help_text, font=(FONT_BODY, 7),
                             fg=COLORS["ink_muted"], bg=COLORS["surface"],
                             anchor="w", justify="left")
        help_lbl.pack(fill="x", pady=(4, 0))

        # Store references
        metric = {"frame": frame, "val_lbl": val_lbl, "units_lbl": units_lbl,
                  "help_lbl": help_lbl, "label": label}
        return metric

    @staticmethod
    def _update_metric(metric, value, fmt="{}", color=None):
        """Update a metric display."""
        if value is None:
            metric["val_lbl"].configure(text="--", fg=COLORS["ink_muted"])
        else:
            text = fmt.format(value)
            metric["val_lbl"].configure(text=text,
                                         fg=color if color else COLORS["ink"])

    # ------------------------------------------------------------------
    # Refresh
    # ------------------------------------------------------------------
    # PPG Features History Table (persisted 20s window aggregates)
    # ------------------------------------------------------------------
    def _build_ppg_features_table(self):
        """Build a Treeview table showing persisted PPG feature rows.

        Each row is a ~20-second window aggregate (mean/min/max of HRV,
        PI, morphology, quality, PPG-RR) written by the PPG aggregation
        pipeline in app.py.
        """
        outer, inner = make_card(self._inner,
                                 "PPG Predictive Features Log (Persisted)")
        outer.pack(fill="both", expand=True, padx=20, pady=(0, 10))

        desc = tk.Label(inner, text="Aggregated 20s windows from the PPG "
                        "feature pipeline — persisted to ppg_features table. "
                        "These rows feed the deterioration risk score and the "
                        "Telegram AI agent.",
                        font=(FONT_BODY, 8), fg=COLORS["ink_muted"],
                        bg=COLORS["surface"], anchor="w", justify="left")
        desc.pack(fill="x", pady=(0, 6))

        # Treeview frame
        tree_frame = tk.Frame(inner, bg=COLORS["surface"])
        tree_frame.pack(fill="both", expand=True)

        columns = ("time", "source", "hr", "rmssd", "sdnn", "pi",
                   "upstroke", "quality", "motion", "ppg_rr")

        self._ppg_tree = ttk.Treeview(tree_frame, columns=columns,
                                       show="headings", height=8)

        col_defs = [
            ("time", "Timestamp", 140),
            ("source", "Src", 55),
            ("hr", "HR PPG", 60),
            ("rmssd", "RMSSD", 65),
            ("sdnn", "SDNN", 65),
            ("pi", "PI %", 55),
            ("upstroke", "Upstrk ms", 70),
            ("quality", "Qual", 50),
            ("motion", "Motion%", 60),
            ("ppg_rr", "PPG-RR", 60),
        ]
        for col_id, heading, width in col_defs:
            self._ppg_tree.heading(col_id, text=heading)
            self._ppg_tree.column(col_id, width=width, anchor="center",
                                  minwidth=width)

        # Scrollbar
        vsb = ttk.Scrollbar(tree_frame, orient="vertical",
                            command=self._ppg_tree.yview)
        self._ppg_tree.configure(yscrollcommand=vsb.set)
        self._ppg_tree.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")

        # Row count label
        self._ppg_count_lbl = tk.Label(
            inner, text="0 rows", font=(FONT_MONO, 8),
            fg=COLORS["ink_muted"], bg=COLORS["surface"], anchor="w")
        self._ppg_count_lbl.pack(fill="x", pady=(4, 0))

        # Color tags for source
        self._ppg_tree.tag_configure(
            "live", foreground=COLORS["score0_ink"])
        self._ppg_tree.tag_configure(
            "agent", foreground=COLORS["plot_agent"])
        self._ppg_tree.tag_configure(
            "derived", foreground=COLORS["score2_ink"])
        self._ppg_tree.tag_configure(
            "simulated", foreground=COLORS["score2_ink"])

    def _refresh_features_table(self):
        """Query ppg_features from DB and populate the Treeview."""
        if self.db is None:
            return

        try:
            rows = self.db.query_ppg_features(limit=50)
        except Exception:
            return

        # Clear existing rows
        for item in self._ppg_tree.get_children():
            self._ppg_tree.delete(item)

        if not rows:
            self._ppg_count_lbl.configure(text="No persisted PPG features yet.")
            return

        for r in reversed(rows):  # oldest first for natural reading order
            ts = (r.get("timestamp") or "")[11:19]  # HH:MM:SS
            source = r.get("source", "?")[:8]
            hr = f"{r['hr_ppg_mean']:.0f}" if r.get("hr_ppg_mean") else "—"
            rmssd = f"{r['rmssd_mean']:.0f}" if r.get("rmssd_mean") else "—"
            sdnn = f"{r['sdnn_mean']:.0f}" if r.get("sdnn_mean") else "—"
            pi = f"{r['pi_mean']:.2f}" if r.get("pi_mean") else "—"
            us = f"{r['upstroke_ms_mean']:.0f}" if r.get("upstroke_ms_mean") else "—"
            qual = f"{r['quality_mean']:.0f}" if r.get("quality_mean") else "—"
            mot = f"{r['motion_artifact_pct']:.0%}" if r.get("motion_artifact_pct") is not None else "—"
            ppg_rr = f"{r['ppg_rr_mean']:.0f}" if r.get("ppg_rr_mean") else "—"

            # Choose tag based on source
            tag = source if source in ("live", "agent", "derived", "simulated") else ""

            self._ppg_tree.insert("", "end", values=(
                ts, source, hr, rmssd, sdnn, pi, us, qual, mot, ppg_rr,
            ), tags=(tag,) if tag else ())

        self._ppg_count_lbl.configure(
            text=f"{len(rows)} rows (newest → oldest, ~20s windows)  |  "
                 f"Updated: {time.strftime('%H:%M:%S')}")

    # ------------------------------------------------------------------
    def _schedule_refresh(self):
        def tick():
            self.refresh()
            self.after(self.REFRESH_MS, tick)
        self.after(500, tick)

    def refresh(self):
        """Pull latest data from registry and update all displays."""
        self._refresh_features_table()
        snap = self.registry.read_all()
        raw = snap.get("max30102_raw", {})
        bme = snap.get("bme280", {})
        max3 = snap.get("max30102", {})

        # Check if raw sensor is available
        ir_buf = raw.get("ir_buffer")
        err = raw.get("error")
        has_raw = ir_buf and len(ir_buf) > 10 and err is None

        if not has_raw:
            # Distinguish between "no hardware" and "no finger"
            raw_err = raw.get("error", "")
            if raw_err and "finger" in str(raw_err).lower():
                self._status_lbl.configure(
                    text="Awaiting finger contact — place finger on MAX30102 sensor",
                    fg=COLORS["score2_ink"])
            else:
                self._status_lbl.configure(
                    text="No PPG data source — connect direct I2C MAX30102 for "
                         "HRV, PI, morphology, and RR cross-check features.",
                    fg=COLORS["score1_ink"])
            # Clear all metric displays
            for m in [self._hrv_sdnn, self._hrv_rmssd, self._hrv_pnn50,
                      self._pi_val, self._pi_trend, self._pi_dc, self._pi_ac,
                      self._morph_upstroke, self._morph_slope, self._morph_notch,
                      self._rr_ppg, self._rr_bme, self._rr_agree]:
                self._update_metric(m, None)
            self._quality_lbl.configure(text="--")
            self._motion_lbl.configure(text="Motion: --", fg=COLORS["ink_muted"])
            self._amp_cv_lbl.configure(text="Amplitude CV: --", fg=COLORS["ink_muted"])
            self._tacho_line.set_data([], [])
            self._tacho_fig.canvas.draw_idle()
            return

        source = raw.get("source", "live")
        if source == "live":
            src_label = "LIVE"
            src_color = COLORS["score0_ink"]
        elif source == "agent":
            src_label = "AGENT"
            src_color = COLORS["plot_agent"]
        else:
            src_label = "DERIVED"
            src_color = COLORS["score2_ink"]
        self._status_lbl.configure(
            text=f"{src_label} PPG data — {len(ir_buf)} IR samples in buffer  |  "
                 f"Updated: {time.strftime('%H:%M:%S')}",
            fg=src_color)

        sample_count = raw.get("sample_count", 0)

        # We need the ppg_analysis module to process raw data.
        # If the raw sensor has a processor attached, use its results.
        # Otherwise, use the raw sensor data directly for basic metrics.
        processor = getattr(self, '_processor', None)

        # Try to get analysis results from the registry (if sensor runs processor)
        analysis = raw.get("analysis")
        if analysis:
            self._update_from_analysis(analysis)
        else:
            # Display basic info from raw samples
            self._update_basic(sample_count, ir_buf)

        # Update tachogram from IBI list in analysis
        if analysis:
            ibi_list = analysis.get("ibi_list", [])
            if len(ibi_list) > 2:
                self._update_tachogram(ibi_list)
        else:
            self._tacho_line.set_data([], [])
            self._tacho_fig.canvas.draw_idle()

        # RR cross-check: compare BME280 RR with PPG-derived RR
        bme_rr = bme.get("respiratory_rate")
        if analysis and analysis.get("resp_rr"):
            ppg_rr = analysis["resp_rr"].get("rr_estimate")
            self._update_rr_crosscheck(ppg_rr, bme_rr)

    def _update_from_analysis(self, a):
        """Update all displays from a full analysis dict."""
        # HRV
        hrv = a.get("hrv", {})
        sdnn = hrv.get("sdnn_ms")
        rmssd = hrv.get("rmssd_ms")
        pnn50 = hrv.get("pnn50")
        self._update_metric(self._hrv_sdnn, sdnn, "{:.0f}", _hrv_color_sdnn(sdnn))
        self._update_metric(self._hrv_rmssd, rmssd, "{:.0f}", _hrv_color_rmssd(rmssd))
        self._update_metric(self._hrv_pnn50, pnn50, "{:.0f}")

        # PI
        pi = a.get("pi", {})
        pi_val = pi.get("value")
        pi_trend = pi.get("trend", "unknown")
        pi_dc = pi.get("dc_level")
        pi_ac = pi.get("ac_level")
        self._update_metric(self._pi_val, pi_val, "{:.1f}", _pi_color(pi_val))
        self._update_metric(self._pi_trend, f"{_trend_arrow(pi_trend)} {pi_trend}")
        self._update_metric(self._pi_dc, pi_dc, "{:.0f}")
        self._update_metric(self._pi_ac, pi_ac, "{:.0f}")

        # Morphology
        morph = a.get("morphology", {})
        self._update_metric(self._morph_upstroke, morph.get("upstroke_ms"), "{:.0f}")
        self._update_metric(self._morph_slope, morph.get("upstroke_slope"), "{:.2f}")
        self._update_metric(self._morph_notch, morph.get("notch_ratio"), "{:.2f}")

        # Quality
        quality = a.get("signal_quality", {})
        score = quality.get("score", 0)
        motion = quality.get("motion_artifact", False)
        amp_cv = quality.get("amplitude_cv")

        # Update quality bar
        bar_width = self._quality_bar.winfo_width()
        if bar_width > 1:
            fill_width = int(bar_width * score / 100)
            if score >= 70:
                color = COLORS["score0_ink"]
            elif score >= 40:
                color = COLORS["score1_ink"]
            else:
                color = COLORS["score3_ink"]
            self._quality_bar.coords(self._quality_fill, 0, 0, fill_width, 18)
            self._quality_bar.itemconfig(self._quality_fill, fill=color)
        self._quality_lbl.configure(text=f"{score}/100",
                                     fg=COLORS["ink"])

        self._motion_lbl.configure(
            text=f"Motion: {'⚠ DETECTED' if motion else '✓ Clean'}",
            fg=COLORS["score3_ink"] if motion else COLORS["score0_ink"])
        if amp_cv is not None:
            cv_str = f"{amp_cv * 100:.1f}%"
            cv_color = COLORS["score0_ink"] if amp_cv < 0.1 else (
                COLORS["score1_ink"] if amp_cv < 0.2 else COLORS["score3_ink"])
            self._amp_cv_lbl.configure(text=f"Amplitude CV: {cv_str}", fg=cv_color)

        # Track history
        hr = a.get("hr")
        if hr:
            self._hr_history.append(hr)
        if pi_val:
            self._pi_history.append(pi_val)
        if sdnn:
            self._sdnn_history.append(sdnn)
        if score:
            self._quality_history.append(score)

    def _update_tachogram(self, ibi_list):
        """Plot inter-beat intervals as a tachogram (IBI vs beat number)."""
        if not ibi_list or len(ibi_list) < 2:
            return

        # Keep a rolling window of recent IBIs
        self._ibi_history.extend(ibi_list)
        ibis = list(self._ibi_history)

        x = list(range(len(ibis)))
        self._tacho_line.set_data(x, ibis)

        # Auto-scale y-axis to fit data with some padding
        if ibis:
            lo = max(300, min(ibis) * 0.85)
            hi = min(2000, max(ibis) * 1.15)
            self._tacho_ax.set_ylim(lo, hi)
            self._tacho_ax.set_xlim(0, max(len(ibis), 20))

        self._tacho_fig.canvas.draw_idle()

    def _update_basic(self, sample_count, ir_buffer):
        """Fallback display when no analysis pipeline is attached."""
        self._status_lbl.configure(
            text=f"Raw sensor active ({sample_count} new samples) — "
                 "PPG analysis processor not yet attached. "
                 "HRV/PI/morphology will appear once the analysis pipeline is wired.",
            fg=COLORS["score1_ink"])

    def _update_rr_crosscheck(self, ppg_rr, bme_rr):
        """Update the RR cross-check display."""
        self._update_metric(self._rr_ppg, ppg_rr, "{:.1f}")

        bme_rr_val = bme_rr if bme_rr else (
            bme_rr if isinstance(bme_rr, (int, float)) else None)
        self._update_metric(self._rr_bme, bme_rr_val, "{:.1f}")

        if ppg_rr is not None and bme_rr is not None:
            delta = abs(ppg_rr - bme_rr)
            if delta <= 3:
                agree_text = "✓ Agree"
                agree_color = COLORS["score0_ink"]
            elif delta <= 6:
                agree_text = f"~ Δ={delta:.0f}"
                agree_color = COLORS["score1_ink"]
            else:
                agree_text = f"⚠ Δ={delta:.0f}"
                agree_color = COLORS["score3_ink"]
            self._update_metric(self._rr_agree, agree_text, "{}", agree_color)
        else:
            self._update_metric(self._rr_agree, "Waiting…")
