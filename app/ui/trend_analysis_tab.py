"""Trend Analysis tab — historical data charts with linear-regression forecasting.

Queries the SQLite database for saved readings within a user-selected date range,
plots the time series with trend lines and optional forecast projections.
Uses pure-Python linear regression (no numpy/scipy required).
"""

import tkinter as tk
from tkinter import ttk
import time
from datetime import datetime, timezone, timedelta

from app.ui.theme import (COLORS, FONT_BODY, FONT_MONO, FONT_DISPLAY,
                           darken_toolbar)
from app.ui.widgets import FlatButton, make_card

# Matplotlib imports
import matplotlib
matplotlib.use("TkAgg")
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
import matplotlib.dates as mdates
import matplotlib.ticker as mticker


# ---------------------------------------------------------------------------
# Date-range presets
# ---------------------------------------------------------------------------
PRESETS = {
    "1h":   timedelta(hours=1),
    "6h":   timedelta(hours=6),
    "24h":  timedelta(hours=24),
    "3d":   timedelta(days=3),
    "7d":   timedelta(days=7),
    "All":  None,
}

FORECAST_OPTIONS = {
    "Off":      None,
    "15 min":   15 * 60,
    "30 min":   30 * 60,
    "1 hour":   60 * 60,
    "2 hours":  2 * 60 * 60,
}

PARAM_GROUPS = {
    "All":               ["hr", "spo2", "rr", "temp", "news2", "humidity"],
    "HR + SpO₂":         ["hr", "spo2"],
    "RR + Temp":         ["rr", "temp"],
    "NEWS2 Total":       ["news2"],
    "Humidity + Pressure": ["humidity"],
}


# ---------------------------------------------------------------------------
# Linear regression (pure Python)
# ---------------------------------------------------------------------------
def linear_regression(xs, ys):
    """Return (slope, intercept, r_squared) for y ~ x."""
    n = len(xs)
    if n < 2:
        return 0, (ys[0] if n == 1 else 0), 0

    mx = sum(xs) / n
    my = sum(ys) / n

    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    den = sum((x - mx) ** 2 for x in xs)

    if den == 0:
        return 0, my, 0

    slope = num / den
    intercept = my - slope * mx

    ss_res = sum((y - (slope * x + intercept)) ** 2 for x, y in zip(xs, ys))
    ss_tot = sum((y - my) ** 2 for y in ys)
    r2 = 1 - (ss_res / ss_tot) if ss_tot != 0 else 0

    return slope, intercept, r2


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _parse_dt(s):
    """Parse a user-entered datetime string; returns datetime or None."""
    if not s or not s.strip():
        return None
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(s.strip(), fmt)
        except ValueError:
            continue
    return None


def _rows_to_series(rows):
    """Convert DB rows to sorted (timestamps, values_dict) for charting.

    Returns:
        timestamps: list of datetime objects
        series: dict key -> list of floats (or None for gaps)
    """
    if not rows:
        return [], {}

    # Sort oldest → newest
    sorted_rows = sorted(rows, key=lambda r: r.get("timestamp", ""))

    timestamps = []
    series = {
        "hr": [], "spo2": [], "rr": [], "temp": [],
        "news2": [], "humidity": [], "pressure": [],
    }

    for r in sorted_rows:
        ts_str = r.get("timestamp", "")
        try:
            ts_dt = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
        except (ValueError, AttributeError):
            continue

        timestamps.append(ts_dt)
        series["hr"].append(r.get("heart_rate"))
        series["spo2"].append(r.get("spo2"))
        series["rr"].append(r.get("respiratory_rate"))
        series["temp"].append(r.get("temperature_c"))
        series["news2"].append(r.get("news2_total"))
        series["humidity"].append(r.get("humidity_rh"))
        series["pressure"].append(r.get("pressure_hpa"))

    return timestamps, series


