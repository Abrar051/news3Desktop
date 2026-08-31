"""Early Warning tab — deterioration risk score and clinical event logging.

Displays a live 0–100 deterioration risk score computed from NEWS2 trends,
PPG-derived metrics (HRV, PI, morphology, signal quality), and patient
chronic risk factors.  Includes a form for manually logging clinical events
so the risk score can be retrospectively validated.

**EXPLORATORY — NOT A CLINICAL DIAGNOSTIC TOOL.**
"""

import tkinter as tk
from tkinter import ttk
import time
import json
from datetime import datetime, timezone, timedelta
import threading

import pandas as pd

from app.ui.theme import COLORS, FONT_BODY, FONT_MONO, FONT_DISPLAY
from app.ui.widgets import (FlatButton, make_card, ScrollableTab, tab_header)
from app.config.settings import EVENT_TYPES, PPG_FEATURE_WINDOW_S
from app.utils.deterioration_risk import compute_deterioration_risk
from app.utils.feature_pipeline import build_feature_table, _compute_24h_adherence


RISK_BAND_COLORS = {
    "low":       {"ink": COLORS["score0_ink"], "bg": COLORS["score0_bg"]},
    "moderate":  {"ink": COLORS["score1_ink"], "bg": COLORS["score1_bg"]},
    "elevated":  {"ink": COLORS["score2_ink"], "bg": COLORS["score2_bg"]},
    "high":      {"ink": COLORS["score3_ink"], "bg": COLORS["score3_bg"]},
}

CONFIDENCE_LEVELS = {"Low (unsure)": 0.33, "Medium (probable)": 0.67, "High (certain)": 1.0}
CONFIDENCE_LABELS = list(CONFIDENCE_LEVELS.keys())
REFRESH_INTERVAL_MS = 7000  # refresh risk score every 7 seconds


