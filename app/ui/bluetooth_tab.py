"""Bluetooth Monitor tab — live view of the Pi-Health SPP stream.

Displays connection status, latest values (ambient/human temperature,
SpO2, heart rate) and a rolling table of recent readings received from
the Raspberry Pi's Bluetooth transmitter. Desktop-only feature — this
tab exists only when Bluetooth is enabled (frozen builds or the
--bluetooth flag).

The receiver runs in its own thread; this tab polls its thread-safe
snapshot() once per second (same after-loop pattern as
CardiovascularTab).
"""

import tkinter as tk
from tkinter import ttk

from app.config.settings import BT_CONNECT_RETRIES, BT_TAB_REFRESH_MS
from app.bluetooth.receiver import (
    STATE_CONNECTED, STATE_CONNECTING, STATE_ERROR,
)
from app.ui.theme import COLORS, FONT_BODY, FONT_DISPLAY, FONT_MONO, \
    score_colors
from app.ui.widgets import (FlatButton, VitalCard, make_card, set_placeholder,
                            tab_header)

_STATUS_SCORE = {"Low": 0, "Normal": 0, "Mild Fever": 2, "High Fever": 3}


class BluetoothMonitorTab(ttk.Frame):
    """Tab 14 — Bluetooth Monitor (Pi-Health SPP receiver)."""

    def __init__(self, parent, receiver):
        super().__init__(parent)
        self.configure(style="Dashboard.TFrame")
        self.receiver = receiver
        self._transient_msg = None

        self._build_ui()
        self._schedule_refresh()

    # ------------------------------------------------------------ layout

    def _build_ui(self):
        self._build_header()

        # --- status banner -------------------------------------------------
        banner_outer, banner_inner = make_card(self, title=None)
        banner_outer.pack(fill="x", padx=20, pady=(8, 10))
        self.banner_lbl = tk.Label(
            banner_inner, text="Disconnected", font=(FONT_DISPLAY, 13, "bold"),
            bg=COLORS["field_bg"], fg=COLORS["ink_muted"], anchor="w",
            padx=14, pady=10)
        self.banner_lbl.pack(fill="x")
        self.banner_hint_lbl = tk.Label(
            banner_inner, text="", font=(FONT_BODY, 9),
            bg=COLORS["surface"], fg=COLORS["ink_muted"], anchor="w",
            justify="left", wraplength=900, padx=14)
        self.banner_hint_lbl.pack(fill="x", pady=(6, 4))

        # --- connection controls -------------------------------------------
        ctl_outer, ctl_inner = make_card(self, title="Connection")
        ctl_outer.pack(fill="x", padx=20, pady=(0, 10))

        row = tk.Frame(ctl_inner, bg=COLORS["surface"])
        row.pack(fill="x")
        tk.Label(row, text="Pi MAC", font=(FONT_BODY, 10, "bold"),
                 bg=COLORS["surface"], fg=COLORS["ink_muted"],
                 anchor="w").pack(side="left", padx=(0, 8))
        self.mac_entry = tk.Entry(row, font=(FONT_MONO, 11), width=20,
                                  bg=COLORS["field_bg"], fg=COLORS["ink"],
                                  relief="solid", bd=1,
                                  highlightbackground=COLORS["border"])
        self.mac_entry.pack(side="left", ipady=6)
        set_placeholder(self.mac_entry, self.receiver.snapshot()["mac"])
        FlatButton(row, "Connect", kind="primary",
                   command=self._on_connect).pack(side="left", padx=(12, 0))
        FlatButton(row, "Disconnect", kind="ghost",
                   command=self._on_disconnect).pack(side="left", padx=(8, 0))
        self.last_lbl = tk.Label(row, text="Last reading: --",
                                 font=(FONT_MONO, 9),
                                 bg=COLORS["surface"], fg=COLORS["ink_muted"])
        self.last_lbl.pack(side="right")
        self.msg_lbl = tk.Label(ctl_inner, text="", font=(FONT_BODY, 9),
                                bg=COLORS["surface"], fg=COLORS["score3_ink"],
                                anchor="w")
        self.msg_lbl.pack(fill="x", pady=(8, 0))

        # --- latest value cards --------------------------------------------
        cards_row = tk.Frame(self, bg=COLORS["bg"])
        cards_row.pack(fill="x", padx=20, pady=(0, 10))
        for i in range(4):
            cards_row.grid_columnconfigure(i, weight=1, uniform="btcards")
        self.card_ambient = VitalCard(cards_row, "Ambient Temp", units="°C")
        self.card_ambient.grid(row=0, column=0, sticky="ew", padx=(0, 6))
        self.card_human = VitalCard(cards_row, "Human Temp", units="°C")
        self.card_human.grid(row=0, column=1, sticky="ew", padx=3)
        self.card_spo2 = VitalCard(cards_row, "SpO₂", units="%")
        self.card_spo2.grid(row=0, column=2, sticky="ew", padx=3)
        self.card_hr = VitalCard(cards_row, "Heart Rate", units="bpm")
        self.card_hr.grid(row=0, column=3, sticky="ew", padx=(6, 0))
        for card in (self.card_ambient, self.card_human,
                     self.card_spo2, self.card_hr):
            card.score_frame.pack_forget()  # NEWS2 sub-score not applicable

        # --- recent readings table -----------------------------------------
        tbl_outer, tbl_inner = make_card(self, title="Recent readings")
        tbl_outer.pack(fill="both", expand=True, padx=20, pady=(0, 12))
        columns = ("time", "ambient_c", "human_c", "human_f",
                   "status", "spo2", "hr")
        headings = {"time": ("Time", 90), "ambient_c": ("Ambient °C", 90),
                    "human_c": ("Human °C", 90), "human_f": ("Human °F", 90),
                    "status": ("Status", 110), "spo2": ("SpO₂ %", 80),
                    "hr": ("HR bpm", 80)}
        tree_frame = tk.Frame(tbl_inner, bg=COLORS["surface"])
        tree_frame.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(tree_frame, columns=columns,
                                 show="headings", height=12)
        for col in columns:
            label, width = headings[col]
            self.tree.heading(col, text=label)
            self.tree.column(col, anchor="center", minwidth=width,
                             width=width, stretch=(col == "time"))
        vsb = ttk.Scrollbar(tree_frame, orient="vertical",
                            command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        tree_frame.grid_columnconfigure(0, weight=1)
        tree_frame.grid_rowconfigure(0, weight=1)
        # Row colours by temperature status
        self.tree.tag_configure("bt_normal", foreground=COLORS["score0_ink"])
        self.tree.tag_configure("bt_mild", foreground=COLORS["score2_ink"])
        self.tree.tag_configure("bt_high", foreground=COLORS["score3_ink"])
        self.tree.tag_configure("bt_na", foreground=COLORS["ink_muted"])

    def _build_header(self):
        tab_header(self, "BLUETOOTH", "Pi-Health SPP Monitor")

    # ------------------------------------------------------------ actions

    def _on_connect(self):
        text = self.mac_entry.get().strip()
        snap = self.receiver.snapshot()
        if text and text != snap["mac"]:
            if not self.receiver.set_mac(text):
                self._transient_msg = ("Invalid MAC format — use "
                                       "AA:BB:CC:DD:EE:FF")
                self.msg_lbl.configure(text=self._transient_msg)
                return
        self._transient_msg = None
        self.msg_lbl.configure(text="")
        self.receiver.request_reconnect()

    def _on_disconnect(self):
        self.receiver.set_paused(True)

    # ------------------------------------------------------------ refresh

    def _schedule_refresh(self):
        self.after(500, self._tick)

    def _tick(self):
        try:
            self.refresh()
        except Exception:
            pass
        try:
            self.after(BT_TAB_REFRESH_MS, self._tick)
        except tk.TclError:
            pass  # window destroyed

    def refresh(self):
        snap = self.receiver.snapshot()
        state = snap["state"]

        # --- banner --------------------------------------------------------
        if state == STATE_CONNECTED:
            text = f"Connected via {snap['transport'] or 'Bluetooth'} — " \
                   "receiving data"
            bg, fg = COLORS["score0_bg"], COLORS["score0_ink"]
        elif state == STATE_CONNECTING:
            text = (f"Connecting… (attempt {snap['attempt']}/"
                    f"{BT_CONNECT_RETRIES})")
            bg, fg = COLORS["score1_bg"], COLORS["score1_ink"]
        elif state == STATE_ERROR:
            text = (f"Connection failed after {BT_CONNECT_RETRIES} attempts"
                    + (f" — {snap['last_error']}" if snap["last_error"]
                       else ""))
            bg, fg = COLORS["score3_bg"], COLORS["score3_ink"]
        else:
            text = "Disconnected"
            bg, fg = COLORS["field_bg"], COLORS["ink_muted"]
        self.banner_lbl.configure(text=text, bg=bg, fg=fg)
        hint = snap["hint"] or ""
        if state == STATE_CONNECTED:
            hint = ""
        if self._transient_msg:
            hint = self._transient_msg
            self._transient_msg = None
        self.banner_hint_lbl.configure(
            text=hint, bg=COLORS["surface"])

        # --- value cards ----------------------------------------------------
        payload = snap["payload"]
        if state == STATE_CONNECTED and payload:
            self._update_card(self.card_ambient, payload, "ambient_c",
                              fmt="{:.1f}", status="Pi MLX90614")
            human_status = payload.get("status") or "—"
            human_extra = (f"{payload['human_f']:.1f}°F"
                           if payload.get("human_f") is not None else "")
            status_line = human_status + (f" • {human_extra}"
                                          if human_extra else "")
            ink, _, _ = score_colors(
                _STATUS_SCORE.get(human_status, 0))
            self._update_card(self.card_human, payload, "human_c",
                              fmt="{:.1f}", status=status_line,
                              status_ink=ink)
            self._update_card(self.card_spo2, payload, "spo2",
                              fmt="{}", status="SpO₂ stream",
                              none_status="No finger on sensor")
            self._update_card(self.card_hr, payload, "hr",
                              fmt="{}", status="Beats/min",
                              none_status="No finger on sensor")
        else:
            for card in (self.card_ambient, self.card_human,
                         self.card_spo2, self.card_hr):
                card.set_error()

        # --- last reading + table -------------------------------------------
        if payload and payload.get("time"):
            self.last_lbl.configure(
                text=f"Last reading: {payload['time']}")

        history = snap["history"]
        self.tree.delete(*self.tree.get_children())
        for row in history:  # insert(0) → newest ends up at the top
            tag = "bt_na"
            status = row.get("status")
            if status == "High Fever":
                tag = "bt_high"
            elif status == "Mild Fever":
                tag = "bt_mild"
            elif status in ("Low", "Normal"):
                tag = "bt_normal"
            self.tree.insert("", 0, values=(
                row.get("time") or "--",
                f"{row['ambient_c']:.1f}" if row.get("ambient_c") is not None else "--",
                f"{row['human_c']:.1f}" if row.get("human_c") is not None else "--",
                f"{row['human_f']:.1f}" if row.get("human_f") is not None else "--",
                row.get("status") or "--",
                f"{row['spo2']}%" if row.get("spo2") is not None else "--",
                row.get("hr") if row.get("hr") is not None else "--",
            ), tags=(tag,))

    @staticmethod
    def _update_card(card, payload, key, fmt, status="",
                     none_status="Not received", status_ink=None):
        value = payload.get(key)
        if value is None:
            card.update("--", status=none_status)
        else:
            card.update(fmt.format(value), status=status,
                        status_ink=status_ink)