# ---------------------------------------------------------------------------
# Chart panel config
# ---------------------------------------------------------------------------
CHART_DEFS = {
    "hr":   {"title": "Heart Rate",    "unit": "BPM",  "color": COLORS["plot_hr"], "ylim": (40, 140)},
    "spo2": {"title": "SpO₂",          "unit": "%",    "color": COLORS["plot_spo2"], "ylim": (85, 100)},
    "rr":   {"title": "Resp. Rate",    "unit": "bpm",  "color": COLORS["plot_rr"], "ylim": (0, 40)},
    "temp": {"title": "Temperature",   "unit": "°C",   "color": COLORS["plot_temp"], "ylim": (34, 41)},
    "news2":{"title": "NEWS2 Total",   "unit": "",     "color": COLORS["plot_news2"], "ylim": (0, 15)},
    "humidity": {"title": "Humidity",  "unit": "% RH", "color": COLORS["plot_hum"], "ylim": (0, 100)},
    "pressure":  {"title": "Pressure", "unit": "hPa",  "color": COLORS["plot_pres"], "ylim": (980, 1040)},
}


# ---------------------------------------------------------------------------
# Trend Analysis Tab
# ---------------------------------------------------------------------------
class TrendAnalysisTab(ttk.Frame):
    """Historical data charts with configurable date range and linear-regression forecasting."""

    def __init__(self, parent, db):
        super().__init__(parent)
        self.db = db
        self.configure(style="Dashboard.TFrame")

        self._build_controls()
        self._build_chart_area()

        self.after(500, self.refresh)

    # ------------------------------------------------------------------
    # Controls bar
    # ------------------------------------------------------------------
    def _build_controls(self):
        outer, inner = make_card(self, "Date Range & Options")
        outer.pack(fill="x", padx=0, pady=(4, 8))

        # Row 1 — presets
        row1 = tk.Frame(inner, bg=COLORS["surface"])
        row1.pack(fill="x", pady=(0, 8))

        tk.Label(row1, text="Presets:", font=(FONT_BODY, 9, "bold"),
                 fg=COLORS["ink_muted"], bg=COLORS["surface"]).pack(
                     side="left", padx=(0, 8))

        for label in PRESETS:
            FlatButton(row1, label, command=lambda l=label: self._apply_preset(l),
                       kind="ghost").pack(side="left", padx=2)

        # Row 2 — custom date range + options
        row2 = tk.Frame(inner, bg=COLORS["surface"])
        row2.pack(fill="x")

        tk.Label(row2, text="Start:", font=(FONT_BODY, 9, "bold"),
                 fg=COLORS["ink_muted"], bg=COLORS["surface"]).pack(
                     side="left", padx=(0, 4))

        self.start_var = tk.StringVar()
        tk.Entry(row2, textvariable=self.start_var, font=(FONT_BODY, 9),
                 width=18, bg=COLORS["field_bg"], relief="flat",
                 highlightthickness=1, highlightbackground=COLORS["border"],
                 highlightcolor=COLORS["primary"]).pack(side="left", padx=4)

        tk.Label(row2, text="End:", font=(FONT_BODY, 9, "bold"),
                 fg=COLORS["ink_muted"], bg=COLORS["surface"]).pack(
                     side="left", padx=(12, 4))

        self.end_var = tk.StringVar()
        tk.Entry(row2, textvariable=self.end_var, font=(FONT_BODY, 9),
                 width=18, bg=COLORS["field_bg"], relief="flat",
                 highlightthickness=1, highlightbackground=COLORS["border"],
                 highlightcolor=COLORS["primary"]).pack(side="left", padx=4)

        tk.Label(row2, text="Params:", font=(FONT_BODY, 9, "bold"),
                 fg=COLORS["ink_muted"], bg=COLORS["surface"]).pack(
                     side="left", padx=(16, 4))

        self.param_var = tk.StringVar(value="All")
        ttk.Combobox(row2, textvariable=self.param_var,
                      values=list(PARAM_GROUPS.keys()),
                      state="readonly", width=16,
                      font=(FONT_BODY, 9)).pack(side="left", padx=4)

        tk.Label(row2, text="Forecast:", font=(FONT_BODY, 9, "bold"),
                 fg=COLORS["ink_muted"], bg=COLORS["surface"]).pack(
                     side="left", padx=(12, 4))

        self.forecast_var = tk.StringVar(value="30 min")
        ttk.Combobox(row2, textvariable=self.forecast_var,
                      values=list(FORECAST_OPTIONS.keys()),
                      state="readonly", width=10,
                      font=(FONT_BODY, 9)).pack(side="left", padx=4)

        FlatButton(row2, "⟳  Refresh", command=self.refresh,
                   kind="primary").pack(side="left", padx=(12, 0))

        self.info_lbl = tk.Label(row2, text="", font=(FONT_BODY, 8),
                                  fg=COLORS["ink_muted"], bg=COLORS["surface"])
        self.info_lbl.pack(side="right", padx=8)

    def _apply_preset(self, label):
        delta = PRESETS[label]
        now = datetime.now()
        if delta is None:
            self.start_var.set("")
        else:
            self.start_var.set((now - delta).strftime("%Y-%m-%d %H:%M"))
        self.end_var.set(now.strftime("%Y-%m-%d %H:%M"))
        self.refresh()

    # ------------------------------------------------------------------
    # Chart area — scrollable canvas of figure panels
    # ------------------------------------------------------------------
    def _build_chart_area(self):
        # Canvas + scrollbar for vertical scrolling
        canvas_frame = tk.Frame(self, bg=COLORS["bg"])
        canvas_frame.pack(fill="both", expand=True)

        self.chart_canvas = tk.Canvas(canvas_frame, bg=COLORS["bg"],
                                       highlightthickness=0)
        vsb = ttk.Scrollbar(canvas_frame, orient="vertical",
                             command=self.chart_canvas.yview)
        self.chart_canvas.configure(yscrollcommand=vsb.set)

        self.chart_canvas.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")

        # Inner frame holds all chart panels
        self.chart_inner = tk.Frame(self.chart_canvas, bg=COLORS["bg"])
        self.canvas_window = self.chart_canvas.create_window(
            (0, 0), window=self.chart_inner, anchor="nw")

        self.chart_inner.bind("<Configure>", self._on_inner_configure)
        self.chart_canvas.bind("<Configure>", self._on_canvas_configure)

        # Mouse-wheel scrolling
        self.chart_canvas.bind("<Enter>", self._bind_mousewheel)
        self.chart_canvas.bind("<Leave>", self._unbind_mousewheel)

        # Placeholder frames (replaced on refresh)
        self._figure_frames = {}
        self._figures = {}

    def _bind_mousewheel(self, _e):
        self.chart_canvas.bind_all("<MouseWheel>", self._on_mousewheel)
        self.chart_canvas.bind_all("<Button-4>", self._on_mousewheel_up)
        self.chart_canvas.bind_all("<Button-5>", self._on_mousewheel_down)

    def _unbind_mousewheel(self, _e):
        self.chart_canvas.unbind_all("<MouseWheel>")
        self.chart_canvas.unbind_all("<Button-4>")
        self.chart_canvas.unbind_all("<Button-5>")

    def _on_mousewheel(self, event):
        self.chart_canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

    def _on_mousewheel_up(self, _e):
        self.chart_canvas.yview_scroll(-1, "units")

    def _on_mousewheel_down(self, _e):
        self.chart_canvas.yview_scroll(1, "units")

    def _on_inner_configure(self, event):
        self.chart_canvas.configure(scrollregion=self.chart_canvas.bbox("all"))

    def _on_canvas_configure(self, event):
        self.chart_canvas.itemconfig(self.canvas_window, width=event.width)

    # ------------------------------------------------------------------
    # Refresh / draw
    # ------------------------------------------------------------------
    def refresh(self):
        """Fetch DB data, draw charts."""
        start_str = self.start_var.get().strip()
        end_str = self.end_var.get().strip()

        since = _parse_dt(start_str)
        until = _parse_dt(end_str)

        # Convert to ISO for DB query
        since_iso = None
        until_iso = None
        if since:
            since_iso = since.isoformat() + "Z"
        if until:
            until_iso = until.isoformat() + "Z"

        rows = self.db.query_readings(limit=10000, offset=0,
                                       since=since_iso, until=until_iso)

        timestamps, series = _rows_to_series(rows)

        if not timestamps:
            self.info_lbl.configure(text="No data in selected range")
            return

        count = len(timestamps)
        t0 = timestamps[0].strftime("%H:%M")
        t1 = timestamps[-1].strftime("%H:%M")
        self.info_lbl.configure(
            text=f"{count} readings · {t0} → {t1}")

        # Which parameters to plot
        param_key = self.param_var.get()
        param_keys = PARAM_GROUPS.get(param_key, ["hr", "spo2", "rr", "temp", "news2"])

        # Forecast horizon
        fc_label = self.forecast_var.get()
        fc_seconds = FORECAST_OPTIONS.get(fc_label)

        # Clear old figures
        for f in self._figures.values():
            f.clear()
        for w in self._figure_frames.values():
            w.destroy()
        self._figure_frames.clear()
        self._figures.clear()

        # Build chart panels
        row = 0
        for key in param_keys:
            if key not in CHART_DEFS:
                continue
            vals = series.get(key, [])
            if not vals or all(v is None for v in vals):
                continue

            cdef = CHART_DEFS[key]

            # Filter to valid (non-None) pairs
            xs = [t for t, v in zip(timestamps, vals) if v is not None]
            ys = [v for v in vals if v is not None]

            if len(xs) < 2:
                continue

            # Convert timestamps to seconds-since-first for regression
            t0_ts = xs[0].timestamp()
            xs_num = [(t.timestamp() - t0_ts) for t in xs]  # seconds from start

            # Compute regression
            slope, intercept, r2 = linear_regression(xs_num, ys)

            # Forecast
            fc_xs_num, fc_ys = [], []
            if fc_seconds and slope != 0:
                last_x = xs_num[-1]
                step = max((xs_num[-1] - xs_num[0]) / len(xs_num), 1.0) if len(xs_num) > 1 else 60
                n_fc = int(fc_seconds / step)
                for i in range(1, n_fc + 1):
                    fc_x = last_x + i * step
                    fc_xs_num.append(fc_x)
                    fc_ys.append(slope * fc_x + intercept)

            # Build figure
            fig = Figure(figsize=(9, 2.8), dpi=100)
            fig.patch.set_facecolor(COLORS["surface"])
            ax = fig.add_subplot(111)
            ax.set_facecolor(COLORS["field_bg"])

            # Plot actual data
            ax.plot(xs, ys, color=cdef["color"], linewidth=1.8,
                    marker=".", markersize=2, label=f"{cdef['title']} (actual)")

            # Plot trend line
            trend_ys = [slope * x + intercept for x in xs_num]
            ax.plot(xs, trend_ys, color=cdef["color"], linewidth=1.2,
                    linestyle="--", alpha=0.7,
                    label=f"Trend (R²={r2:.2f})")

            # Plot forecast
            if fc_xs_num and fc_ys:
                fc_dt = [xs[0] + timedelta(seconds=s) for s in fc_xs_num]
                fc_dt_2 = [xs[-1]] + fc_dt
                fc_vals_2 = [ys[-1]] + fc_ys

                ax.plot(fc_dt, fc_ys, color=cdef["color"], linewidth=1.5,
                        linestyle=":", alpha=0.6, label="Forecast")
                ax.fill_between(fc_dt, fc_ys,
                                 [max(0, y) for y in fc_ys],
                                 color=cdef["color"], alpha=0.08)

            # Styling
            ax.set_title(f"{cdef['title']} ({cdef['unit']})" if cdef["unit"]
                         else cdef["title"],
                         fontsize=10, fontweight="bold", color=COLORS["ink"],
                         pad=8)
            ax.set_ylabel(cdef["unit"], fontsize=8, color=COLORS["ink_muted"])
            ax.set_ylim(cdef["ylim"])
            ax.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M"))
            ax.xaxis.set_major_locator(mdates.AutoDateLocator())
            ax.tick_params(labelsize=7, colors=COLORS["ink_muted"])
            ax.grid(True, alpha=0.2, color=COLORS["border"])
            ax.legend(fontsize=7, loc="upper right",
                      framealpha=0.9, edgecolor=COLORS["border"])
            fig.tight_layout(pad=1.5)

            # Embed in Tkinter
            card_outer = tk.Frame(self.chart_inner, bg=COLORS["border"])
            card_outer.pack(fill="x", padx=2, pady=2)

            canvas = FigureCanvasTkAgg(fig, master=card_outer)
            canvas.draw()
            canvas.get_tk_widget().pack(fill="x", padx=1, pady=1)

            toolbar = NavigationToolbar2Tk(canvas, card_outer)
            toolbar.update()
            darken_toolbar(toolbar)
            toolbar.pack(fill="x")

            self._figure_frames[key] = card_outer
            self._figures[key] = fig

        self.chart_canvas.configure(scrollregion=self.chart_canvas.bbox("all"))

        if not self._figures:
            self.info_lbl.configure(text="No plottable data in selected range")
