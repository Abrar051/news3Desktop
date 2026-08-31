"""Main NEWS2 Dashboard application window.

Wires together the tabs, sensor registry, and data logger.
"""

import tkinter as tk
from tkinter import ttk
import json
import os
import platform
import re
import shutil
import socket
import sys
import tempfile
import threading
import time
import subprocess
import urllib.request
from datetime import datetime, timezone

from app.ui.theme import (COLORS, FONT_BODY, FONT_MONO, FONT_DISPLAY,
                           apply_theme)
from app.ui.widgets import FlatButton
from app.ui.dashboard_tab import DashboardTab
from app.ui.acvpu_tab import AcvpuPanel
from app.ui.graphs_tab import GraphsTab
from app.ui.history_tab import HistoryTab
from app.ui.ai_tab import AiAnalysisTab
from app.ui.trend_analysis_tab import TrendAnalysisTab
from app.ui.cardiovascular_tab import CardiovascularTab
from app.ui.risk_factors_tab import RiskFactorsTab
from app.ui.profile_history_tab import ProfileHistoryTab
from app.ui.baymax_agent import BaymaxChat
from app.ui.food_tracking_tab import FoodTrackingTab
from app.ui.medicine_tracking_tab import MedicineTrackingTab
from app.ui.schedule_setup_tab import ScheduleSetupTab
from app.ui.early_warning_tab import EarlyWarningTab
from app.ui.bluetooth_tab import BluetoothMonitorTab
from app.bluetooth.receiver import (BluetoothReceiver, STATE_CONNECTED,
                                    STATE_CONNECTING)
from app.sensors.bluetooth_bridge import bridge_updates
from app.sensors.registry import SensorRegistry
from app.utils.data_logger import Database
from app.utils.news2_scoring import compute_all
from app.config.settings import (LOG_INTERVAL_S, UI_REFRESH_MS,
                                  PPG_SAMPLE_RATE, PPG_FEATURE_WINDOW_S,
                                  BT_BRIDGE_TICK_MS)


# ---------------------------------------------------------------------------
# PPG Agent factory (replaces the old inline mock sensor)
# ---------------------------------------------------------------------------
def _create_ppg_agent(registry, db, shutdown_event):
    """Return a PPGAgent that reverse-engineers PPG metrics from vitals.

    The agent collects HR, SpO₂, BP from the registry and patient
    demographics from the database, synthesises a parameterized PPG
    waveform, and publishes the full analysis to registry["max30102_raw"]
    for the Cardiovascular tab and graph panels.

    Automatically yields to real I2C MAX30102 hardware (source="live")
    when present, so it is safe to always run alongside real sensors.
    """
    from app.agents.ppg_agent import PPGAgent
    return PPGAgent(registry, db=db, shutdown_event=shutdown_event)


