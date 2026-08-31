"""Dashboard tab — 7 live vital cards, NEWS2 total badge, manual inputs,
configurable logging interval, and quick actions.
"""

import tkinter as tk
from tkinter import ttk
import time

from app.ui.theme import COLORS, FONT_DISPLAY, FONT_BODY, FONT_MONO, score_colors, ACVPU_INFO
from app.ui.widgets import VitalCard, News2Badge, FlatButton, make_card
from app.utils.news2_scoring import compute_all


class DashboardTab(ttk.Frame):
    """Shows all 7 vital signs plus aggregate NEWS2 score."""

    def __init__(self, parent, registry, app):
        super().__init__(parent)
        self.registry = registry
        self.app = app
        self.configure(style="Dashboard.TFrame")

        # Manual-input state (persists until user changes)
        self.manual_bp = None       # systolic mmHg
        self.manual_oxygen = "air"  # "air" or "oxygen"

        self._build_vitals_grid()
        self._build_news2_badge()
        self._build_interval_config()
        self._build_quick_actions()
        self._build_last_updated()

    # ------------------------------------------------------------------
    # Vitals grid — 7 cards, responsive
    # ------------------------------------------------------------------
    def _build_vitals_grid(self):
        outer, inner = make_card(self, "Patient Vitals")
        outer.pack(fill="x", pady=(4, 10))

        self.vital_grid = tk.Frame(inner, bg=COLORS["surface"])
        self.vital_grid.pack(fill="x")

        # 7 parameter cards
        self.cards = {}
        vitals = [
            ("hr",   "Heart Rate",     "BPM"),
            ("spo2", "SpO₂",           "%"),
            ("rr",   "Resp. Rate",     "bpm"),
            ("temp", "Temperature",    "°C"),
            ("bp",   "Blood Pressure", "mmHg"),
            ("acvpu","ACVPU",          ""),
            ("o2",   "Air / O₂",       ""),
        ]
        for key, label, units in vitals:
            card = VitalCard(self.vital_grid, label, units, sensor_key=key)
            self.cards[key] = card

        # Cards that support manual input get an edit button
        self._add_edit_button(self.cards["bp"], "bp")
        self._add_edit_button(self.cards["acvpu"], "acvpu")
        self._add_edit_button(self.cards["o2"], "o2")

        self._layout_cards()
        self.bind("<Configure>", self._on_resize)

    def _add_edit_button(self, card, key):
        """Add a small edit button below the score badge on a card."""
        btn = tk.Button(
            card.score_frame,
            text="✎ Set" if key != "acvpu" else "✎ Assess",
            font=(FONT_BODY, 8),
            fg=COLORS["primary"], bg=COLORS["surface"],
            relief="flat", cursor="hand2", bd=0,
            activeforeground=COLORS["primary_dark"],
            activebackground=COLORS["primary_tint"],
            command=lambda k=key: self._open_manual_input(k),
        )
        btn.pack(pady=(4, 0))

    def _layout_cards(self, cols=7):
        """Arrange vital cards in a responsive grid."""
        for card in self.cards.values():
            card.grid_forget()

        width = self.winfo_width()
        if width < 500:
            cols = 2
        elif width < 650:
            cols = 3
        elif width < 850:
            cols = 4
        elif width < 1050:
            cols = 5
        elif width < 1200:
            cols = 6
        else:
            cols = 7

        for i, (key, card) in enumerate(self.cards.items()):
            row = i // cols
            col = i % cols
            card.grid(row=row, column=col, padx=3, pady=3, sticky="nsew")
            self.vital_grid.grid_columnconfigure(col, weight=1, uniform="vital")

    def _on_resize(self, event):
        self._layout_cards()

    # ------------------------------------------------------------------
    # Manual input dialogs
    # ------------------------------------------------------------------
    def _open_manual_input(self, key):
        """Open a small dialog to set a manual parameter value."""
        if key == "bp":
            self._dialog_bp()
        elif key == "acvpu":
            self.app.notebook.select(1)  # switch to ACVPU tab
        elif key == "o2":
            self._dialog_oxygen()

    def _dialog_bp(self):
        dlg = tk.Toplevel(self, bg=COLORS["bg"])
        dlg.title("Set Blood Pressure")
        dlg.geometry("320x220")
        dlg.resizable(False, False)
        dlg.transient(self)

        tk.Label(dlg, text="Systolic Blood Pressure", font=(FONT_DISPLAY, 12, "bold"),
                 fg=COLORS["ink"], bg=COLORS["bg"]).pack(pady=(16, 8))
        tk.Label(dlg, text="Select systolic BP (mmHg):", font=(FONT_BODY, 10),
                 fg=COLORS["ink_muted"], bg=COLORS["bg"]).pack()

        # Style ttk Spinbox with larger arrows
        style = ttk.Style()
        style.configure("BigArrow.TSpinbox", arrowsize=22)

        default_val = str(self.manual_bp) if self.manual_bp else "110"
        var = tk.StringVar(value=default_val)
        spin = ttk.Spinbox(dlg, textvariable=var, from_=60, to=250, increment=1,
                           font=(FONT_BODY, 16), width=6, justify="center",
                           style="BigArrow.TSpinbox")
        spin.pack(pady=(8, 14), ipady=4)
        spin.focus_set()

        def save():
            try:
                val = int(var.get().strip())
                if 60 <= val <= 250:
                    self.manual_bp = val
                    self.registry.update("manual_bp", {
                        "value": val, "timestamp": time.time(), "error": None})
                dlg.destroy()
            except ValueError:
                pass  # ignore invalid input

        btn_row = tk.Frame(dlg, bg=COLORS["bg"])
        btn_row.pack()
        FlatButton(btn_row, "Save", command=save, kind="primary").pack(
            side="left", padx=4)
        FlatButton(btn_row, "Cancel", command=dlg.destroy, kind="ghost").pack(
            side="left", padx=4)

        spin.bind("<Return>", lambda e: save())
        dlg.bind("<Escape>", lambda e: dlg.destroy())
        dlg.grab_set()

    def _dialog_oxygen(self):
        dlg = tk.Toplevel(self, bg=COLORS["bg"])
        dlg.title("Air or Oxygen")
        dlg.geometry("320x200")
        dlg.resizable(False, False)
        dlg.transient(self)

        tk.Label(dlg, text="Breathing Support", font=(FONT_DISPLAY, 12, "bold"),
                 fg=COLORS["ink"], bg=COLORS["bg"]).pack(pady=(16, 8))
        tk.Label(dlg, text="Is the patient on room air or\nsupplemental oxygen?",
                 font=(FONT_BODY, 10), fg=COLORS["ink_muted"],
                 bg=COLORS["bg"], justify="center").pack()

        btn_row = tk.Frame(dlg, bg=COLORS["bg"])
        btn_row.pack(pady=(14, 0))

        def choose(val):
            self.manual_oxygen = val
            self.registry.update("manual_oxygen", {
                "value": val, "timestamp": time.time(), "error": None})
            dlg.destroy()

        FlatButton(btn_row, "Room Air", command=lambda: choose("air"),
                   kind="primary").pack(side="left", padx=4)
        FlatButton(btn_row, "Oxygen", command=lambda: choose("oxygen"),
                   kind="secondary").pack(side="left", padx=4)

        dlg.bind("<Escape>", lambda e: dlg.destroy())
        dlg.grab_set()

    def _open_sim_controls(self):
        """Open the Simulation Controls dialog (simulate mode only)."""
        if hasattr(self.app, 'open_simulation_controls'):
            self.app.open_simulation_controls()

    def _confirm_clear_data(self):
        """Show confirmation dialog before wiping all data."""
        dlg = tk.Toplevel(self, bg=COLORS["bg"])
        dlg.title("Clear All Data")
        dlg.geometry("380x200")
        dlg.resizable(False, False)
        dlg.transient(self)

        tk.Label(dlg, text="⚠ Clear All Data", font=(FONT_DISPLAY, 12, "bold"),
                 fg=COLORS["score3_ink"], bg=COLORS["bg"]).pack(pady=(16, 8))
        tk.Label(dlg, text="This will permanently delete all readings,\n"
                 "assessments, and sensor events from the database.",
                 font=(FONT_BODY, 10), fg=COLORS["ink_muted"],
                 bg=COLORS["bg"], justify="center").pack()
        tk.Label(dlg, text="This action cannot be undone.",
                 font=(FONT_BODY, 10, "bold"), fg=COLORS["score3_ink"],
                 bg=COLORS["bg"]).pack(pady=(4, 0))

        btn_row = tk.Frame(dlg, bg=COLORS["bg"])
        btn_row.pack(pady=(14, 0))

        FlatButton(btn_row, "Delete All", command=lambda: self._clear_all_data(dlg),
                   kind="danger").pack(side="left", padx=4)
        FlatButton(btn_row, "Cancel", command=dlg.destroy, kind="ghost").pack(
            side="left", padx=4)

        dlg.bind("<Escape>", lambda e: dlg.destroy())
        dlg.grab_set()

    def _clear_all_data(self, dialog):
        """Wipe all data from the database and refresh the history tab."""
        self.app.db.clear_all()
        dialog.destroy()
        self.app.history_tab.offset = 0
        self.app.history_tab.load_page()
        self.app.set_status("All data cleared")

    # ------------------------------------------------------------------
    # NEWS2 total badge
    # ------------------------------------------------------------------
    def _build_news2_badge(self):
        self.badge = News2Badge(self)
        self.badge.pack(fill="x", pady=(0, 10))

    # ------------------------------------------------------------------
    # Logging interval config
    # ------------------------------------------------------------------
    def _build_interval_config(self):
        outer, inner = make_card(self, "Data Logging")
        outer.pack(fill="x", pady=(0, 10))

        row = tk.Frame(inner, bg=COLORS["surface"])
        row.pack(fill="x")

        tk.Label(row, text="Store readings every:", font=(FONT_BODY, 10),
                 fg=COLORS["ink_muted"], bg=COLORS["surface"]).pack(side="left")

        self.interval_var = tk.IntVar(value=self.app.log_interval_s)
        spin = tk.Spinbox(row, from_=1, to=5, textvariable=self.interval_var,
                          width=5, font=(FONT_BODY, 11), justify="center",
                          bg=COLORS["field_bg"], relief="flat",
                          highlightthickness=1, highlightbackground=COLORS["border"],
                          highlightcolor=COLORS["primary"],
                          command=self._on_interval_changed)
        spin.pack(side="left", padx=8)

        tk.Label(row, text="seconds", font=(FONT_BODY, 10),
                 fg=COLORS["ink_muted"], bg=COLORS["surface"]).pack(side="left")

        self.interval_status = tk.Label(row, text="", font=(FONT_BODY, 8),
                                        fg=COLORS["score0_ink"], bg=COLORS["surface"])
        self.interval_status.pack(side="left", padx=12)

    def _on_interval_changed(self):
        try:
            val = self.interval_var.get()
            if 1 <= val <= 5:
                self.app.log_interval_s = val
                self.interval_status.configure(text=f"✓ Updated to {val}s")
                self.after(2000, lambda: self.interval_status.configure(text=""))
        except (tk.TclError, ValueError):
            pass

    # ------------------------------------------------------------------
    # Quick actions — more visible buttons
    # ------------------------------------------------------------------
    def _build_quick_actions(self):
        outer, inner = make_card(self, "Quick Actions")
        outer.pack(fill="x", pady=(0, 4))

        row = tk.Frame(inner, bg=COLORS["surface"])
        row.pack(fill="x")

        # Use grid for even button sizing
        row.grid_columnconfigure(0, weight=1, uniform="qa")
        row.grid_columnconfigure(1, weight=1, uniform="qa")
        row.grid_columnconfigure(2, weight=1, uniform="qa")
        row.grid_columnconfigure(3, weight=1, uniform="qa")
        row.grid_columnconfigure(4, weight=1, uniform="qa")

        FlatButton(row, "Run ACVPU Assessment",
                   command=lambda: self.app.notebook.select(1),
                   kind="primary").grid(row=0, column=0, padx=4, sticky="ew")

        FlatButton(row, "View History",
                   command=lambda: self.app.notebook.select(3),
                   kind="secondary").grid(row=0, column=1, padx=4, sticky="ew")

        FlatButton(row, "Export Data",
                   command=lambda: self.app.history_tab.export_json(),
                   kind="secondary").grid(row=0, column=2, padx=4, sticky="ew")

        FlatButton(row, "Sim Controls",
                   command=self._open_sim_controls,
                   kind="secondary").grid(row=0, column=3, padx=4, sticky="ew")

        FlatButton(row, "Clear All Data",
                   command=self._confirm_clear_data,
                   kind="danger").grid(row=0, column=4, padx=4, sticky="ew")

    # ------------------------------------------------------------------
    # Last updated
    # ------------------------------------------------------------------
    def _build_last_updated(self):
        self.updated_lbl = tk.Label(self, text="Last updated: --",
                                    font=(FONT_BODY, 8), fg=COLORS["ink_muted"],
                                    bg=COLORS["bg"], anchor="e")
        self.updated_lbl.pack(fill="x", padx=4)

    # ------------------------------------------------------------------
    # Refresh — called from main app at UI_REFRESH_MS rate
    # ------------------------------------------------------------------
    def refresh(self):
        snap = self.registry.read_all()

        bme = snap.get("bme280", {})
        mlx = snap.get("mlx90614", {})
        max3 = snap.get("max30102", {})
        acv = snap.get("acvpu", {})
        mbp = snap.get("manual_bp", {})
        mox = snap.get("manual_oxygen", {})

        hr = max3.get("heart_rate")
        spo2 = max3.get("spo2")
        rr = bme.get("respiratory_rate")
        temp_c = mlx.get("temperature_c")
        acvpu_code = acv.get("value")

        # Bluetooth Monitor values override the sensor cards when present
        bt = snap.get("bluetooth_spp", {}) or {}
        bt_hr = bt.get("heart_rate")
        bt_spo2 = bt.get("spo2")
        bt_temp = bt.get("temperature_c")
        if bt_hr is not None:
            hr = bt_hr
        if bt_spo2 is not None:
            spo2 = bt_spo2
        if bt_temp is not None:
            temp_c = bt_temp

        # Manual inputs — use stored value if registry is empty
        systolic_bp = mbp.get("value") if mbp else None
        if systolic_bp is None:
            systolic_bp = self.manual_bp

        air_o2 = mox.get("value") if mox else None
        if air_o2 is None:
            air_o2 = self.manual_oxygen

        # Compute all NEWS2 scores (7 parameters)
        scores = compute_all(rr=rr, spo2=spo2, temp_c=temp_c, hr=hr,
                             systolic_bp=systolic_bp,
                             acvpu_code=acvpu_code,
                             air_or_oxygen=air_o2)

        # --- Heart Rate ---
        self._update_vital("hr", hr, fmt="{}")
        self._update_status_score(
            "hr", scores["hr_band"] + (" • BT" if bt_hr is not None else ""),
            scores["hr_score"])

        # --- SpO2 ---
        o2_tag = "" if air_o2 == "air" else " (O₂)"
        self._update_vital("spo2", spo2, fmt="{}%")
        self._update_status_score(
            "spo2", scores["spo2_band"] + o2_tag
            + (" • BT" if bt_spo2 is not None else ""), scores["spo2_score"])

        # --- Respiratory Rate ---
        self._update_vital("rr", rr, fmt="{:.1f}")
        self._update_status_score("rr", scores["rr_band"], scores["rr_score"])

        # --- Temperature ---
        self._update_vital("temp", temp_c, fmt="{:.1f}")
        self._update_status_score(
            "temp", scores["temp_band"] + (" • BT" if bt_temp is not None else ""),
            scores["temp_score"])

        # --- Blood Pressure (manual) ---
        if systolic_bp:
            self._update_vital("bp", systolic_bp, fmt="{}")
            self._update_status_score("bp", scores["bp_band"], scores["bp_score"])
        else:
            self.cards["bp"].set_error()

        # --- ACVPU (manual / assessed) ---
        if acvpu_code:
            info = ACVPU_INFO.get(acvpu_code, {})
            s = acv.get("score", 0)
            s_ink, s_bg, _ = score_colors(s)
            self.cards["acvpu"].update(acvpu_code, info.get("label", ""),
                                       score=s, score_ink=s_ink, score_bg=s_bg)
        else:
            self.cards["acvpu"].update("--", "Not assessed")

        # --- Air / Oxygen (manual) ---
        o2_display = "Room Air" if air_o2 == "air" else "Oxygen"
        o2_ink = COLORS["score0_ink"] if air_o2 == "air" else COLORS["score2_ink"]
        self.cards["o2"].value_lbl.configure(text=o2_display,
                                               font=(FONT_DISPLAY, 15, "bold"))
        self.cards["o2"].status_lbl.configure(text="Scale " +
            ("1 (Air)" if air_o2 == "air" else "2 (O₂)"), fg=o2_ink)
        self.cards["o2"].score_lbl.configure(
            text="Affects SpO₂", fg=COLORS["ink_muted"], bg=COLORS["score0_bg"])

        # --- NEWS2 total badge ---
        details_parts = []
        for label, sc in [("RR", scores["rr_score"]), ("SpO₂", scores["spo2_score"]),
                           ("Temp", scores["temp_score"]), ("HR", scores["hr_score"]),
                           ("BP", scores["bp_score"]), ("A", scores["acvpu_score"])]:
            details_parts.append(f"{label}:{sc if sc is not None else '-'}")

        self.badge.update(scores["total"], scores["risk"],
                          details="  ".join(details_parts))

        # Last updated
        self.updated_lbl.configure(text=f"Last updated: {time.strftime('%H:%M:%S')}")

    def _update_vital(self, key, value, fmt="{}"):
        """Set the large value display on a card."""
        card = self.cards[key]
        if value is None:
            card.value_lbl.configure(text="--", fg=COLORS["ink_muted"])
            return
        card.value_lbl.configure(text=fmt.format(value), fg=COLORS["ink"])

    def _update_status_score(self, key, band, score):
        """Set the status text and score badge on a card."""
        card = self.cards[key]
        if score is not None:
            s_ink, s_bg, _ = score_colors(score)
        else:
            s_ink, s_bg = COLORS["ink_muted"], COLORS["score0_bg"]
        card.status_lbl.configure(text=band)
        card.score_lbl.configure(text=f"Score {score}" if score is not None else "Score: --",
                                 fg=s_ink, bg=s_bg)