class EarlyWarningTab(ScrollableTab):
    """Notebook tab: live deterioration risk score + clinical event logging."""

    def __init__(self, parent, registry, db):
        super().__init__(parent)
        self.registry = registry
        self.db = db

        # Rolling buffer for in-memory PPG snapshots (avoids polling DB too often)
        self._ppg_snapshots = []  # list of {ts, analysis} dicts
        self._last_score = None

        # Auto-logger agent state
        self._auto_log_cooldown = {}     # key → timestamp of last auto-log
        self._score_history = []         # list of (timestamp, score) for sustained checks
        self._AUTO_LOG_COOLDOWN_S = 180  # min 3 min between similar auto-events
        self._last_news2_logged = None   # NEWS2 level at last auto-event (prevents spam)

        self._build_header()
        self._build_disclaimer()
        self._build_risk_panels()
        self._build_component_bars()
        self._build_clinical_event_form()
        self._build_events_table()
        self._build_status()

        self._refresh_events_table()
        self._schedule_refresh()

    # ==================================================================
    # Header
    # ==================================================================
    def _build_header(self):
        tab_header(self.body, "EARLY WARNING", "Deterioration Risk Monitor",
                   desc="Rule-based composite score combining NEWS2 trends, "
                        "PPG-derived metrics (HRV, perfusion, morphology), and "
                        "chronic risk factors.  For research and exploratory "
                        "use only.")

    # ==================================================================
    # Disclaimer banner
    # ==================================================================
    def _build_disclaimer(self):
        banner = tk.Frame(self._inner, bg=COLORS["score2_bg"],
                          highlightthickness=1,
                          highlightbackground=COLORS["score2_ink"])
        banner.pack(fill="x", padx=20, pady=(0, 10))

        tk.Label(banner,
            text="⚠ EXPLORATORY — NOT A CLINICAL DIAGNOSTIC TOOL.  "
                 "This score has NOT been validated against real clinical "
                 "events.  Do not use for clinical decision-making.",
            font=(FONT_BODY, 8, "bold"), fg=COLORS["score2_ink"],
            bg=COLORS["score2_bg"], anchor="w", justify="left",
            wraplength=700
        ).pack(fill="x", padx=12, pady=8)

    # ==================================================================
    # Risk score + drivers panels
    # ==================================================================
    def _build_risk_panels(self):
        row = tk.Frame(self._inner, bg=COLORS["bg"])
        row.pack(fill="x", padx=20, pady=(0, 10))

        # --- Score card (left) ---
        score_outer, score_inner = make_card(row, "Deterioration Risk Score")
        score_outer.pack(side="left", fill="both", expand=False,
                         padx=(0, 8))

        # Large score number
        self._score_lbl = tk.Label(score_inner, text="--",
                                    font=(FONT_DISPLAY, 44, "bold"),
                                    fg=COLORS["ink_muted"],
                                    bg=COLORS["surface"])
        self._score_lbl.pack()

        # Risk band badge
        self._band_lbl = tk.Label(score_inner, text="Waiting for data",
                                   font=(FONT_MONO, 12, "bold"),
                                   fg=COLORS["ink_muted"],
                                   bg=COLORS["surface"],
                                   padx=16, pady=4)
        self._band_lbl.pack(pady=(4, 8))

        # Chronic multiplier label
        self._mult_lbl = tk.Label(score_inner, text="",
                                   font=(FONT_BODY, 8),
                                   fg=COLORS["ink_muted"],
                                   bg=COLORS["surface"])
        self._mult_lbl.pack()

        # --- Drivers card (right) ---
        drv_outer, drv_inner = make_card(row, "Risk Drivers")
        drv_outer.pack(side="left", fill="both", expand=True)

        self._drivers_text = tk.Text(drv_inner, height=4, width=40,
                                      font=(FONT_BODY, 10),
                                      bg=COLORS["surface"],
                                      fg=COLORS["ink"],
                                      relief="flat",
                                      wrap="word", padx=4, pady=4,
                                      state="disabled")
        self._drivers_text.pack(fill="both", expand=True)

    # ==================================================================
    # Component breakdown bars
    # ==================================================================
    def _build_component_bars(self):
        outer, inner = make_card(self._inner, "Component Breakdown")
        outer.pack(fill="x", padx=20, pady=(0, 10))

        self._comp_bars = {}
        components = [
            ("news2_trend",     "NEWS2 Trend"),
            ("rmssd_deviation", "RMSSD Deviation"),
            ("pi_trend",        "Perfusion Index Trend"),
            ("spo2_trend",      "SpO₂ Trend"),
            ("rr_disagreement", "PPG-RR vs BME RR"),
            ("quality_drop",    "Signal Quality Drop"),
        ]

        for key, label in components:
            cframe = tk.Frame(inner, bg=COLORS["surface"])
            cframe.pack(fill="x", pady=2)

            # Label
            tk.Label(cframe, text=label,
                     font=(FONT_BODY, 9, "bold"),
                     fg=COLORS["ink"], bg=COLORS["surface"],
                     width=22, anchor="w").pack(side="left")

            # Bar
            bar_canvas = tk.Canvas(cframe, bg=COLORS["border"],
                                    height=16, highlightthickness=0)
            bar_canvas.pack(side="left", fill="x", expand=True, padx=(8, 8))

            # Value label
            val_lbl = tk.Label(cframe, text="--",
                               font=(FONT_MONO, 9),
                               fg=COLORS["ink_muted"],
                               bg=COLORS["surface"], width=8, anchor="e")
            val_lbl.pack(side="right")

            self._comp_bars[key] = {
                "canvas": bar_canvas,
                "label": val_lbl,
            }

    # ==================================================================
    # Clinical event form
    # ==================================================================
    def _build_clinical_event_form(self):
        outer, inner = make_card(self._inner, "Log Clinical Event")
        outer.pack(fill="x", padx=20, pady=(0, 10))

        # Row 0 — Event type + confidence
        row0 = tk.Frame(inner, bg=COLORS["surface"])
        row0.pack(fill="x", pady=(0, 4))

        tk.Label(row0, text="Event Type",
                 font=(FONT_MONO, 8, "bold"), fg=COLORS["ink_muted"],
                 bg=COLORS["surface"]).pack(anchor="w")
        self._event_type_var = tk.StringVar(value=EVENT_TYPES[0])
        type_combo = ttk.Combobox(row0, textvariable=self._event_type_var,
                                  values=EVENT_TYPES, state="readonly",
                                  width=24, font=(FONT_BODY, 12))
        type_combo.pack(pady=(2, 8))

        # Timestamp
        tk.Label(row0, text="Event Timestamp",
                 font=(FONT_MONO, 8, "bold"), fg=COLORS["ink_muted"],
                 bg=COLORS["surface"]).pack(anchor="w")
        self._event_ts_var = tk.StringVar(
            value=datetime.now().strftime("%Y-%m-%dT%H:%M"))
        ts_frame = tk.Frame(row0, bg=COLORS["surface"])
        ts_frame.pack(fill="x", pady=(2, 4))
        tk.Entry(ts_frame, textvariable=self._event_ts_var,
                 font=(FONT_BODY, 12), width=20,
                 bg=COLORS["field_bg"], fg=COLORS["ink"],
                 relief="flat", highlightthickness=1,
                 highlightbackground=COLORS["border"],
                 highlightcolor=COLORS["primary"]
                 ).pack(side="left")
        tk.Label(ts_frame, text=" YYYY-MM-DDTHH:MM",
                 font=(FONT_BODY, 8), fg=COLORS["ink_muted"],
                 bg=COLORS["surface"]).pack(side="left")

        # Event Label (short description)
        tk.Label(row0, text="Event Label (short description)",
                 font=(FONT_MONO, 8, "bold"), fg=COLORS["ink_muted"],
                 bg=COLORS["surface"]).pack(anchor="w")
        self._event_label_var = tk.StringVar()
        tk.Entry(row0, textvariable=self._event_label_var,
                 font=(FONT_BODY, 12), width=30,
                 bg=COLORS["field_bg"], fg=COLORS["ink"],
                 relief="flat", highlightthickness=1,
                 highlightbackground=COLORS["border"],
                 highlightcolor=COLORS["primary"]
                 ).pack(fill="x", pady=(2, 8))

        # Confidence
        tk.Label(row0, text="Confidence",
                 font=(FONT_MONO, 8, "bold"), fg=COLORS["ink_muted"],
                 bg=COLORS["surface"]).pack(anchor="w")
        self._conf_var = tk.StringVar(value=CONFIDENCE_LABELS[-1])
        conf_combo = ttk.Combobox(row0, textvariable=self._conf_var,
                                  values=CONFIDENCE_LABELS,
                                  state="readonly", width=24,
                                  font=(FONT_BODY, 12))
        conf_combo.pack(pady=(2, 8))

        # Notes
        tk.Label(row0, text="Notes",
                 font=(FONT_MONO, 8, "bold"), fg=COLORS["ink_muted"],
                 bg=COLORS["surface"]).pack(anchor="w")
        self._event_notes = tk.Text(row0, height=3, width=40,
                                     font=(FONT_BODY, 11),
                                     bg=COLORS["field_bg"], fg=COLORS["ink"],
                                     relief="flat", highlightthickness=1,
                                     highlightbackground=COLORS["border"],
                                     highlightcolor=COLORS["primary"],
                                     wrap="word", padx=8, pady=6)
        self._event_notes.pack(fill="x", pady=(2, 0))

        # Recorded by
        tk.Label(row0, text="Recorded By",
                 font=(FONT_MONO, 8, "bold"), fg=COLORS["ink_muted"],
                 bg=COLORS["surface"]).pack(anchor="w", pady=(8, 0))
        self._recorded_by_var = tk.StringVar()
        tk.Entry(row0, textvariable=self._recorded_by_var,
                 font=(FONT_BODY, 12), width=24,
                 bg=COLORS["field_bg"], fg=COLORS["ink"],
                 relief="flat", highlightthickness=1,
                 highlightbackground=COLORS["border"],
                 highlightcolor=COLORS["primary"]
                 ).pack(pady=(2, 0))

        # Action bar
        bar = tk.Frame(inner, bg=COLORS["surface"])
        bar.pack(fill="x", pady=(12, 0))

        FlatButton(bar, "Save Event", command=self._save_event,
                   kind="primary").pack(side="left", padx=(0, 8))
        FlatButton(bar, "Clear Form", command=self._clear_event_form,
                   kind="ghost").pack(side="left")

        self._event_status = tk.Label(bar, text="",
                                       font=(FONT_BODY, 8),
                                       fg=COLORS["ink_muted"],
                                       bg=COLORS["surface"])
        self._event_status.pack(side="right", padx=12)

    # ==================================================================
    # Events table
    # ==================================================================
    def _build_events_table(self):
        outer, inner = make_card(self._inner, "Recent Clinical Events")
        outer.pack(fill="both", expand=True, padx=20, pady=(0, 10))

        columns = ("id", "timestamp", "type", "label", "recorded_by",
                   "confidence", "notes", "delete")
        self._events_tree = ttk.Treeview(inner, columns=columns,
                                          show="headings", height=8)

        col_config = {
            "id":           ("ID",          40,  "center"),
            "timestamp":    ("Timestamp",   130, "w"),
            "type":         ("Type",        130, "w"),
            "label":        ("Label",       100, "w"),
            "recorded_by":  ("Recorded By", 90,  "w"),
            "confidence":   ("Conf",        50,  "center"),
            "notes":        ("Notes",       250, "w"),
            "delete":       ("",            60,  "center"),
        }
        for col, (heading, width, anchor) in col_config.items():
            self._events_tree.heading(col, text=heading)
            self._events_tree.column(col, width=width, anchor=anchor, minwidth=width)

        vsb = ttk.Scrollbar(inner, orient="vertical",
                            command=self._events_tree.yview)
        self._events_tree.configure(yscrollcommand=vsb.set)
        self._events_tree.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")

        self._events_tree.tag_configure("even", background=COLORS["field_bg"])
        self._events_tree.tag_configure("odd",  background=COLORS["surface"])

        self._events_tree.bind("<ButtonRelease-1>", self._on_event_table_click)
        self._events_tree.bind("<Double-1>", self._on_event_double_click)

    # ==================================================================
    # Status bar
    # ==================================================================
    def _build_status(self):
        self._status_lbl = tk.Label(self._inner, text="",
                                     font=(FONT_BODY, 8),
                                     fg=COLORS["ink_muted"],
                                     bg=COLORS["bg"], anchor="w")
        self._status_lbl.pack(fill="x", padx=20, pady=(0, 16))

    # ==================================================================
    # Periodic refresh
    # ==================================================================
    def _schedule_refresh(self):
        self._refresh_fast = True   # fast retries until first successful score

        def tick():
            try:
                self._refresh_risk_score()
            except Exception as e:
                # NEVER let the tick loop die — show the error and keep polling
                self._show_status(f"Risk score error: {e}")
            # Fast retry (2 s) while waiting for data, normal (7 s) once we have
            # a valid score
            delay = 2000 if self._refresh_fast else REFRESH_INTERVAL_MS
            self.after(delay, tick)

        self.after(1500, tick)  # first run after 1.5 s

    # ==================================================================
    # Risk score computation (live, from registry + DB)
    # ==================================================================
    def _refresh_risk_score(self):
        """Compute and display the current deterioration risk score.

        Collects recent PPG snapshots from the registry, queries recent
        readings and ppg_features from the DB, builds a small DataFrame,
        and calls the risk scorer.
        """
        # --- Collect latest PPG analysis from registry ---
        raw = self.registry.read("max30102_raw")
        ppg_available = bool(raw and raw.get("analysis") and not raw.get("error"))

        if ppg_available:
            self._ppg_snapshots.append({
                "ts": time.time(),
                "analysis": raw["analysis"],
                "source": raw.get("source", "unknown"),
            })
            # Keep last 15 minutes of snapshots
            cutoff = time.time() - 900
            self._ppg_snapshots = [
                s for s in self._ppg_snapshots if s["ts"] >= cutoff
            ]

        # --- Build DataFrame for the scorer ---
        df = self._build_live_dataframe()

        if df is None or df.empty:
            # Tell the user exactly what we're waiting for
            parts = []
            readings_count = self._count_recent_readings()
            parts.append(f"{readings_count} readings in last 15 min (need ≥3)")
            parts.append(f"{len(self._ppg_snapshots)} PPG snapshots")
            parts.append(
                f"PPG: {'✓' if ppg_available else 'waiting for max30102_raw'}"
            )
            self._show_status("Waiting for data — " + " | ".join(parts))
            self._refresh_fast = True  # keep fast polling
            return

        # --- Compute risk score ---
        result = compute_deterioration_risk(df)
        self._last_score = result
        self._refresh_fast = False  # got a valid score, slow down to normal rate

        # --- Update display ---
        score = result["score"]
        band = result["risk_band"]
        band_colors = RISK_BAND_COLORS[band]

        self._score_lbl.config(text=str(score), fg=band_colors["ink"])
        self._band_lbl.config(
            text=band.upper(),
            fg=band_colors["ink"],
            bg=band_colors["bg"],
        )

        mult = result.get("chronic_multiplier", 1.0)
        if mult != 1.0:
            self._mult_lbl.config(
                text=f"Chronic multiplier: {mult:.2f}× "
                     f"(BMI, cholesterol, or adherence risk factors)")
        else:
            self._mult_lbl.config(text="")

        # Drivers
        self._drivers_text.config(state="normal")
        self._drivers_text.delete("1.0", "end")
        drivers = result.get("drivers", [])
        if drivers:
            for d in drivers:
                self._drivers_text.insert("end", f"• {d}\n")
        else:
            self._drivers_text.insert(
                "end", "No risk signals currently detected.\n"
                       "All monitored parameters are within expected ranges.")
        self._drivers_text.config(state="disabled")

        # Component bars
        components = result.get("components", {})
        for key, widgets in self._comp_bars.items():
            val = components.get(key, 0.0)
            self._update_component_bar(widgets, val)

        # Status
        source_label = raw.get("source", "none") if raw else "none"
        self._show_status(
            f"Last scored {time.strftime('%H:%M:%S')}  |  "
            f"PPG source: {source_label}  |  "
            f"Snapshots in buffer: {len(self._ppg_snapshots)}"
        )

        # --- Persist score to DB for retrospective review ---
        self._log_risk_score(result, df, source_label)

        # --- AI Agent: auto-log clinical events when risk warrants it ---
        self._run_auto_logger(result, df)

    def _log_risk_score(self, result, df, ppg_source):
        """Write the current risk score to the risk_scores table.

        Includes a brief driver summary (top 2-3 drivers, one line each)
        and current values of key vitals so each row is self-contained
        for later correlation with clinical events.
        """
        if self.db is None:
            return
        try:
            # Build a compact driver summary (max 3 drivers, one line)
            drivers = result.get("drivers", [])
            summary_lines = drivers[:3] if drivers else ["No risk signals detected"]
            driver_summary = " | ".join(summary_lines)

            # Snapshot current vitals from the DataFrame
            news2_total = None
            spo2_current = None
            rmssd_current = None
            pi_current = None

            if df is not None and not df.empty:
                if "news2_total" in df.columns:
                    vals = df["news2_total"].dropna()
                    news2_total = int(vals.iloc[-1]) if len(vals) > 0 else None
                if "spo2" in df.columns:
                    vals = df["spo2"].dropna()
                    spo2_current = float(vals.iloc[-1]) if len(vals) > 0 else None
                if "ppg_rmssd_mean" in df.columns:
                    vals = df["ppg_rmssd_mean"].dropna()
                    rmssd_current = round(float(vals.iloc[-1]), 1) if len(vals) > 0 else None
                if "ppg_pi_mean" in df.columns:
                    vals = df["ppg_pi_mean"].dropna()
                    pi_current = round(float(vals.iloc[-1]), 2) if len(vals) > 0 else None

            self.db.insert_risk_score(
                score=result["score"],
                risk_band=result["risk_band"],
                chronic_multiplier=result.get("chronic_multiplier", 1.0),
                driver_summary=driver_summary,
                news2_total=news2_total,
                spo2_current=spo2_current,
                rmssd_current=rmssd_current,
                pi_current=pi_current,
                ppg_source=ppg_source,
                disclaimer=result.get("disclaimer", ""),
            )
        except Exception:
            pass  # never let logging failure disrupt the display

    # ==================================================================
    # AI Auto-Logger Agent
    # ==================================================================
    def _run_auto_logger(self, result, df):
        """Rule-based agent that autonomously logs clinical events.

        Monitors the deterioration risk score and its components.  When
        certain thresholds are crossed, an event is automatically written
        to ``clinical_events`` with full reasoning attached.

        Decision rules (evaluated in order — first match wins):
          1. Risk score ≥ 75 ("high")      → log immediately (confidence 0.85)
          2. Risk score ≥ 50 ("elevated") sustained 3+ consecutive readings
                                           → log (confidence 0.65)
          3. RMSSD deviation ≥ 70 AND SpO₂ trend ≥ 50 simultaneously
                                           → log (confidence 0.75, "autonomic+respiratory")
          4. NEWS2 total ≥ 5 at last reading
                                           → log (confidence 0.80)

        A cooldown (default 3 min) prevents duplicate auto-events for the
        same trigger key.  Events from different triggers can still fire
        independently.

        All auto-events carry ``recorded_by="ai_agent"`` and
        ``event_type="auto_flag"``.
        """
        if self.db is None:
            return

        score = result.get("score", 0)
        band = result.get("risk_band", "low")
        components = result.get("components", {})
        drivers = result.get("drivers", [])
        mult = result.get("chronic_multiplier", 1.0)

        # Track score history for sustained checks
        self._score_history.append((time.time(), score))
        cutoff = time.time() - 600  # keep 10 min
        self._score_history = [(t, s) for t, s in self._score_history if t >= cutoff]

        # Extract key sub-scores
        rmssd_dev = components.get("rmssd_deviation", 0)
        spo2_trend = components.get("spo2_trend", 0)
        news2_trend = components.get("news2_trend", 0)
        pi_trend = components.get("pi_trend", 0)
        rr_disagree = components.get("rr_disagreement", 0)
        quality_drop = components.get("quality_drop", 0)

        # Current NEWS2 total from latest reading
        news2_total = None
        if df is not None and not df.empty and "news2_total" in df.columns:
            vals = df["news2_total"].dropna()
            if len(vals) > 0:
                news2_total = int(vals.iloc[-1])

        # --- Rule 1: High risk band — log immediately ---
        if score >= 75 and self._auto_log_can_fire("high_band"):
            self._auto_log_event(
                trigger_key="high_band",
                label=f"High deterioration risk: {score}/100",
                confidence=0.85,
                notes=(
                    f"Risk score entered HIGH band ({band}, {score}/100) "
                    f"with chronic multiplier {mult:.2f}×.\n\n"
                    f"Driving factors:\n" +
                    "".join(f"  • {d}\n" for d in drivers) +
                    f"\nComponent scores: NEWS2 trend={news2_trend:.0f}, "
                    f"RMSSD dev={rmssd_dev:.0f}, PI trend={pi_trend:.0f}, "
                    f"SpO2 trend={spo2_trend:.0f}, RR disagree={rr_disagree:.0f}, "
                    f"Quality drop={quality_drop:.0f}"
                ),
            )
            return

        # --- Rule 2: Elevated risk sustained ---
        elevated_count = sum(1 for t, s in self._score_history if s >= 50)
        if elevated_count >= 3 and self._auto_log_can_fire("sustained_elevated"):
            self._auto_log_event(
                trigger_key="sustained_elevated",
                label=f"Sustained elevated risk: {elevated_count} readings ≥50",
                confidence=0.65,
                notes=(
                    f"Risk score has been ≥50 for {elevated_count} consecutive "
                    f"readings (current: {score}/100, band: {band}).\n\n"
                    f"Driving factors:\n" +
                    "".join(f"  • {d}\n" for d in drivers) +
                    f"\nThis sustained elevation warrants clinical attention."
                ),
            )
            return

        # --- Rule 3: RMSSD + SpO2 combined signal ---
        if rmssd_dev >= 70 and spo2_trend >= 50 and self._auto_log_can_fire("autonomic_respiratory"):
            self._auto_log_event(
                trigger_key="autonomic_respiratory",
                label="Combined autonomic stress + SpO2 decline",
                confidence=0.75,
                notes=(
                    f"Two high-weight signals firing simultaneously:\n"
                    f"  • RMSSD deviation: {rmssd_dev:.0f}/100 (autonomic stress)\n"
                    f"  • SpO₂ trend: {spo2_trend:.0f}/100 (desaturation)\n\n"
                    f"This combination may indicate early respiratory "
                    f"decompensation with sympathetic activation. "
                    f"Current risk score: {score}/100 ({band})."
                ),
            )
            return

        # --- Rule 4: NEWS2 escalation (transition-based, not continuous) ---
        # Only fires when NEWS2 crosses 7+ for the first time, or increases by
        # 2+ points since the last logged NEWS2 event.  This prevents spam for
        # patients with chronically elevated NEWS2.
        NEWS2_HIGH_THRESHOLD = 7  # "high" clinical risk per NHS bands
        if (news2_total is not None and news2_total >= NEWS2_HIGH_THRESHOLD
                and self._auto_log_can_fire("news2_high")):
            # Determine if this is a first crossing or a meaningful increase
            prev = self._last_news2_logged
            should_log = False
            escalation_note = ""

            if prev is None:
                # First time NEWS2 has crossed the high threshold
                should_log = True
                escalation_note = (
                    f"NEWS2 total has reached {news2_total} "
                    f"(threshold ≥{NEWS2_HIGH_THRESHOLD}, high clinical risk)."
                )
            elif news2_total >= prev + 2:
                # Meaningful escalation since last event
                should_log = True
                escalation_note = (
                    f"NEWS2 total increased from {prev} → {news2_total} "
                    f"(+{news2_total - prev} points since last NEWS2 event)."
                )
            elif news2_total > prev:
                # Small increase — don't log, but update the tracked level
                # so we still catch the NEXT meaningful jump
                self._last_news2_logged = news2_total

            if should_log:
                self._last_news2_logged = news2_total
                ppg_detail = (
                    "".join(f"  • {d}\n" for d in drivers)
                    if drivers else
                    "  (no additional PPG risk signals active)\n"
                )
                self._auto_log_event(
                    trigger_key="news2_high",
                    label=f"NEWS2 escalation: {news2_total}",
                    confidence=0.80,
                    notes=(
                        f"{escalation_note}\n"
                        f"Deterioration risk score: {score}/100 ({band}).\n\n"
                        f"PPG-derived signals:\n{ppg_detail}"
                    ),
                )
                return

        # Reset NEWS2 tracker when patient drops back below threshold
        if news2_total is not None and news2_total < NEWS2_HIGH_THRESHOLD:
            self._last_news2_logged = None

    # ------------------------------------------------------------------
    def _auto_log_can_fire(self, trigger_key):
        """Return True if the cooldown for *trigger_key* has elapsed."""
        last = self._auto_log_cooldown.get(trigger_key, 0)
        return (time.time() - last) >= self._AUTO_LOG_COOLDOWN_S

    # ------------------------------------------------------------------
    def _auto_log_event(self, trigger_key, label, confidence, notes):
        """Write an auto-generated clinical event and start the cooldown."""
        try:
            # Capture the risk score snapshot
            score_snapshot = self._last_score
            risk_score_val = score_snapshot.get("score") if score_snapshot else None
            risk_band_val = score_snapshot.get("risk_band") if score_snapshot else None
            drivers = score_snapshot.get("drivers", []) if score_snapshot else []
            components = score_snapshot.get("components", {}) if score_snapshot else {}
            comp_parts = [f"{k}={v:.0f}" for k, v in components.items() if v > 0]
            risk_drivers_val = (
                (" | ".join(drivers[:3]) + " || Components: " + ", ".join(comp_parts))
                if drivers or comp_parts else None
            )

            self.db.insert_clinical_event(
                timestamp=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                event_type="auto_flag",
                event_label=label,
                notes=notes,
                confidence=confidence,
                recorded_by="ai_agent",
                risk_score_at_event=risk_score_val,
                risk_band_at_event=risk_band_val,
                risk_drivers_at_event=risk_drivers_val,
            )
            self._auto_log_cooldown[trigger_key] = time.time()
            self._refresh_events_table()
        except Exception:
            pass  # never let auto-logging disrupt the main loop

    # ==================================================================
    # Helpers
    # ==================================================================
    def _count_recent_readings(self):
        """Return how many readings exist in the last 15 minutes."""
        try:
            since = (datetime.now(timezone.utc) - timedelta(minutes=15))\
                .isoformat().replace("+00:00", "Z")
            rows = self.db.query_readings(limit=500, since=since)
            return len(rows) if rows else 0
        except Exception:
            return 0

    def _build_live_dataframe(self):
        """Assemble a minimal DataFrame for the risk scorer.

        Uses recent DB readings + in-memory PPG snapshots + latest profile
        + 24h medicine adherence.
        """
        # 1. Recent readings from DB (last 15 min)
        since = (datetime.now(timezone.utc) - timedelta(minutes=15)).isoformat().replace("+00:00", "Z")
        readings = self.db.query_readings(limit=500, since=since)
        if not readings or len(readings) < 3:
            return None

        df = pd.DataFrame(readings)
        df["ts"] = pd.to_datetime(df["timestamp"], utc=True)
        df = df.sort_values("ts").reset_index(drop=True)

        # 2. PPG snapshots → build ppg columns
        ppg_rows = []
        for snap in self._ppg_snapshots:
            a = snap["analysis"]
            hrv = a.get("hrv", {}) or {}
            pi = a.get("pi", {}) or {}
            morph = a.get("morphology", {}) or {}
            qual = a.get("signal_quality", {}) or {}
            resp = a.get("resp_rr", {}) or {}

            row = {
                "timestamp": datetime.fromtimestamp(snap["ts"], tz=timezone.utc).isoformat().replace("+00:00", "Z"),
                "rmssd_mean": hrv.get("rmssd_ms"),
                "sdnn_mean": hrv.get("sdnn_ms"),
                "pnn50_mean": hrv.get("pnn50"),
                "pi_mean": pi.get("value"),
                "pi_trend": pi.get("trend"),
                "hr_ppg_mean": a.get("hr"),
                "upstroke_ms_mean": morph.get("upstroke_ms"),
                "upstroke_slope_mean": morph.get("upstroke_slope"),
                "notch_ratio_mean": morph.get("notch_ratio"),
                "quality_mean": qual.get("score"),
                "motion_artifact_pct": 1.0 if qual.get("motion_artifact") else 0.0,
                "amplitude_cv_mean": qual.get("amplitude_cv"),
                "ppg_rr_mean": resp.get("rr_estimate"),
                "source": snap.get("source", "unknown"),
            }
            ppg_rows.append(row)

        if ppg_rows:
            ppg_df = pd.DataFrame(ppg_rows)
            ppg_df["ts_ppg"] = pd.to_datetime(ppg_df["timestamp"], utc=True)
            ppg_df = ppg_df.sort_values("ts_ppg")
            df = pd.merge_asof(
                df,
                ppg_df.add_prefix("ppg_"),
                left_on="ts",
                right_on="ppg_ts_ppg",
                direction="backward",
                tolerance=pd.Timedelta("60s"),
            )
        else:
            for col in ["ppg_rmssd_mean", "ppg_sdnn_mean", "ppg_pnn50_mean",
                        "ppg_pi_mean", "ppg_pi_trend", "ppg_hr_ppg_mean",
                        "ppg_upstroke_ms_mean", "ppg_upstroke_slope_mean",
                        "ppg_notch_ratio_mean", "ppg_quality_mean",
                        "ppg_motion_artifact_pct", "ppg_amplitude_cv_mean",
                        "ppg_ppg_rr_mean", "ppg_source"]:
                df[col] = None

        # 3. Patient profile
        profile = self.db.get_latest_patient_profile()
        if profile:
            for key, val in profile.items():
                df[f"profile_{key}"] = val
        else:
            for col in ("age", "sex", "bmi", "smoking_status",
                         "total_cholesterol", "hdl_cholesterol",
                         "ldl_cholesterol", "triglycerides",
                         "fasting_glucose", "hba1c",
                         "exercise_days_per_week", "alcohol_consumption",
                         "medical_conditions"):
                df[f"profile_{col}"] = None

        # 4. 24h medicine adherence
        now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        df["adherence_24h_pct"] = _compute_24h_adherence(self.db, now_iso)

        return df

    def _update_component_bar(self, widgets, value):
        """Draw a horizontal bar for one component sub-score."""
        canvas = widgets["canvas"]
        label = widgets["label"]
        bar_width = canvas.winfo_width()
        if bar_width < 10:
            bar_width = 300

        canvas.delete("all")

        if value <= 0:
            canvas.create_rectangle(0, 0, bar_width, 16,
                                     fill=COLORS["border"], width=0)
        else:
            fill_width = int(bar_width * value / 100)
            if value >= 70:
                color = COLORS["score3_ink"]
            elif value >= 40:
                color = COLORS["score2_ink"]
            elif value >= 15:
                color = COLORS["score1_ink"]
            else:
                color = COLORS["score0_ink"]
            canvas.create_rectangle(0, 0, fill_width, 16,
                                     fill=color, width=0)
            if fill_width < bar_width:
                canvas.create_rectangle(fill_width, 0, bar_width, 16,
                                         fill=COLORS["border"], width=0)

        label.config(text=f"{value:.0f}/100",
                     fg=COLORS["ink"] if value > 0 else COLORS["ink_muted"])

    # ==================================================================
    # Clinical event actions
    # ==================================================================
    def _save_event(self):
        """Insert a clinical event from the form."""
        if self.db is None:
            self._show_event_status("No database connected.", "error")
            return

        event_type = self._event_type_var.get().strip()
        event_label = self._event_label_var.get().strip()
        ts_raw = self._event_ts_var.get().strip()
        notes = self._event_notes.get("1.0", "end-1c").strip()
        recorded_by = self._recorded_by_var.get().strip()
        conf_label = self._conf_var.get()
        confidence = CONFIDENCE_LEVELS.get(conf_label, 1.0)

        if not event_type:
            self._show_event_status("Event type is required.", "error")
            return

        # Parse timestamp
        try:
            ts = datetime.fromisoformat(ts_raw)
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
            timestamp_iso = ts.isoformat().replace("+00:00", "Z")
        except (ValueError, TypeError):
            self._show_event_status("Invalid timestamp format. Use YYYY-MM-DDTHH:MM.", "error")
            return

        # --- Auto-capture current risk score snapshot ---
        risk_score_val = None
        risk_band_val = None
        risk_drivers_val = None
        if self._last_score:
            risk_score_val = self._last_score.get("score")
            risk_band_val = self._last_score.get("risk_band")
            drivers = self._last_score.get("drivers", [])
            components = self._last_score.get("components", {})
            if drivers or components:
                # Compact summary: top drivers + component scores
                parts = []
                if drivers:
                    parts.append(" | ".join(drivers[:3]))
                # Add component breakdown
                comp_parts = []
                for k, v in components.items():
                    if v > 0:
                        comp_parts.append(f"{k}={v:.0f}")
                if comp_parts:
                    parts.append("Components: " + ", ".join(comp_parts))
                risk_drivers_val = " || ".join(parts) if parts else None

        try:
            row_id = self.db.insert_clinical_event(
                timestamp=timestamp_iso,
                event_type=event_type,
                event_label=event_label or None,
                notes=notes or None,
                confidence=confidence,
                recorded_by=recorded_by or None,
                risk_score_at_event=risk_score_val,
                risk_band_at_event=risk_band_val,
                risk_drivers_at_event=risk_drivers_val,
            )
            self._show_event_status(f"✓ Event saved (record #{row_id}).", "ok")
            self._clear_event_form()
            self._refresh_events_table()
        except Exception as e:
            self._show_event_status(f"Save failed: {e}", "error")

    def _clear_event_form(self):
        self._event_type_var.set(EVENT_TYPES[0])
        self._event_label_var.set("")
        self._event_ts_var.set(datetime.now().strftime("%Y-%m-%dT%H:%M"))
        self._conf_var.set(CONFIDENCE_LABELS[-1])
        self._event_notes.delete("1.0", "end")
        self._recorded_by_var.set("")

    def _refresh_events_table(self):
        for item in self._events_tree.get_children():
            self._events_tree.delete(item)

        if self.db is None:
            return

        rows = self.db.query_clinical_events(limit=50)
        for i, r in enumerate(rows):
            rid = r.get("id", "?")
            ts = r.get("timestamp", "-")
            # Compact timestamp display: "07-23 14:30"
            if len(ts) >= 16:
                ts = ts[5:16].replace("T", " ")  # "MM-DD HH:MM"
            etype = r.get("event_type", "-")
            label = (r.get("event_label") or "-")[:20]
            recorded = (r.get("recorded_by") or "-")[:14]
            conf = r.get("confidence", 1.0)
            conf_str = f"{conf:.0%}" if conf is not None else "-"
            # Show full notes — let the horizontal scrollbar handle long text
            note = r.get("notes") or "-"
            tag = "even" if i % 2 == 0 else "odd"
            self._events_tree.insert("", "end", iid=str(rid),
                                     values=(rid, ts, etype, label, recorded,
                                             conf_str, note, "✕ Del"),
                                     tags=(tag,))

    def _on_event_table_click(self, event):
        """Detect clicks on the Delete column."""
        region = self._events_tree.identify_region(event.x, event.y)
        if region != "cell":
            return
        column = self._events_tree.identify_column(event.x)
        if column == "#8":  # Delete column (1-indexed, now 8th column)
            item = self._events_tree.identify_row(event.y)
            if item:
                try:
                    self.db.delete_clinical_event(int(item))
                    self._refresh_events_table()
                except Exception:
                    pass

    def _on_event_double_click(self, event):
        """Double-click a row to view full event details in a popup."""
        # Ignore double-clicks on the header row or empty space
        region = self._events_tree.identify_region(event.x, event.y)
        if region != "cell":
            return

        sel = self._events_tree.selection()
        if not sel:
            return

        event_id_str = sel[0]
        try:
            event_id = int(event_id_str)
        except (ValueError, TypeError):
            return

        # Show the popup using the treeview values directly (always available)
        values = self._events_tree.item(event_id_str, "values")
        if not values:
            return

        # values = (id, timestamp, type, label, recorded_by, confidence, notes, "✕ Del")
        # We have the display values but need the full DB row for risk score data
        row = None
        if self.db is not None:
            try:
                rows = self.db.query_clinical_events(limit=500)
                for r in rows:
                    if r.get("id") == event_id:
                        row = r
                        break
            except Exception:
                pass

        self._show_event_detail_popup(values, row, event_id)

    def _show_event_detail_popup(self, tree_values, db_row, event_id):
        """Show a modal popup with all fields of a clinical event.

        Uses *tree_values* from the Treeview for the display fields (always
        available) and *db_row* for the risk score snapshot (may be None).
        """
        popup = tk.Toplevel(self.winfo_toplevel())
        popup.title(f"Clinical Event #{event_id}")
        popup.geometry("500x460")
        popup.configure(bg=COLORS["bg"])

        # ---- Build content as plain text ----
        # Tree values: (id, timestamp, type, label, recorded_by, confidence, notes, "✕ Del")
        ts_disp     = str(tree_values[1]) if len(tree_values) > 1 else "-"
        etype       = str(tree_values[2]) if len(tree_values) > 2 else "-"
        label       = str(tree_values[3]) if len(tree_values) > 3 else "-"
        recorded_by = str(tree_values[4]) if len(tree_values) > 4 else "-"
        confidence  = str(tree_values[5]) if len(tree_values) > 5 else "-"
        notes_disp  = str(tree_values[6]) if len(tree_values) > 6 else "-"

        output_lines = [
            f"Event #{event_id}  —  {etype}",
            "",
            f"Label:        {label}",
            f"Timestamp:    {ts_disp}",
            f"Recorded By:  {recorded_by}",
            f"Confidence:   {confidence}",
            "",
        ]

        # Add risk score snapshot from DB row if available
        if db_row is not None:
            risk_score = db_row.get("risk_score_at_event")
            risk_band  = db_row.get("risk_band_at_event")
            risk_drv   = db_row.get("risk_drivers_at_event")

            if risk_score is not None:
                output_lines.append("─── Risk Score at Time of Event ───")
                output_lines.append(f"Score:        {risk_score}/100")
                output_lines.append(f"Risk Band:    {risk_band or '-'}")
                output_lines.append("")
                if risk_drv:
                    output_lines.append("Drivers & Components:")
                    parts = risk_drv.split(" || ")
                    for part in parts:
                        if part.startswith("Components:"):
                            output_lines.append("  " + part)
                        else:
                            for d in part.split(" | "):
                                output_lines.append(f"  • {d}")
                    output_lines.append("")
            else:
                output_lines.append("─── Risk Score at Time of Event ───")
                output_lines.append("(not available for this event)")
                output_lines.append("")

        output_lines.append("─── Notes ───")
        # Prefer full notes from DB row, fall back to tree display
        full_notes = db_row.get("notes") if db_row else None
        output_lines.append(full_notes if full_notes else notes_disp)

        full_text = "\n".join(output_lines)

        # ---- Build the popup UI ----
        # Scrollable text widget for the content
        text_frame = tk.Frame(popup, bg=COLORS["bg"])
        text_frame.pack(fill="both", expand=True, padx=10, pady=(10, 4))

        text = tk.Text(text_frame, font=(FONT_BODY, 10),
                       bg=COLORS["surface"], fg=COLORS["ink"],
                       relief="flat", wrap="word",
                       padx=12, pady=12,
                       borderwidth=1,
                       highlightthickness=1,
                       highlightbackground=COLORS["border"])
        text.pack(fill="both", expand=True)

        vsb = ttk.Scrollbar(text_frame, orient="vertical", command=text.yview)
        text.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y")

        # Style tags
        text.tag_configure("title", font=(FONT_DISPLAY, 13, "bold"),
                           foreground=COLORS["primary"])
        text.tag_configure("section", font=(FONT_MONO, 9, "bold"),
                           foreground=COLORS["ink_muted"])
        text.tag_configure("driver", foreground=COLORS["ink"],
                           font=(FONT_BODY, 9))

        text.insert("end", full_text)

        # Tag the title line
        text.tag_add("title", "1.0", "1.end")

        # Tag section headers
        for lineno, line in enumerate(output_lines, start=1):
            if line.startswith("───"):
                text.tag_add("section", f"{lineno}.0", f"{lineno}.end")
            elif line.startswith("  •"):
                text.tag_add("driver", f"{lineno}.0", f"{lineno}.end")

        text.config(state="disabled")

        # Close button
        btn_frame = tk.Frame(popup, bg=COLORS["bg"])
        btn_frame.pack(fill="x", padx=10, pady=(4, 10))
        FlatButton(btn_frame, "Close", command=popup.destroy,
                   kind="secondary").pack()

    # ==================================================================
    # Helpers
    # ==================================================================
    def _show_status(self, msg):
        self._status_lbl.config(text=msg)

    def _show_event_status(self, msg, kind=""):
        color_map = {
            "ok": COLORS["score0_ink"],
            "error": COLORS["score3_ink"],
        }
        self._event_status.config(
            text=msg, fg=color_map.get(kind, COLORS["ink_muted"]))
        if kind == "ok":
            self.after(4000, lambda: self._event_status.config(
                text="", fg=COLORS["ink_muted"]))