class News2App(tk.Tk):
    """Root application window for the NEWS2 Patient Monitoring Dashboard."""

    def __init__(self, simulate=False, db_path=None, kiosk=False,
                 bluetooth=False, open_bluetooth_tab=False):
        super().__init__()
        self.title("NEWS2 Patient Monitoring Dashboard")
        self.geometry("1280x900")
        self.minsize(900, 600)
        self.configure(bg=COLORS["bg"])
        # Central dark theme pass — MUST run before any widget is built
        self._style = apply_theme(self)

        # State
        self.simulate = simulate
        self.kiosk = kiosk
        self.bluetooth = bluetooth
        self.log_interval_s = LOG_INTERVAL_S  # user-adjustable

        # Simulation parameters — manually adjustable baselines + ranges
        self.sim_params = {
            "heart_rate":       (72, 5, 15),
            "spo2":             (98, 1, 30),
            "temperature_c":    (36.6, 0.4, 120),
            "respiratory_rate": (14, 2, 20),
            "systolic_bp":      (120, 5, 60),
        }
        self.shutdown_event = threading.Event()
        self.sensor_threads = []
        self._flask_process = None   # Flask web server subprocess
        self._tunnel_proc = None     # Cloudflare tunnel subprocess (live)
        self._tunnel_url = None      # current public URL (tunnel or local)
        self._tunnel_status = "stopped"  # stopped|downloading|starting|active|local_only|error
        self._tunnel_lock = threading.Lock()  # guards _tunnel_proc across threads
        self.acvpu_state = None     # latest ACVPU code from assessment
        self.acvpu_record = None    # full assessment record
        self._log_job = None        # after() job ID for logging

        # Hot-corner exit state (kiosk mode)
        self._hc_taps = []          # list of tap timestamps
        self._HC_SIZE = 50          # corner zone in pixels
        self._HC_TAPS_REQUIRED = 5  # taps needed to exit
        self._HC_WINDOW_S = 3.0     # seconds to complete the sequence

        # Database
        self.db = Database(db_path)
        self.db.setup()

        # Sensor registry (main-thread callbacks via after())
        self.registry = SensorRegistry(self)

        # Bluetooth receiver — the main input path on the PC: on by default
        # in source mode (--no-bluetooth = Pi local-sensor mode) and always
        # on in frozen builds (the Pi is the transmitter).
        self.bluetooth_enabled = bool(bluetooth) or getattr(sys, "frozen", False)
        self.bluetooth_receiver = None
        self._bt_had_data = False      # first payload received yet?
        self._bt_job = None            # after() id of the 1 Hz bridge tick
        if self.bluetooth_enabled:
            self.bluetooth_receiver = BluetoothReceiver(
                self.shutdown_event,
                mac=self.db.get_setting("bt_mac"),
                save_mac=lambda m: self.db.set_setting("bt_mac", m))

        # Build UI
        self._build_header()
        self._build_notebook()
        self._build_status_bar()

        # Baymax — floating healthcare companion avatar (bottom-right)
        self.baymax = BaymaxChat(self, self.registry, self.db)
        self.baymax.place(relx=1.0, rely=1.0, anchor="se", x=-20, y=-20)

        # Responsive tab bar — rescale on window resize
        self._resize_after_id = None
        self.bind("<Configure>", self._on_window_configure)

        # Schedule periodic tasks
        self._schedule_logging()
        self._schedule_dashboard_update()
        self._schedule_ppg_aggregation()

        # Show simulation controls on startup (simulate mode only)
        if simulate:
            self._show_simulation_controls()

        # Start sensors (real or mock)
        if simulate:
            self._start_mock_sensors()
        else:
            self._start_sensors()

        # Bluetooth receiver thread (desktop builds only — no-op otherwise)
        self._start_bluetooth_receiver()

        # Clean shutdown
        self.protocol("WM_DELETE_WINDOW", self.on_close)

        # Kiosk mode
        if kiosk:
            self._enter_kiosk()
        else:
            # PC default: start maximized (EWMH X11 + Windows Tk 8.6;
            # the 1280x900 geometry above is the fallback when unsupported)
            try:
                self.attributes("-zoomed", True)
            except tk.TclError:
                pass

        # Jump straight to the Bluetooth tab when explicitly requested
        # (Bluetooth itself is on by default — this only picks the tab)
        if open_bluetooth_tab and self.bluetooth_enabled:
            self.notebook.select(self.bluetooth_tab)

    # ------------------------------------------------------------------
    # Header bar
    # ------------------------------------------------------------------
    def _build_header(self):
        header = tk.Frame(self, bg=COLORS["bg"])
        header.pack(fill="x", padx=24, pady=(16, 0))

        top = tk.Frame(header, bg=COLORS["bg"])
        top.pack(fill="x")
        tk.Label(top, text="NEWS2 · NATIONAL EARLY WARNING SCORE",
                 font=(FONT_MONO, 9, "bold"), fg=COLORS["primary"],
                 bg=COLORS["bg"]).pack(side="left")
        # Live Bluetooth status chip (desktop builds only)
        self.bt_chip = None
        if self.bluetooth_enabled:
            self.bt_chip = tk.Label(top, text="", font=(FONT_MONO, 9, "bold"),
                                    fg=COLORS["ink_muted"], bg=COLORS["bg"],
                                    padx=10, pady=3)
            self.bt_chip.pack(side="right")
            self._schedule_bt_chip()
        tk.Label(header, text="Patient Monitoring Dashboard",
                 font=(FONT_BODY, 16, "bold"), fg=COLORS["ink"],
                 bg=COLORS["bg"]).pack(anchor="w")

        tk.Frame(self, bg=COLORS["border"], height=2).pack(fill="x", padx=24, pady=(8, 14))

    def _schedule_bt_chip(self):
        """Update the header Bluetooth status chip once per second.

        A dedicated loop is needed because the registry bridge tick is
        inactive in simulate mode.
        """
        def tick():
            if self.shutdown_event.is_set():
                return
            try:
                if self.bt_chip is not None and self.bluetooth_receiver is not None:
                    state = self.bluetooth_receiver.snapshot()["state"]
                    if state == STATE_CONNECTED:
                        self.bt_chip.configure(text="● BT LIVE", fg=COLORS["success"])
                    elif state == STATE_CONNECTING:
                        self.bt_chip.configure(text="● BT CONNECTING", fg=COLORS["warning"])
                    else:
                        self.bt_chip.configure(text="● BT OFFLINE", fg=COLORS["ink_muted"])
            except Exception as e:
                print(f"[bt_chip] {e}")
            if not self.shutdown_event.is_set():
                self.after(1000, tick)

        self.after(1000, tick)

    # ------------------------------------------------------------------
    # Notebook with 11 tabs — responsive tab sizing
    # ------------------------------------------------------------------
    TAB_LABELS = [
        "Dashboard",
        "ACVPU",
        "Trends",
        "History",
        "AI",
        "Trend Analysis",
        "Cardiovascular",
        "Risk Profile",
        "Profile History",
        "Food Tracking",
        "Medicine",
        "Schedule",
        "Early Warning",
        "Bluetooth Monitor",
    ]

    def _build_notebook(self):
        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True, padx=24, pady=(0, 8))
        # Notebook styling lives in apply_theme() (self._style)

        # Tab 1 — Dashboard
        self.dashboard_tab = DashboardTab(self.notebook, self.registry, self)
        self.notebook.add(self.dashboard_tab, text=self.TAB_LABELS[0])

        # Tab 2 — ACVPU Assessment
        acvpu_frame = ttk.Frame(self.notebook)
        self.notebook.add(acvpu_frame, text=self.TAB_LABELS[1])
        self.acvpu_panel = AcvpuPanel(acvpu_frame,
                                      on_assessment_complete=self._on_acvpu_complete)
        self.acvpu_panel.pack(fill="both", expand=True)

        # Tab 3 — Trends / Graphs
        self.graphs_tab = GraphsTab(self.notebook, self.registry, self.shutdown_event)
        self.notebook.add(self.graphs_tab, text=self.TAB_LABELS[2])

        # Tab 4 — History
        self.history_tab = HistoryTab(self.notebook, self.db)
        self.notebook.add(self.history_tab, text=self.TAB_LABELS[3])

        # Tab 5 — AI Based Analysis
        self.ai_tab = AiAnalysisTab(self.notebook, self.db)
        self.notebook.add(self.ai_tab, text=self.TAB_LABELS[4])

        # Tab 6 — Trend Analysis (historical + forecasting)
        self.trend_analysis_tab = TrendAnalysisTab(self.notebook, self.db)
        self.notebook.add(self.trend_analysis_tab, text=self.TAB_LABELS[5])

        # Tab 7 — Cardiovascular (PPG-derived predictive features)
        self.cardiovascular_tab = CardiovascularTab(self.notebook, self.registry, self.db)
        self.notebook.add(self.cardiovascular_tab, text=self.TAB_LABELS[6])

        # Tab 8 — Patient Risk Profile
        self.risk_factors_tab = RiskFactorsTab(self.notebook, self.registry, self.db)
        self.notebook.add(self.risk_factors_tab, text=self.TAB_LABELS[7])

        # Tab 9 — Profile History (tabular view + Edit → Risk Profile)
        self.profile_history_tab = ProfileHistoryTab(
            self.notebook, self.db, self.risk_factors_tab)
        self.notebook.add(self.profile_history_tab, text=self.TAB_LABELS[8])

        # Tab 10 — Food Tracking (meal logging + nutrition history)
        self.food_tracking_tab = FoodTrackingTab(self.notebook, self.db)
        self.notebook.add(self.food_tracking_tab, text=self.TAB_LABELS[9])

        # Tab 11 — Medicine Tracking (dose logging + adherence monitoring)
        self.medicine_tracking_tab = MedicineTrackingTab(self.notebook, self.db)
        self.notebook.add(self.medicine_tracking_tab, text=self.TAB_LABELS[10])

        # Tab 12 — Schedule Setup (default meal & medicine times for agent)
        self.schedule_setup_tab = ScheduleSetupTab(self.notebook, self.db, app=self)
        self.notebook.add(self.schedule_setup_tab, text=self.TAB_LABELS[11])

        # Tab 13 — Early Warning (deterioration risk score + clinical event log)
        self.early_warning_tab = EarlyWarningTab(
            self.notebook, self.registry, self.db)
        self.notebook.add(self.early_warning_tab, text=self.TAB_LABELS[12])

        # Tab 14 — Bluetooth Monitor (desktop builds only)
        if self.bluetooth_enabled:
            self.bluetooth_tab = BluetoothMonitorTab(
                self.notebook, self.bluetooth_receiver)
            self.notebook.add(self.bluetooth_tab, text=self.TAB_LABELS[13])

        # Initial tab style
        self._update_tab_responsive()

        # Pause graph updates when not visible
        self.notebook.bind("<<NotebookTabChanged>>", self._on_tab_changed)

    # ------------------------------------------------------------------
    # Responsive tab sizing
    # ------------------------------------------------------------------
    def _update_tab_responsive(self, event=None):
        """Scale tab font and padding to fit all 14 tabs in the available width.

        Two breakpoints: the app starts maximized on the PC, so narrow
        widths only matter when the window is shrunk.  Called on window
        <Configure> and once at startup.  Colours come from style.map.
        """
        width = self.winfo_width()
        if width < 100:
            return  # widget not yet mapped — defer

        if width >= 1100:
            font_size, pad_x, pad_y = 10, 14, 8
        else:
            font_size, pad_x, pad_y = 9, 10, 6

        self._style.configure("TNotebook.Tab",
                              font=(FONT_BODY, font_size, "bold"),
                              padding=[pad_x, pad_y])

    def _on_window_configure(self, event):
        """Debounced resize handler — only the root window resize matters."""
        if event.widget is not self:
            return
        # Cancel any pending resize update and re-schedule
        if hasattr(self, '_resize_after_id') and self._resize_after_id:
            self.after_cancel(self._resize_after_id)
        self._resize_after_id = self.after(150, self._update_tab_responsive)

    # ------------------------------------------------------------------
    # Status bar
    # ------------------------------------------------------------------
    def _build_status_bar(self):
        tk.Frame(self, bg=COLORS["border"], height=1).pack(fill="x", side="bottom")
        bar = tk.Frame(self, bg=COLORS["surface"])
        bar.pack(fill="x", side="bottom")

        self.status_lbl = tk.Label(bar, text="Initialising…",
                                   font=(FONT_BODY, 8), fg=COLORS["ink_muted"],
                                   bg=COLORS["surface"], anchor="w")
        self.status_lbl.pack(side="left", padx=12, pady=3)

        self.clock_lbl = tk.Label(bar, text="",
                                  font=(FONT_MONO, 8), fg=COLORS["ink_muted"],
                                  bg=COLORS["surface"], anchor="e")
        self.clock_lbl.pack(side="right", padx=12, pady=3)

    def set_status(self, text):
        """Update the status bar text (thread-safe)."""
        def _set():
            self.status_lbl.configure(text=text)
            self.clock_lbl.configure(text=time.strftime("%H:%M:%S"))
        self.after(0, _set)

    # ------------------------------------------------------------------
    # Periodic tasks
    # ------------------------------------------------------------------
    def _schedule_logging(self):
        """Write latest readings to SQLite at the user-configurable interval."""
        def log():
            if self.shutdown_event.is_set():
                return
            try:
                snap = self.registry.read_all()
                self._log_readings(snap)
            except Exception as e:
                print(f"[data_logger] {e}")
            interval_ms = int(self.log_interval_s * 1000)
            self._log_job = self.after(interval_ms, log)

        self.after(2000, log)  # first log after 2 s

    def _log_readings(self, snap):
        """Extract values from registry snapshot and insert into DB (7 parameters)."""
        bme = snap.get("bme280", {})
        mlx = snap.get("mlx90614", {})
        max3 = snap.get("max30102", {})
        mbp = snap.get("manual_bp", {})
        mox = snap.get("manual_oxygen", {})

        hr = max3.get("heart_rate")
        spo2 = max3.get("spo2")
        temp_c = mlx.get("temperature_c")
        ambient_c = mlx.get("ambient_temp_c")
        pressure = bme.get("pressure_hpa")
        humidity = bme.get("humidity_rh")
        rr = bme.get("respiratory_rate")

        # Manual parameters: registry value first, then fallback to stored state
        systolic_bp = mbp.get("value") if mbp else None
        if systolic_bp is None:
            systolic_bp = self.dashboard_tab.manual_bp

        air_o2 = mox.get("value") if mox else None
        if air_o2 is None:
            air_o2 = self.dashboard_tab.manual_oxygen

        # Only log when all 7 NEWS2 parameters are present (no garbage rows)
        required = {
            "RR": rr, "SpO₂": spo2, "Temp": temp_c, "HR": hr,
            "BP": systolic_bp, "ACVPU": self.acvpu_state, "Air/O₂": air_o2,
        }
        missing = [name for name, val in required.items() if val is None]
        if missing:
            self.set_status(f"Waiting for: {', '.join(missing)}")
            return

        scores = compute_all(
            rr=rr, spo2=spo2, temp_c=temp_c, hr=hr,
            systolic_bp=systolic_bp,
            acvpu_code=self.acvpu_state,
            air_or_oxygen=air_o2,
        )

        self.db.insert_reading(
            heart_rate=hr,
            spo2=spo2,
            temperature_c=temp_c,
            ambient_temp_c=ambient_c,
            pressure_hpa=pressure,
            humidity_rh=humidity,
            respiratory_rate=rr,
            systolic_bp=systolic_bp,
            air_or_oxygen=air_o2,
            rr_score=scores["rr_score"],
            spo2_score=scores["spo2_score"],
            temp_score=scores["temp_score"],
            hr_score=scores["hr_score"],
            bp_score=scores["bp_score"],
            acvpu_score=scores["acvpu_score"],
            news2_total=scores["total"],
            acvpu_code=self.acvpu_state,
            acvpu_label=self.acvpu_record.get("label") if self.acvpu_record else None,
            clinical_risk=scores["risk"],
        )

    def _schedule_dashboard_update(self):
        """Push registry data to the dashboard at UI refresh rate."""
        def push():
            if self.shutdown_event.is_set():
                return
            self.dashboard_tab.refresh()
            self.after(UI_REFRESH_MS, push)

        self.after(500, push)

    # ------------------------------------------------------------------
    # PPG feature aggregation (for deterioration risk history)
    # ------------------------------------------------------------------
    def _schedule_ppg_aggregation(self):
        """Periodically sample PPG analysis and write aggregated rows to
        the ``ppg_features`` table at ``PPG_FEATURE_WINDOW_S`` intervals.

        Accumulates snapshots from the registry in a rolling buffer,
        then computes mean/min/max of the key scalars and inserts one row.
        """
        snapshots = []  # mutable list, captured by closure

        def aggregate():
            if self.shutdown_event.is_set():
                return

            raw = self.registry.read("max30102_raw")
            if raw and raw.get("analysis") and not raw.get("error"):
                snapshots.append({
                    "ts": time.time(),
                    "analysis": raw["analysis"],
                    "source": raw.get("source", "unknown"),
                })

            # Prune snapshots older than 2× the window
            cutoff = time.time() - 2 * PPG_FEATURE_WINDOW_S
            snapshots[:] = [s for s in snapshots if s["ts"] >= cutoff]

            # Write a row when we have enough data
            if snapshots and (
                    snapshots[-1]["ts"] - snapshots[0]["ts"] >= PPG_FEATURE_WINDOW_S):
                self._write_ppg_feature_row(snapshots)
                # Keep only the last few snapshots as overlap for the next window
                keep = max(1, len(snapshots) // 4)
                snapshots[:] = snapshots[-keep:]

            # Poll at ~1 Hz (check if window is ready)
            self.after(1000, aggregate)

        self.after(3000, aggregate)  # start after sensors are up

    def _write_ppg_feature_row(self, snapshots):
        """Compute mean/min/max from accumulated PPG snapshots and insert.

        Each snapshot contains an ``analysis`` dict from PPGProcessor.feed().
        We extract scalar fields, compute aggregates, and persist one row.
        """
        def _extract(key_path, default=None):
            """Extract a scalar from each snapshot using dotted path."""
            vals = []
            for s in snapshots:
                obj = s["analysis"]
                for part in key_path.split("."):
                    if isinstance(obj, dict):
                        obj = obj.get(part)
                    else:
                        obj = default
                        break
                if obj is not None:
                    vals.append(float(obj))
            return vals

        def _agg(vals):
            if not vals:
                return (None, None, None)
            return (sum(vals) / len(vals), min(vals), max(vals))

        # Heart rate
        hr_vals = _extract("hr")
        hr_mean, hr_min, hr_max = _agg(hr_vals)

        # HRV
        sdnn_vals = _extract("hrv.sdnn_ms")
        sdnn_mean, sdnn_min, sdnn_max = _agg(sdnn_vals)
        rmssd_vals = _extract("hrv.rmssd_ms")
        rmssd_mean, rmssd_min, rmssd_max = _agg(rmssd_vals)
        pnn50_vals = _extract("hrv.pnn50")
        pnn50_mean, _, _ = _agg(pnn50_vals)

        # Perfusion Index
        pi_vals = _extract("pi.value")
        pi_mean, pi_min, pi_max = _agg(pi_vals)
        pi_trends = []
        for s in snapshots:
            t = (s.get("analysis", {}).get("pi", {}) or {}).get("trend")
            if t:
                pi_trends.append(t)
        # Modal trend
        pi_trend = max(set(pi_trends), key=pi_trends.count) if pi_trends else None

        # Morphology
        us_vals = _extract("morphology.upstroke_ms")
        us_mean, _, _ = _agg(us_vals)
        usl_vals = _extract("morphology.upstroke_slope")
        usl_mean, _, _ = _agg(usl_vals)
        nr_vals = _extract("morphology.notch_ratio")
        nr_mean, _, _ = _agg(nr_vals)

        # Quality
        q_vals = _extract("signal_quality.score")
        q_mean, q_min, q_max = _agg(q_vals)
        ma_count = sum(1 for s in snapshots
                       if (s.get("analysis", {}).get("signal_quality", {}) or {})
                       .get("motion_artifact"))
        motion_pct = ma_count / len(snapshots) if snapshots else 0.0
        cv_vals = _extract("signal_quality.amplitude_cv")
        cv_mean, _, _ = _agg(cv_vals)

        # PPG respiratory rate
        rr_vals = _extract("resp_rr.rr_estimate")
        rr_mean, rr_min, rr_max = _agg(rr_vals)

        # Source (majority)
        sources = [s.get("source", "unknown") for s in snapshots]
        source = max(set(sources), key=sources.count) if sources else "unknown"

        now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        window_start = datetime.fromtimestamp(snapshots[0]["ts"], tz=timezone.utc)\
            .isoformat().replace("+00:00", "Z")
        window_dur = snapshots[-1]["ts"] - snapshots[0]["ts"]

        try:
            self.db.insert_ppg_features(
                timestamp=now,
                window_start=window_start,
                window_duration_s=round(window_dur, 1),
                hr_ppg_mean=round(hr_mean, 1) if hr_mean is not None else None,
                hr_ppg_min=round(hr_min, 1) if hr_min is not None else None,
                hr_ppg_max=round(hr_max, 1) if hr_max is not None else None,
                sdnn_mean=round(sdnn_mean, 1) if sdnn_mean is not None else None,
                sdnn_min=round(sdnn_min, 1) if sdnn_min is not None else None,
                sdnn_max=round(sdnn_max, 1) if sdnn_max is not None else None,
                rmssd_mean=round(rmssd_mean, 1) if rmssd_mean is not None else None,
                rmssd_min=round(rmssd_min, 1) if rmssd_min is not None else None,
                rmssd_max=round(rmssd_max, 1) if rmssd_max is not None else None,
                pnn50_mean=round(pnn50_mean, 1) if pnn50_mean is not None else None,
                pi_mean=round(pi_mean, 2) if pi_mean is not None else None,
                pi_min=round(pi_min, 2) if pi_min is not None else None,
                pi_max=round(pi_max, 2) if pi_max is not None else None,
                pi_trend=pi_trend,
                upstroke_ms_mean=round(us_mean, 1) if us_mean is not None else None,
                upstroke_slope_mean=round(usl_mean, 3) if usl_mean is not None else None,
                notch_ratio_mean=round(nr_mean, 2) if nr_mean is not None else None,
                quality_mean=round(q_mean, 1) if q_mean is not None else None,
                quality_min=round(q_min, 1) if q_min is not None else None,
                quality_max=round(q_max, 1) if q_max is not None else None,
                motion_artifact_pct=round(motion_pct, 2),
                amplitude_cv_mean=round(cv_mean, 3) if cv_mean is not None else None,
                ppg_rr_mean=round(rr_mean, 1) if rr_mean is not None else None,
                ppg_rr_min=round(rr_min, 1) if rr_min is not None else None,
                ppg_rr_max=round(rr_max, 1) if rr_max is not None else None,
                poll_count=len(snapshots),
                source=source,
            )
        except Exception as e:
            print(f"[ppg_aggregation] DB insert error: {e}")

    # ------------------------------------------------------------------
    # Sensor lifecycle
    # ------------------------------------------------------------------
    def _start_sensors(self):
        """Launch real sensor polling threads.

        In Bluetooth mode the desktop has no local hardware — the
        BluetoothReceiver + bridge feed the registry instead, so the
        I2C/serial sensor threads are skipped (and their imports never
        load smbus2/serial/Adafruit on a sensor-less PC).
        """
        try:
            if not self.bluetooth_enabled:
                from app.sensors.bme280_sensor import BME280Sensor
                from app.sensors.mlx90614_sensor import MLX90614Sensor
                from app.sensors.max30102_sensor import MAX30102Sensor
                from app.sensors.max30102_raw import MAX30102RawSensor

                self._launch_sensor(BME280Sensor(self.registry, self.shutdown_event))
                self._launch_sensor(MLX90614Sensor(self.registry, self.shutdown_event))
                self._launch_sensor(MAX30102Sensor(self.registry, self.shutdown_event))
                # Try real I2C MAX30102 for raw PPG — skips registry writes if absent.
                self._launch_sensor(MAX30102RawSensor(self.registry, self.shutdown_event))
            # Derived PPG fallback: uses real HR from Modbus MAX30102 to model
            # a realistic photoplethysmogram waveform for the graphs and
            # Cardiovascular tab.  All derived data is tagged source="derived"
            # so the UI can distinguish it from live I2C samples.
            # PPG Agent — reverse-engineers metrics from vitals + patient profile.
            # Runs in Bluetooth mode too: it consumes the bridged HR/SpO₂.
            self._launch_sensor(_create_ppg_agent(self.registry, self.db, self.shutdown_event))
            # Telegram Bot — remote monitoring, reminders, and alerts
            self._start_telegram_bot()
            # Live registry API for web dashboard
            self._start_registry_api()
            # Web Dashboard — Flask server for React/mobile access
            self._start_web_server()
            self.set_status("Bluetooth sensors started" if self.bluetooth_enabled
                            else "Sensors started")
        except Exception as e:
            self.set_status(f"Sensor error: {e}")

    def _launch_sensor(self, sensor):
        """Start a sensor in its own thread and track it."""
        name = getattr(sensor, 'name', type(sensor).__name__)
        t = threading.Thread(target=sensor.run, name=name, daemon=True)
        t.start()
        self.sensor_threads.append(t)

    def _start_bluetooth_receiver(self):
        """Start the Pi-Health SPP receiver thread (desktop builds)."""
        if not self.bluetooth_enabled or self.bluetooth_receiver is None:
            return
        self._launch_sensor(self.bluetooth_receiver)
        if not self.simulate:
            # Bridge is the only registry writer for vitals in BT mode;
            # inactive in simulate mode so mock sensors stay authoritative.
            self._bt_job = self.after(BT_BRIDGE_TICK_MS, self._bt_bridge_tick)

    def _bt_bridge_tick(self):
        """Publish fresh BT vitals (or stale-clear) to the registry, 1 Hz.

        Runs on the Tk main thread: the receiver thread never touches the
        registry. Before the first payload arrives nothing is published
        (no error spam during connect); once data has flowed, a
        disconnected/stale receiver clears the cards via all-None dicts.
        """
        try:
            if self.shutdown_event.is_set() or self.bluetooth_receiver is None:
                return
            snap = self.bluetooth_receiver.snapshot()
            updates, self._bt_had_data = bridge_updates(
                payload=snap["payload"], state=snap["state"],
                last_good_ts=snap["last_good_ts"],
                had_data=self._bt_had_data)
            for key, data in updates.items():
                self.registry.update(key, data)
        except Exception as e:
            print(f"[bt_bridge] {e}")
        if not self.shutdown_event.is_set():
            try:
                self._bt_job = self.after(BT_BRIDGE_TICK_MS, self._bt_bridge_tick)
            except tk.TclError:
                pass  # window destroyed

    def _start_telegram_bot(self):
        """Launch the Telegram bot agent (if enabled in settings).

        The bot runs in its own daemon thread with its own asyncio event
        loop.  When TELEGRAM_ENABLED is False or no token is configured,
        this is a no-op.
        """
        from app.config import settings
        if settings.TELEGRAM_ENABLED and settings.TELEGRAM_BOT_TOKEN:
            from app.agents.telegram_bot import TelegramBot
            self._launch_sensor(TelegramBot(
                self.registry, self.db, self.shutdown_event))

    def _start_registry_api(self):
        """Start a tiny HTTP server on 127.0.0.1:5001 exposing live registry data.

        The Flask web server polls this endpoint to get the absolute latest
        sensor readings (not just the last DB write, which may be stale).
        Only listens on localhost — not exposed to the network.
        """
        import json
        from http.server import HTTPServer, BaseHTTPRequestHandler

        registry = self.registry
        news2_root = self  # reference to compute_all if needed

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path == "/" or self.path == "/live":
                    snap = registry.read_all()
                    body = json.dumps(snap, default=str).encode()
                elif self.path == "/health":
                    body = b'{"status":"ok"}'
                else:
                    self.send_response(404)
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format, *args):
                pass  # silence HTTP logs

        try:
            self._registry_server = HTTPServer(("127.0.0.1", 5001), Handler)
            t = threading.Thread(
                target=self._registry_server.serve_forever,
                name="registry_api", daemon=True,
            )
            t.start()
            print("[registry_api] Live sensor endpoint on 127.0.0.1:5001")
        except Exception as e:
            print(f"[registry_api] Failed to start: {e}")

    # ------------------------------------------------------------------
    # Cloudflare Tunnel helpers (called from _start_web_server and
    # manually from the Schedule Setup tab)
    # ------------------------------------------------------------------
    def _find_cloudflared(self):
        """Locate (or download) the cloudflared binary.

        Returns the path to an executable cloudflared, or None.
        On Raspberry Pi with WiFi the network may not be ready at
        startup, so the download step retries for up to 60 seconds.
        """
        # 1. Env var override
        env_path = os.environ.get("CLOUDFLARED_PATH")
        if env_path and os.path.isfile(env_path) and os.access(env_path, os.X_OK):
            return env_path

        # 2. Search $PATH
        which = shutil.which("cloudflared")
        if which:
            return which

        # 3. Known install locations
        if os.name == "nt":
            localappdata = os.environ.get(
                "LOCALAPPDATA", tempfile.gettempdir())
            known_paths = [
                os.path.join(localappdata, "cloudflared", "cloudflared.exe"),
            ]
        else:
            known_paths = [
                "/usr/local/bin/cloudflared",
                os.path.expanduser("~/.local/bin/cloudflared"),
                "/tmp/cloudflared",
            ]
        for path in known_paths:
            if os.path.isfile(path) and os.access(path, os.X_OK):
                return path

        # 4. Download for this OS/architecture (with retries — network
        #    may not be ready on WiFi-connected Raspberry Pi)
        if os.name == "nt":
            arch = "amd64"
            download_url = (
                "https://github.com/cloudflare/cloudflared/releases/"
                "latest/download/cloudflared-windows-amd64.exe"
            )
        else:
            machine = platform.machine()
            arch_map = {
                "aarch64": "arm64",
                "arm64": "arm64",
                "x86_64": "amd64",
                "AMD64": "amd64",
            }
            arch = arch_map.get(machine, "amd64")
            download_url = (
                "https://github.com/cloudflare/cloudflared/releases/"
                f"latest/download/cloudflared-linux-{arch}"
            )
        # Persistent location first (survives reboots), tempdir as fallback
        if os.name == "nt":
            persistent_dir = os.path.join(
                os.environ.get("LOCALAPPDATA", tempfile.gettempdir()),
                "cloudflared")
            persistent_dest = os.path.join(persistent_dir, "cloudflared.exe")
            tmp_dest = os.path.join(tempfile.gettempdir(), "cloudflared.exe")
        else:
            persistent_dir = os.path.expanduser("~/.local/bin")
            persistent_dest = os.path.join(persistent_dir, "cloudflared")
            tmp_dest = os.path.join(tempfile.gettempdir(), "cloudflared")

        # Prefer persistent dir if it exists, otherwise /tmp
        try:
            os.makedirs(persistent_dir, exist_ok=True)
            dest = persistent_dest
        except Exception:
            dest = tmp_dest

        max_attempts = 5
        for attempt in range(1, max_attempts + 1):
            print(
                f"[web_server] Downloading cloudflared for {arch} "
                f"(attempt {attempt}/{max_attempts})..."
            )
            try:
                urllib.request.urlretrieve(download_url, dest)
                if os.name != "nt":  # chmod is meaningless on Windows
                    os.chmod(dest, 0o755)
                # Also copy to the other location so both are available
                other = tmp_dest if dest == persistent_dest else persistent_dest
                try:
                    os.makedirs(os.path.dirname(other), exist_ok=True)
                    shutil.copy2(dest, other)
                    if os.name != "nt":
                        os.chmod(other, 0o755)
                except Exception:
                    pass
                print(f"[web_server] cloudflared downloaded -> {dest}")
                return dest
            except Exception as e:
                print(
                    f"[web_server] cloudflared download failed "
                    f"(attempt {attempt}/{max_attempts}): {e}"
                )
                if attempt < max_attempts:
                    delay = min(2 ** attempt, 15)  # 2, 4, 8, 15 s
                    print(f"[web_server] retrying in {delay}s...")
                    time.sleep(delay)
        return None

    def _try_get_tunnel_url(self, cloudflared_bin):
        """Start a tunnel and return (url, process) on success,
        or (None, None) on failure.

        The caller MUST keep the returned process alive — it is
        the running tunnel.  Only kill it on failure.
        """
        try:
            # No console window flash on Windows (cloudflared.exe is a
            # console-subsystem binary)
            creationflags = (
                subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
            proc = subprocess.Popen(
                [cloudflared_bin, "tunnel", "--url",
                 "http://localhost:5000"],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True, bufsize=1,
                creationflags=creationflags,
            )
        except Exception as e:
            print(f"[web_server] Failed to start cloudflared: {e}")
            return None, None

        print("[web_server] Cloudflare Tunnel started")
        deadline = time.time() + 20
        accumulated = []
        success = False
        try:
            # Drain stdout on a thread — select() only supports sockets
            # on Windows, but a blocking line read is portable.
            found = []

            def _drain():
                try:
                    for line in proc.stdout:
                        accumulated.append(line)
                        if len(accumulated) > 200:
                            accumulated[:] = accumulated[-100:]
                        match = re.search(
                            r'https://[a-zA-Z0-9.-]+\.trycloudflare\.com',
                            line,
                        )
                        if match:
                            found.append(match.group(0).rstrip("."))
                except Exception:
                    pass

            threading.Thread(target=_drain, daemon=True).start()
            while time.time() < deadline and not found:
                if proc.poll() is not None and accumulated:
                    # Process exited — give the drain thread a moment to
                    # flush, then fall through to the accumulated scan.
                    time.sleep(0.3)
                    break
                time.sleep(0.2)
            if found:
                url = found[0]
                print(f"[web_server] Public: {url}")
                success = True
                return url, proc

            # Fallback: scan all accumulated output
            all_text = "".join(accumulated)
            match = re.search(
                r'https://[a-zA-Z0-9.-]+\.trycloudflare\.com',
                all_text,
            )
            if match:
                url = match.group(0).rstrip(".")
                print(f"[web_server] Public (fallback): {url}")
                success = True
                return url, proc
            else:
                tail = all_text[-500:].replace("\n", "\\n")
                print(
                    "[web_server] Tunnel URL not found after 20 s. "
                    f"Output: {tail}"
                )
                return None, None
        finally:
            # Only kill on failure — the caller keeps it alive on success
            if not success and proc.poll() is None:
                try:
                    proc.terminate()
                except Exception:
                    pass

    def _start_web_server(self):
        """Launch Flask + Cloudflare Tunnel + Telegram notify in a background thread.

        Runs asynchronously so the Tkinter dashboard starts instantly without
        waiting for the tunnel URL or Telegram notification.
        """
        import sys
        import shutil

        frozen = getattr(sys, "frozen", False)
        # news2plus-web/ is inside the news2+ project root (source mode).
        # In frozen builds server.py is bundled inside the exe and is
        # re-entered via the --flask-server sentinel — no file on disk.
        news2_root = os.path.dirname(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))))
        web_dir = os.path.join(news2_root, "news2plus-web")
        server_py = os.path.join(web_dir, "server.py")
        if not frozen and not os.path.isfile(server_py):
            print("[web_server] server.py not found at", server_py)
            return
        if frozen:
            web_dir = os.path.dirname(os.path.abspath(sys.executable))
            server_py = None

        db_path = self.db.db_path if hasattr(self.db, 'db_path') else None

        def _run():
            env = os.environ.copy()
            if db_path:
                env["NEWS2_DB_PATH"] = db_path

            # 1. Start Flask server
            try:
                log_path = os.path.join(tempfile.gettempdir(),
                                        "news2-flask.log")
                log_file = open(log_path, "a")
                if frozen:
                    flask_cmd = [sys.executable, "--flask-server",
                                 "--port", "5000", "--host", "0.0.0.0"]
                else:
                    flask_cmd = [sys.executable, server_py,
                                 "--port", "5000", "--host", "0.0.0.0"]
                creationflags = (
                    subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
                self._flask_process = subprocess.Popen(
                    flask_cmd,
                    cwd=web_dir, env=env,
                    stdout=log_file, stderr=log_file,
                    creationflags=creationflags,
                )
                print(f"[web_server] Flask PID {self._flask_process.pid}")
            except Exception as e:
                print(f"[web_server] Flask failed: {e}")
                return

            # 2. Wait for Flask to be ready
            for _ in range(20):
                time.sleep(0.5)
                try:
                    urllib.request.urlopen("http://localhost:5000/api/v1/dashboard", timeout=1)
                    break
                except Exception:
                    pass

            # 3. Get local IP
            local_ip = "localhost"
            try:
                s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                s.settimeout(0)
                s.connect(("8.8.8.8", 1))
                local_ip = s.getsockname()[0]
                s.close()
            except Exception:
                pass

            local_url = f"http://{local_ip}:5000"
            self.after(0, lambda: self.set_status(f"Web: {local_url}"))

            # 4. Start Cloudflare Tunnel (with retries — network may be
            #    slow to come up on WiFi-connected Raspberry Pi)
            public_url = local_url
            self._set_tunnel_state("local_only", local_url)
            cloudflared_bin = self._find_cloudflared()
            self._tunnel_proc = None  # keep the live tunnel process alive

            if cloudflared_bin:
                print(f"[web_server] Using cloudflared: {cloudflared_bin}")

                # Try up to 3 times (network may still be coming up)
                for tunnel_attempt in range(1, 4):
                    tunnel_url, tunnel_proc = self._try_get_tunnel_url(cloudflared_bin)
                    if tunnel_url and tunnel_proc:
                        public_url = tunnel_url
                        self._tunnel_proc = tunnel_proc  # keep alive!
                        self._set_tunnel_state("active", tunnel_url)
                        break
                    # Clean up failed attempt
                    if tunnel_proc and tunnel_proc.poll() is None:
                        try:
                            tunnel_proc.terminate()
                        except Exception:
                            pass
                    if tunnel_attempt < 3:
                        delay = 5 * tunnel_attempt
                        print(
                            f"[web_server] Tunnel attempt {tunnel_attempt} "
                            f"failed — retrying in {delay}s..."
                        )
                        time.sleep(delay)
            else:
                print(
                    "[web_server] cloudflared not found and could not be "
                    "downloaded — skipping tunnel.  Install cloudflared or "
                    "run startup.sh to use the web dashboard remotely."
                )

            # 5. Send Telegram notification
            tunnel_ok = public_url != local_url
            log_msg = (
                f"[web_server] NOTIFYING Telegram with URL: {public_url}  "
                f"(local_url={local_url}, "
                f"tunnel_url={'set' if tunnel_ok else 'NOT SET'})"
            )
            print(log_msg)
            # Also write to persistent log
            try:
                with open(os.path.join(tempfile.gettempdir(),
                                       "news2-flask.log"), "a") as lf:
                    lf.write(log_msg + "\n")
            except Exception:
                pass
            self._notify_telegram_web_url(public_url, tunnel_ok=tunnel_ok)

            # 6. Background retry — if tunnel failed, keep trying in the
            #    background.  On Raspberry Pi with WiFi the network may not
            #    be ready at startup, but will come up within a few minutes.
            if not tunnel_ok:
                def _retry_tunnel():
                    """Periodically retry download + tunnel in background."""
                    retry_delays = [15, 30, 60, 120, 180]  # seconds
                    for idx, delay in enumerate(retry_delays):
                        if self.shutdown_event.wait(delay):
                            return  # app is shutting down
                        print(
                            f"[web_server] Tunnel retry {idx + 1}/{len(retry_delays)} "
                            f"(after {delay}s)..."
                        )
                        cf_bin = self._find_cloudflared()
                        if not cf_bin:
                            continue
                        tunnel_url2, tunnel_proc2 = self._try_get_tunnel_url(cf_bin)
                        if tunnel_url2 and tunnel_proc2:
                            # Keep the new tunnel process alive (replaces
                            # any previous failed one)
                            self._tunnel_proc = tunnel_proc2
                            self._set_tunnel_state("active", tunnel_url2)
                            print(
                                "[web_server] Tunnel retry SUCCESS -> "
                                f"{tunnel_url2}"
                            )
                            self.after(0, lambda u=tunnel_url2:
                                self.set_status(f"Web: {u}"))
                            self._notify_telegram_web_url(
                                tunnel_url2, tunnel_ok=True)
                            return
                        # Clean up failed attempt
                        if tunnel_proc2 and tunnel_proc2.poll() is None:
                            try:
                                tunnel_proc2.terminate()
                            except Exception:
                                pass
                    self._set_tunnel_state("error")
                    print(
                        "[web_server] Tunnel retries exhausted — "
                        "remote access unavailable."
                    )

                t_retry = threading.Thread(
                    target=_retry_tunnel,
                    name="web_server_tunnel_retry", daemon=True,
                )
                t_retry.start()

            # 7. Tunnel watchdog — if the tunnel dies later (network blip,
            #    cloudflared crash), restart it and re-notify Telegram.
            self._start_tunnel_watchdog()

        # Launch everything in background — don't block the Tkinter mainloop
        t = threading.Thread(target=_run, name="web_server_startup", daemon=True)
        t.start()

    def _notify_telegram_web_url(self, url, tunnel_ok=False):
        """Send the web dashboard URL to registered Telegram chats.

        When *tunnel_ok* is True the URL is a public Cloudflare Tunnel
        address reachable from anywhere.  When False it is a local-network
        URL only reachable from the same LAN.
        """
        try:
            from app.config.settings import TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID
            token = TELEGRAM_BOT_TOKEN
            if not token:
                return
        except Exception:
            return

        # Read registered chat IDs from DB
        chat_ids = []
        try:
            raw = self.db.get_setting("telegram_registered_chats")
            if raw:
                chat_ids = json.loads(raw)
        except Exception:
            pass

        if TELEGRAM_CHAT_ID and str(TELEGRAM_CHAT_ID) not in [str(c) for c in chat_ids]:
            chat_ids.insert(0, str(TELEGRAM_CHAT_ID))

        # Dashboard links are "Announcement" — respect the role-routing
        # matrix so the Patient (medicine/food/lifestyle only) doesn't
        # receive them. Any error falls back to the unfiltered list
        # (same defensive style as the rest of this method).
        try:
            from app.config.settings import (normalize_message_routes,
                                             filter_chat_ids_by_category)
            roles_raw = self.db.get_setting("telegram_device_roles")
            routes_raw = self.db.get_setting("telegram_message_routes")
            roles = json.loads(roles_raw) if roles_raw else {}
            routes = normalize_message_routes(
                json.loads(routes_raw) if routes_raw else None)
            if isinstance(roles, dict):
                chat_ids = filter_chat_ids_by_category(
                    chat_ids, roles, routes, "Announcement")
        except Exception:
            pass

        if not chat_ids:
            return

        if tunnel_ok:
            message = (
                f"🟢 *NEWS2+ Dashboard is Live*\n\n"
                f"🌐 {url}\n"
                f"🕐 {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
                f"_Opens inside Telegram — tap below:_"
            )
        else:
            message = (
                f"🟡 *NEWS2+ Dashboard — Local Only*\n\n"
                f"🏠 {url}\n"
                f"🕐 {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
                f"_Cloudflare Tunnel is being set up…_\n"
                f"_A remote link will follow shortly._"
            )

        # Inline button opens the dashboard inside Telegram's built-in browser
        inline_keyboard = {
            "inline_keyboard": [[
                {
                    "text": "📊 Open Dashboard",
                    "url": url,
                },
                {
                    "text": "🔄 Refresh",
                    "callback_data": "refresh_dashboard",
                },
            ]]
        }

        api_url = f"https://api.telegram.org/bot{token}/sendMessage"
        for cid in chat_ids:
            try:
                payload = json.dumps({
                    "chat_id": cid,
                    "text": message,
                    "parse_mode": "Markdown",
                    "reply_markup": inline_keyboard,
                }).encode()
                req = urllib.request.Request(api_url, data=payload,
                    headers={"Content-Type": "application/json"})
                urllib.request.urlopen(req, timeout=5)
            except Exception:
                pass

    # ------------------------------------------------------------------
    # Tunnel state — thread-safe get/set for the Schedule tab panel
    # ------------------------------------------------------------------
    def _set_tunnel_state(self, status, url=None):
        """Thread-safe: schedule a tunnel state update on the main thread.

        Call from any thread — the actual assignment runs via
        ``root.after(0, ...)`` so Tkinter widgets can safely read
        ``self._tunnel_status`` and ``self._tunnel_url``.
        """
        def _apply():
            self._tunnel_status = status
            if url is not None:
                self._tunnel_url = url
        self.after(0, _apply)

    def get_tunnel_status(self):
        """Return a dict describing the current tunnel state.

        Safe to call from the main thread (e.g. a tab's refresh method).
        """
        return {
            "status": self._tunnel_status,
            "url": self._tunnel_url,
            "is_active": self._tunnel_status == "active",
            "is_local": self._tunnel_status in ("local_only", "stopped"),
        }

    def manual_download_cloudflared(self):
        """Download the cloudflared binary in a background thread.

        Safe to call from the main thread.  Updates tunnel status to
        ``"downloading"`` while the download runs and to ``"stopped"``
        (or ``"error"``) when it finishes.
        """
        self._set_tunnel_state("downloading")
        def _dl():
            try:
                bin_path = self._find_cloudflared()
                if bin_path:
                    self._set_tunnel_state("stopped")
                    print(f"[tunnel_panel] cloudflared ready at {bin_path}")
                else:
                    self._set_tunnel_state("error")
                    print("[tunnel_panel] cloudflared download failed")
            except Exception as e:
                self._set_tunnel_state("error")
                print(f"[tunnel_panel] download error: {e}")
        threading.Thread(target=_dl, name="tunnel_download", daemon=True).start()

    def manual_start_tunnel(self):
        """Start the Cloudflare Tunnel in a background thread.

        Safe to call from the main thread.  Requires that cloudflared is
        already installed (see ``manual_download_cloudflared``).
        """
        self._set_tunnel_state("starting")
        def _start():
            cf_bin = self._find_cloudflared()
            if not cf_bin:
                self._set_tunnel_state("error")
                print("[tunnel_panel] cloudflared not found — download first")
                return
            tunnel_url, tunnel_proc = self._try_get_tunnel_url(cf_bin)
            if tunnel_url and tunnel_proc:
                # Kill any previous tunnel process
                with self._tunnel_lock:
                    if (hasattr(self, '_tunnel_proc') and self._tunnel_proc
                            and self._tunnel_proc.poll() is None):
                        try:
                            self._tunnel_proc.terminate()
                        except Exception:
                            pass
                    self._tunnel_proc = tunnel_proc
                self._set_tunnel_state("active", tunnel_url)
                self.after(0, lambda u=tunnel_url:
                    self.set_status(f"Web: {u}"))
                self._notify_telegram_web_url(tunnel_url, tunnel_ok=True)
                print(f"[tunnel_panel] Tunnel active: {tunnel_url}")
            else:
                self._set_tunnel_state("error")
                print("[tunnel_panel] Tunnel start failed")
        threading.Thread(target=_start, name="tunnel_manual_start",
                         daemon=True).start()

    def manual_broadcast_url(self):
        """Re-send the current dashboard URL to Telegram chats."""
        if self._tunnel_url:
            self._notify_telegram_web_url(
                self._tunnel_url,
                tunnel_ok=(self._tunnel_status == "active"),
            )

    def _stop_web_server(self):
        """Kill the Flask subprocess and tunnel if running."""
        if self._flask_process and self._flask_process.poll() is None:
            self._flask_process.terminate()
            try:
                self._flask_process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self._flask_process.kill()
        # Kill the tracked tunnel process
        if hasattr(self, '_tunnel_proc') and self._tunnel_proc and self._tunnel_proc.poll() is None:
            try:
                self._tunnel_proc.terminate()
                self._tunnel_proc.wait(timeout=3)
            except Exception:
                try:
                    self._tunnel_proc.kill()
                except Exception:
                    pass
        # Also kill any stray cloudflared tunnels (belt-and-suspenders)
        try:
            if os.name == "nt":
                subprocess.run(["taskkill", "/F", "/IM", "cloudflared.exe"],
                              capture_output=True)
            else:
                subprocess.run(["pkill", "-f", "cloudflared tunnel.*5000"],
                              capture_output=True)
        except Exception:
            pass

    def _start_tunnel_watchdog(self):
        """Background watchdog that restarts the tunnel if it dies mid-run.

        Polls every 30s. If the tracked cloudflared process has exited,
        spawns a fresh tunnel and re-notifies Telegram with the new URL.
        No-op while no tunnel has ever been established — initial startup
        failures are handled by the startup retry thread.
        """
        def _watch():
            while not self.shutdown_event.wait(30):
                try:
                    with self._tunnel_lock:
                        proc = self._tunnel_proc
                    if proc is None or proc.poll() is None:
                        continue  # no tunnel yet, or still alive
                    print("[web_server] Tunnel died — restarting (watchdog)...")
                    cf_bin = self._find_cloudflared()
                    if not cf_bin:
                        self._set_tunnel_state("error")
                        print("[web_server] watchdog: cloudflared missing — will retry")
                        continue
                    tunnel_url, tunnel_proc = self._try_get_tunnel_url(cf_bin)
                    if tunnel_url and tunnel_proc:
                        with self._tunnel_lock:
                            self._tunnel_proc = tunnel_proc
                        self._set_tunnel_state("active", tunnel_url)
                        self.after(0, lambda u=tunnel_url:
                            self.set_status(f"Web: {u}"))
                        self._notify_telegram_web_url(tunnel_url, tunnel_ok=True)
                        print(f"[web_server] Watchdog restarted tunnel -> {tunnel_url}")
                    else:
                        if tunnel_proc and tunnel_proc.poll() is None:
                            try:
                                tunnel_proc.terminate()
                            except Exception:
                                pass
                        self._set_tunnel_state("error")
                        print("[web_server] Watchdog restart failed — will retry in 30s")
                except Exception as e:
                    print(f"[web_server] Watchdog error: {e}")

        threading.Thread(target=_watch, name="web_server_tunnel_watchdog",
                         daemon=True).start()

    # ------------------------------------------------------------------
    # Simulation Controls (simulate mode only)
    # ------------------------------------------------------------------
    def _show_simulation_controls(self):
        """Show a dialog to manually set simulation vital sign parameters.

        Called once at startup in simulate mode.  Can be reopened anytime
        via the Dashboard tab's 'Sim Controls' button.
        """
        self._sim_dialog = tk.Toplevel(self)
        self._sim_dialog.title("Simulation Controls")
        self._sim_dialog.geometry("460x440")
        self._sim_dialog.configure(bg=COLORS["bg"])
        self._sim_dialog.resizable(False, False)
        self._sim_dialog.transient(self)
        self._sim_dialog.grab_set()
        self._sim_dialog.protocol("WM_DELETE_WINDOW",
                                   self._on_sim_controls_close)

        # Center
        self._sim_dialog.update_idletasks()
        x = self.winfo_x() + (self.winfo_width() - 460) // 2
        y = self.winfo_y() + (self.winfo_height() - 440) // 2
        self._sim_dialog.geometry(f"+{max(0,x)}+{max(0,y)}")

        # Header
        header = tk.Frame(self._sim_dialog, bg=COLORS["bg"])
        header.pack(fill="x", padx=20, pady=(16, 6))
        tk.Label(header, text="SIMULATION MODE",
                 font=(FONT_MONO, 9, "bold"), fg=COLORS["primary"],
                 bg=COLORS["bg"]).pack(anchor="w")
        tk.Label(header, text="Manual Vital Sign Controls",
                 font=(FONT_DISPLAY, 14, "bold"), fg=COLORS["ink"],
                 bg=COLORS["bg"]).pack(anchor="w")
        tk.Label(header, text="Set baseline values and ± range for each "
                 "vital sign. Changes take effect immediately.",
                 font=(FONT_BODY, 8), fg=COLORS["ink_muted"],
                 bg=COLORS["bg"]).pack(anchor="w", pady=(2, 0))
        tk.Frame(self._sim_dialog, bg=COLORS["border"], height=1).pack(
            fill="x", padx=20, pady=(6, 8))

        # Controls area
        ctrl = tk.Frame(self._sim_dialog, bg=COLORS["bg"])
        ctrl.pack(fill="both", expand=True, padx=20, pady=4)

        self._sim_vars = {}
        self._sim_labels = {}

        params = [
            ("heart_rate",    "Heart Rate",    "BPM",   40, 180, 1),
            ("spo2",          "SpO₂",          "%",     80, 100, 1),
            ("temperature_c", "Temperature",   "°C",    34.0, 41.0, 0.1),
            ("respiratory_rate", "Resp. Rate", "bpm",   5, 40, 1),
            ("systolic_bp",   "Systolic BP",   "mmHg",  70, 220, 1),
        ]

        for i, (key, label, unit, vmin, vmax, step) in enumerate(params):
            baseline, amp, period = self.sim_params[key]

            row = tk.Frame(ctrl, bg=COLORS["bg"])
            row.pack(fill="x", pady=5)

            # Label
            tk.Label(row, text=label, font=(FONT_BODY, 10, "bold"),
                     fg=COLORS["ink"], bg=COLORS["bg"], width=14,
                     anchor="w").pack(side="left")

            # Baseline spinbox
            var_base = tk.DoubleVar(value=float(baseline))
            self._sim_vars[f"{key}_base"] = var_base
            sb = tk.Spinbox(row, textvariable=var_base, from_=vmin, to=vmax,
                            increment=step, width=6,
                            font=(FONT_MONO, 10),
                            bg=COLORS["field_bg"], fg=COLORS["ink"],
                            buttonbackground=COLORS["surface_raised"],
                            insertbackground=COLORS["ink"],
                            relief="solid", borderwidth=1)
            sb.pack(side="left", padx=(0, 4))

            tk.Label(row, text=unit, font=(FONT_BODY, 8),
                     fg=COLORS["ink_muted"], bg=COLORS["bg"],
                     width=5, anchor="w").pack(side="left")

            # Range label
            tk.Label(row, text="  ±", font=(FONT_BODY, 9),
                     fg=COLORS["ink_muted"], bg=COLORS["bg"]).pack(side="left")

            # Range spinbox
            var_amp = tk.DoubleVar(value=float(amp))
            self._sim_vars[f"{key}_amp"] = var_amp
            sb2 = tk.Spinbox(row, textvariable=var_amp, from_=0, to=50,
                             increment=1, width=4,
                             font=(FONT_MONO, 10),
                             bg=COLORS["field_bg"], fg=COLORS["ink"],
                             buttonbackground=COLORS["surface_raised"],
                             insertbackground=COLORS["ink"],
                             relief="solid", borderwidth=1)
            sb2.pack(side="left", padx=(2, 0))

            # Preview
            val_lbl = tk.Label(row, text="", font=(FONT_MONO, 9),
                               fg=COLORS["ink_muted"], bg=COLORS["bg"],
                               width=20, anchor="w")
            val_lbl.pack(side="left", padx=(12, 0))
            self._sim_labels[key] = val_lbl

        # Update previews on any change
        for var in self._sim_vars.values():
            var.trace_add("write", lambda *a: self._update_sim_preview())

        self._update_sim_preview()

        # Buttons
        btn_frame = tk.Frame(self._sim_dialog, bg=COLORS["bg"])
        btn_frame.pack(fill="x", padx=20, pady=(8, 16))

        FlatButton(btn_frame, "Reset Defaults", self._reset_sim_defaults,
                   kind="ghost").pack(side="left")

        FlatButton(btn_frame, "Close & Start", self._on_sim_controls_close,
                   kind="primary").pack(side="right")

        self.wait_window(self._sim_dialog)
        self._sim_dialog = None
        self.lift()
        self.focus_force()

    def _on_sim_controls_close(self):
        """Apply the simulation parameters and close the dialog."""
        self._apply_sim_params()
        if self._sim_dialog:
            self._sim_dialog.destroy()
            self._sim_dialog = None

    def _apply_sim_params(self):
        """Copy dialog values into self.sim_params."""
        for key in self.sim_params:
            base_var = self._sim_vars.get(f"{key}_base")
            amp_var = self._sim_vars.get(f"{key}_amp")
            if base_var and amp_var:
                _, _, period = self.sim_params[key]
                self.sim_params[key] = (base_var.get(), amp_var.get(), period)

    def _update_sim_preview(self):
        """Update the range preview labels."""
        for key, lbl in self._sim_labels.items():
            base_var = self._sim_vars.get(f"{key}_base")
            amp_var = self._sim_vars.get(f"{key}_amp")
            if base_var and amp_var:
                lo = base_var.get() - amp_var.get()
                hi = base_var.get() + amp_var.get()
                if key == "temperature_c":
                    lbl.configure(text=f"→ {lo:.1f} … {hi:.1f}")
                else:
                    lbl.configure(text=f"→ {lo:.0f} … {hi:.0f}")

    def _reset_sim_defaults(self):
        """Reset all simulation parameters to defaults."""
        defaults = {
            "heart_rate":       (72, 5, 15),
            "spo2":             (98, 1, 30),
            "temperature_c":    (36.6, 0.4, 120),
            "respiratory_rate": (14, 2, 20),
            "systolic_bp":      (120, 5, 60),
        }
        for key, (base, amp, period) in defaults.items():
            self.sim_params[key] = (base, amp, period)
            base_var = self._sim_vars.get(f"{key}_base")
            amp_var = self._sim_vars.get(f"{key}_amp")
            if base_var:
                base_var.set(base)
            if amp_var:
                amp_var.set(amp)

    def open_simulation_controls(self):
        """Public method — reopen simulation controls from Dashboard."""
        if not self.simulate:
            return
        self._show_simulation_controls()

    def _start_mock_sensors(self):
        """Launch mock sensors using the manually configured sim_params."""
        from app.sensors.base import MockSensor

        # Capture current params
        hr_base, hr_amp, hr_period = self.sim_params["heart_rate"]
        spo2_base, spo2_amp, spo2_period = self.sim_params["spo2"]
        temp_base, temp_amp, temp_period = self.sim_params["temperature_c"]
        rr_base, rr_amp, rr_period = self.sim_params["respiratory_rate"]
        bp_base, bp_amp, bp_period = self.sim_params["systolic_bp"]

        # Derive breathing cycle period from baseline RR
        _rr_period_s = 60.0 / max(1, rr_base)

        class MockBME280(MockSensor):
            name = "bme280"

            # Hold last computed RR so it's always available
            _last_rr = rr_base
            _last_breath = False

            def poll(self):
                t = self._elapsed()
                room_temp = self._jitter(22 + self._sine(t, period=30, lo=-1, hi=1), 0.01)
                hum = self._jitter(55 + self._sine(t, period=4.5, lo=-8, hi=8), 0.03)
                pres = self._jitter(1013 + self._sine(t, period=60, lo=-3, hi=3), 0.01)

                # Respiratory rate — derive from baseline + sine variation
                breath = False
                period_s = _rr_period_s
                sin_pos = (t % period_s) / period_s
                if 0.48 <= sin_pos <= 0.52:
                    breath = True
                    # Apply ±amp variation to the instantaneous RR
                    rr_inst = rr_base + self._jitter(0, rr_amp / max(1, rr_base))
                    MockBME280._last_rr = round(max(1, rr_inst), 1)
                    MockBME280._last_breath = True
                else:
                    MockBME280._last_breath = False

                return {
                    "temperature_c": round(room_temp, 2),
                    "humidity_rh": round(hum, 2),
                    "pressure_hpa": round(pres, 2),
                    "respiratory_rate": MockBME280._last_rr,
                    "breath_detected": MockBME280._last_breath,
                    "breath_state": ("breathing" if MockBME280._last_rr
                                     else "no breath"),
                    "error": None,
                }

        class MockMLX90614(MockSensor):
            name = "mlx90614"

            def poll(self):
                t = self._elapsed()
                body = self._jitter(
                    temp_base + self._sine(t, period=temp_period,
                                           lo=-temp_amp/2, hi=temp_amp/2),
                    0.02)
                ambient = self._jitter(22 + self._sine(t, period=60, lo=-1, hi=1), 0.01)
                return {
                    "temperature_c": round(body, 2),
                    "ambient_temp_c": round(ambient, 2),
                    "error": None,
                }

        class MockMAX30102(MockSensor):
            name = "max30102"

            def poll(self):
                t = self._elapsed()
                hr = self._jitter(
                    hr_base + self._sine(t, period=hr_period,
                                         lo=-hr_amp, hi=hr_amp),
                    0.04)
                spo2 = self._jitter(
                    spo2_base + self._sine(t, period=spo2_period,
                                           lo=-spo2_amp, hi=spo2_amp),
                    0.02)
                return {
                    "heart_rate": round(hr),
                    "spo2": round(spo2),
                    "error": None,
                }

        self._launch_sensor(MockBME280(self.registry, self.shutdown_event))
        self._launch_sensor(MockMLX90614(self.registry, self.shutdown_event))
        self._launch_sensor(MockMAX30102(self.registry, self.shutdown_event))
        self._launch_sensor(_create_ppg_agent(self.registry, self.db, self.shutdown_event))
        self._start_telegram_bot()
        self._start_web_server()

        hr_lo = int(hr_base - hr_amp)
        hr_hi = int(hr_base + hr_amp)
        spo2_lo = int(spo2_base - spo2_amp)
        spo2_hi = int(spo2_base + spo2_amp)
        self.set_status(
            f"Simulating: HR {hr_lo}-{hr_hi} | SpO₂ {spo2_lo}-{spo2_hi}% | "
            f"Temp {temp_base:.1f}°C | RR {rr_base:.0f} | BP {bp_base:.0f}")

    # ------------------------------------------------------------------
    # Tab switching
    # ------------------------------------------------------------------
    def _on_tab_changed(self, event):
        tab_idx = self.notebook.index(self.notebook.select())
        self.graphs_tab.set_active(tab_idx == 2)

    # ------------------------------------------------------------------
    # ACVPU callback
    # ------------------------------------------------------------------
    def _on_acvpu_complete(self, code, record):
        """Called when the clinician completes an ACVPU assessment."""
        self.acvpu_state = code
        self.acvpu_record = record

        # Write to database
        try:
            self.db.insert_assessment(**record)
        except Exception as e:
            print(f"[acvpu] DB insert error: {e}")

        # Push to registry so the dashboard updates immediately
        from app.ui.theme import ACVPU_INFO
        info = ACVPU_INFO.get(code, {})
        self.registry.update("acvpu", {
            "value": code,
            "label": info.get("label", ""),
            "score": info.get("score", 0),
            "timestamp": time.time(),
            "error": None,
        })

        self.set_status(f"ACVPU assessment recorded: {info.get('label', code)}")

    # ------------------------------------------------------------------
    # Kiosk mode
    # ------------------------------------------------------------------
    def _enter_kiosk(self):
        """Switch to borderless fullscreen and enable hot-corner exit."""
        self.attributes('-fullscreen', True)
        self.set_status("Kiosk mode — tap top-right corner 5× in 3s to exit")

        # Intercept all taps for hot-corner detection
        self.bind("<Button-1>", self._on_hot_corner_tap)

        # Block window close — only hot-corner can exit
        self.protocol("WM_DELETE_WINDOW", lambda: None)

    def _on_hot_corner_tap(self, event):
        """Track taps in the hidden top-right corner zone.

        Five taps within 3 seconds triggers kiosk exit.
        The zone is deliberately invisible — no visual feedback.
        """
        w = self.winfo_width()
        # Top-right corner: within HC_SIZE pixels of right edge and top edge
        if event.x >= w - self._HC_SIZE and event.y <= self._HC_SIZE:
            now = time.time()
            self._hc_taps.append(now)
            # Purge taps outside the time window
            self._hc_taps = [t for t in self._hc_taps
                             if now - t <= self._HC_WINDOW_S]
            if len(self._hc_taps) >= self._HC_TAPS_REQUIRED:
                self._exit_kiosk()

    def _exit_kiosk(self):
        """Exit fullscreen and restore normal close behavior."""
        self.attributes('-fullscreen', False)
        self.unbind("<Button-1>")
        self._hc_taps.clear()
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.set_status("Kiosk mode exited")

    # ------------------------------------------------------------------
    # Shutdown
    # ------------------------------------------------------------------
    def on_close(self):
        """Gracefully stop all threads and close the window."""
        self.shutdown_event.set()
        self.set_status("Shutting down…")

        # Stop registry API server
        if hasattr(self, '_registry_server') and self._registry_server:
            self._registry_server.shutdown()
        # Stop web dashboard subprocess
        self._stop_web_server()

        for t in self.sensor_threads:
            t.join(timeout=2)

        self.db.prune_old()
        self.destroy()


if __name__ == "__main__":
    app = News2App(simulate=False)
    app.mainloop()
