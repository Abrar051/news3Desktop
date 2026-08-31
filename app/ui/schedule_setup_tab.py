"""Schedule Setup tab — configure default daily meal and medicine times.

This is the *reference schedule* that the food/medicine tracking tabs and the
future reminder agent check against.  The user sets their normal meal times
(breakfast, lunch, dinner, snacks) and recurring medicine schedules here.

Data is persisted as JSON in the ``settings`` table so it survives restarts:
    • ``meal_schedule`` — {"breakfast": "08:00", "lunch": "12:30", ...}
    • ``medicine_schedule`` — [{"name": "...", "dosage": "...", "times": [...]}, ...]
"""

import tkinter as tk
from tkinter import ttk
import json
import threading
import time

from app.ui.theme import COLORS, FONT_BODY, FONT_MONO, FONT_DISPLAY
from app.ui.widgets import (FlatButton, make_card, ScrollableTab, tab_header)


SETTING_KEY_MEALS = "meal_schedule"
SETTING_KEY_MEDS = "medicine_schedule"

# Sensible defaults for a first-time user
DEFAULT_MEAL_SCHEDULE = {
    "breakfast": "08:00",
    "lunch": "12:30",
    "dinner": "18:00",
    "snacks": [],
}

DEFAULT_MEDICINE_SCHEDULE = []


class ScheduleSetupTab(ScrollableTab):
    """Notebook tab for configuring the patient's daily meal and medicine times."""

    def __init__(self, parent, db, app=None):
        super().__init__(parent)
        self.db = db
        self.app = app  # News2App reference for tunnel control (None = unavailable)

        # Runtime state
        self._snack_vars = []       # list of tk.StringVar for snack times
        self._medicine_rows = []    # list of dicts: {name_var, dosage_var, time_vars: [...]}

        self._build_header()
        self._build_meal_section()
        self._build_medicine_section()
        self._build_meal_summary_table()
        self._build_medicine_summary_table()
        if self.app is not None:
            self._build_tunnel_section()
        self._build_status()

        # Load saved schedule (or defaults)
        self._load_schedule()

        # Start tunnel panel polling if app is available
        if self.app is not None:
            self.after(500, self._refresh_tunnel_panel)

    # ==================================================================
    # Scroll area
    # ==================================================================
    # ==================================================================
    # Header
    # ==================================================================
    def _build_header(self):
        tab_header(self.body, 'SCHEDULE SETUP', 'Daily Meal & Medicine Times',
                   desc='Set your regular meal times and recurring medicine schedule.  The tracking tabs and reminder agent use this as the reference to compare actual intake against planned times.')
    # ==================================================================
    # Section 1 — Meal Times
    # ==================================================================
    def _build_meal_section(self):
        outer, inner = make_card(self._inner, "Meal Schedule")
        outer.pack(fill="x", padx=20, pady=(0, 10))

        desc = tk.Label(inner,
            text="Set your usual meal times.  These are used as the default "
                 "scheduled times when logging meals in the Food Tracking tab.",
            font=(FONT_BODY, 8), fg=COLORS["ink_muted"],
            bg=COLORS["surface"], anchor="w", justify="left")
        desc.pack(fill="x", pady=(0, 10))

        # Fixed meals grid
        grid = tk.Frame(inner, bg=COLORS["surface"])
        grid.pack(fill="x")

        self._breakfast_var = self._make_time_field(grid, "Breakfast", 0)
        self._lunch_var = self._make_time_field(grid, "Lunch", 1)
        self._dinner_var = self._make_time_field(grid, "Dinner", 2)

        # Snacks — dynamic list
        snacks_header = tk.Frame(inner, bg=COLORS["surface"])
        snacks_header.pack(fill="x", pady=(14, 4))

        tk.Label(snacks_header, text="Snacks",
                 font=(FONT_MONO, 9, "bold"), fg=COLORS["ink_muted"],
                 bg=COLORS["surface"]).pack(side="left")
        FlatButton(snacks_header, "+ Add Snack Time",
                   command=self._add_snack_row, kind="ghost").pack(side="left", padx=12)

        self._snacks_container = tk.Frame(inner, bg=COLORS["surface"])
        self._snacks_container.pack(fill="x")

    def _make_time_field(self, parent, label, row):
        """Create a labelled HH:MM time entry in a grid row."""
        frame = tk.Frame(parent, bg=COLORS["surface"])
        frame.grid(row=row, column=0, sticky="w", pady=3)

        tk.Label(frame, text=label,
                 font=(FONT_MONO, 9, "bold"), fg=COLORS["ink"],
                 bg=COLORS["surface"], width=12, anchor="w").pack(side="left")

        var = tk.StringVar(value="")
        entry = tk.Entry(frame, textvariable=var, width=7,
                         font=(FONT_BODY, 13),
                         bg=COLORS["field_bg"], fg=COLORS["ink"],
                         relief="flat", highlightthickness=1,
                         highlightbackground=COLORS["border"],
                         highlightcolor=COLORS["primary"],
                         justify="center")
        entry.pack(side="left", padx=(8, 0))

        tk.Label(frame, text="HH:MM",
                 font=(FONT_BODY, 8), fg=COLORS["ink_muted"],
                 bg=COLORS["surface"]).pack(side="left", padx=(6, 0))

        return var

    def _add_snack_row(self, initial_value=""):
        """Add a new snack time entry row."""
        row_idx = len(self._snack_vars)
        row = tk.Frame(self._snacks_container, bg=COLORS["surface"])
        row.pack(fill="x", pady=2)

        tk.Label(row, text=f"Snack {row_idx + 1}",
                 font=(FONT_MONO, 9), fg=COLORS["ink_muted"],
                 bg=COLORS["surface"], width=12, anchor="w").pack(side="left")

        var = tk.StringVar(value=initial_value)
        entry = tk.Entry(row, textvariable=var, width=7,
                         font=(FONT_BODY, 13),
                         bg=COLORS["field_bg"], fg=COLORS["ink"],
                         relief="flat", highlightthickness=1,
                         highlightbackground=COLORS["border"],
                         highlightcolor=COLORS["primary"],
                         justify="center")
        entry.pack(side="left", padx=(8, 0))

        tk.Label(row, text="HH:MM",
                 font=(FONT_BODY, 8), fg=COLORS["ink_muted"],
                 bg=COLORS["surface"]).pack(side="left", padx=(6, 0))

        # Remove button
        def remove():
            row.destroy()
            self._snack_vars.remove(var)
            self._renumber_snacks()

        btn = tk.Label(row, text="✕", font=(FONT_BODY, 12, "bold"),
                       fg=COLORS["score3_ink"], bg=COLORS["surface"],
                       cursor="hand2")
        btn.pack(side="left", padx=(12, 0))
        btn.bind("<Button-1>", lambda e: remove())

        self._snack_vars.append(var)

    def _renumber_snacks(self):
        """Update snack row labels after a removal."""
        for i, child in enumerate(self._snacks_container.winfo_children()):
            labels = [c for c in child.winfo_children()
                     if isinstance(c, tk.Label) and c.cget("text") != "HH:MM"
                     and c.cget("text") != "✕"]
            if labels:
                labels[0].config(text=f"Snack {i + 1}")

    # ==================================================================
    # Section 2 — Medicine Schedule
    # ==================================================================
    def _build_medicine_section(self):
        outer, inner = make_card(self._inner, "Medicine Schedule")
        outer.pack(fill="x", padx=20, pady=(0, 10))

        desc = tk.Label(inner,
            text="Define each medicine you take regularly, with its dosage and "
                 "daily times.  The Medicine Tracking tab will use these as "
                 "defaults, and the reminder agent will check adherence.",
            font=(FONT_BODY, 8), fg=COLORS["ink_muted"],
            bg=COLORS["surface"], anchor="w", justify="left")
        desc.pack(fill="x", pady=(0, 10))

        # Container for medicine cards
        self._meds_container = tk.Frame(inner, bg=COLORS["surface"])
        self._meds_container.pack(fill="x")

        # Add medicine button
        add_frame = tk.Frame(inner, bg=COLORS["surface"])
        add_frame.pack(fill="x", pady=(10, 0))
        FlatButton(add_frame, "+ Add Medicine",
                   command=self._add_medicine_row, kind="secondary").pack(side="left")

    def _add_medicine_row(self, name="", dosage="", times=None):
        """Add a medicine card with name, dosage, and time slots."""
        if times is None:
            times = []

        # Card frame with subtle border
        card = tk.Frame(self._meds_container, bg=COLORS["surface"],
                        highlightthickness=1,
                        highlightbackground=COLORS["border"])
        card.pack(fill="x", pady=3)

        body = tk.Frame(card, bg=COLORS["surface"])
        body.pack(fill="x", padx=12, pady=10)

        # Row 1 — Medicine name + Dosage + Remove button
        top_row = tk.Frame(body, bg=COLORS["surface"])
        top_row.pack(fill="x")

        tk.Label(top_row, text="Name",
                 font=(FONT_MONO, 8, "bold"), fg=COLORS["ink_muted"],
                 bg=COLORS["surface"]).pack(side="left")
        name_var = tk.StringVar(value=name)
        name_entry = tk.Entry(top_row, textvariable=name_var, width=18,
                              font=(FONT_BODY, 12),
                              bg=COLORS["field_bg"], fg=COLORS["ink"],
                              relief="flat", highlightthickness=1,
                              highlightbackground=COLORS["border"],
                              highlightcolor=COLORS["primary"])
        name_entry.pack(side="left", padx=(4, 16))

        tk.Label(top_row, text="Dosage",
                 font=(FONT_MONO, 8, "bold"), fg=COLORS["ink_muted"],
                 bg=COLORS["surface"]).pack(side="left")
        dosage_var = tk.StringVar(value=dosage)
        dosage_entry = tk.Entry(top_row, textvariable=dosage_var, width=12,
                                font=(FONT_BODY, 12),
                                bg=COLORS["field_bg"], fg=COLORS["ink"],
                                relief="flat", highlightthickness=1,
                                highlightbackground=COLORS["border"],
                                highlightcolor=COLORS["primary"])
        dosage_entry.pack(side="left", padx=(4, 0))

        # Remove button
        def remove_med():
            card.destroy()
            self._medicine_rows = [
                m for m in self._medicine_rows
                if m["name_var"] is not name_var
            ]

        rm_btn = tk.Label(top_row, text="✕ Remove",
                          font=(FONT_BODY, 9, "bold"),
                          fg=COLORS["score3_ink"], bg=COLORS["surface"],
                          cursor="hand2")
        rm_btn.pack(side="right")
        rm_btn.bind("<Button-1>", lambda e: remove_med())

        # Row 2 — Times
        times_row = tk.Frame(body, bg=COLORS["surface"])
        times_row.pack(fill="x", pady=(8, 0))

        tk.Label(times_row, text="Times",
                 font=(FONT_MONO, 8, "bold"), fg=COLORS["ink_muted"],
                 bg=COLORS["surface"]).pack(side="left")

        times_container = tk.Frame(times_row, bg=COLORS["surface"])
        times_container.pack(side="left", padx=(4, 0))

        time_vars = []

        def add_time_slot(initial=""):
            slot_frame = tk.Frame(times_container, bg=COLORS["surface"])
            slot_frame.pack(side="left", padx=(0, 6), pady=2)

            tv = tk.StringVar(value=initial)
            time_vars.append(tv)
            te = tk.Entry(slot_frame, textvariable=tv, width=7,
                          font=(FONT_BODY, 12),
                          bg=COLORS["field_bg"], fg=COLORS["ink"],
                          relief="flat", highlightthickness=1,
                          highlightbackground=COLORS["border"],
                          highlightcolor=COLORS["primary"],
                          justify="center")
            te.pack(side="left")

            tk.Label(slot_frame, text="HH:MM",
                     font=(FONT_BODY, 7), fg=COLORS["ink_muted"],
                     bg=COLORS["surface"]).pack(side="left", padx=(3, 0))

            def remove_slot():
                slot_frame.destroy()
                time_vars.remove(tv)

            x_btn = tk.Label(slot_frame, text="✕",
                             font=(FONT_BODY, 9, "bold"),
                             fg=COLORS["score3_ink"],
                             bg=COLORS["surface"], cursor="hand2")
            x_btn.pack(side="left", padx=(4, 0))
            x_btn.bind("<Button-1>", lambda e: remove_slot())

        # Add initial time slots
        for t in times:
            add_time_slot(t)

        # "+" button to add more times
        def add_click():
            add_time_slot()

        plus_btn = tk.Label(times_container, text="+",
                            font=(FONT_BODY, 14, "bold"),
                            fg=COLORS["primary"], bg=COLORS["surface"],
                            cursor="hand2")
        plus_btn.pack(side="left", padx=(4, 0))
        plus_btn.bind("<Button-1>", lambda e: add_click())

        self._medicine_rows.append({
            "name_var": name_var,
            "dosage_var": dosage_var,
            "time_vars": time_vars,
        })

    # ==================================================================
    # Meal Summary Table
    # ==================================================================
    def _build_meal_summary_table(self):
        outer, inner = make_card(self._inner, "Current Meal Schedule")
        outer.pack(fill="x", padx=20, pady=(0, 10))

        columns = ("meal", "time", "edit")
        self._meal_tree = ttk.Treeview(inner, columns=columns,
                                       show="headings", height=4)

        self._meal_tree.heading("meal", text="Meal")
        self._meal_tree.column("meal", width=120, anchor="w")
        self._meal_tree.heading("time", text="Scheduled Time")
        self._meal_tree.column("time", width=140, anchor="center")
        self._meal_tree.heading("edit", text="")
        self._meal_tree.column("edit", width=70, anchor="center")

        self._meal_tree.pack(fill="x")
        self._meal_tree.tag_configure("meal_row", background=COLORS["surface"])
        self._meal_tree.bind("<ButtonRelease-1>", self._on_meal_table_click)

    # ==================================================================
    # Medicine Summary Table
    # ==================================================================
    def _build_medicine_summary_table(self):
        outer, inner = make_card(self._inner, "Current Medicine Schedule")
        outer.pack(fill="x", padx=20, pady=(0, 10))

        columns = ("medicine", "dosage", "times", "edit")
        self._med_tree = ttk.Treeview(inner, columns=columns,
                                      show="headings", height=5)

        self._med_tree.heading("medicine", text="Medicine")
        self._med_tree.column("medicine", width=160, anchor="w")
        self._med_tree.heading("dosage", text="Dosage")
        self._med_tree.column("dosage", width=90, anchor="center")
        self._med_tree.heading("times", text="Daily Times")
        self._med_tree.column("times", width=180, anchor="center")
        self._med_tree.heading("edit", text="")
        self._med_tree.column("edit", width=70, anchor="center")

        self._med_tree.pack(fill="x")
        self._med_tree.tag_configure("med_row", background=COLORS["surface"])
        self._med_tree.bind("<ButtonRelease-1>", self._on_med_table_click)

    # ==================================================================
    # Refresh summary tables from saved data
    # ==================================================================
    def _refresh_summary_tables(self):
        """Reload both summary tables from the database."""
        # --- Meal table ---
        for item in self._meal_tree.get_children():
            self._meal_tree.delete(item)

        meals = self.get_meal_schedule()
        meal_rows = [
            ("Breakfast", meals.get("breakfast", "")),
            ("Lunch", meals.get("lunch", "")),
            ("Dinner", meals.get("dinner", "")),
        ]
        for snack_time in meals.get("snacks", []):
            meal_rows.append(("Snack", snack_time))

        for meal_name, meal_time in meal_rows:
            time_display = meal_time if meal_time else "—"
            self._meal_tree.insert("", "end",
                                   values=(meal_name, time_display, "✎ Edit"),
                                   tags=("meal_row",))

        # --- Medicine table ---
        for item in self._med_tree.get_children():
            self._med_tree.delete(item)

        meds = self.get_medicine_schedule()
        for med in meds:
            name = med.get("name", "")
            dosage = med.get("dosage", "")
            times_str = ", ".join(med.get("times", []))
            self._med_tree.insert("", "end",
                                  values=(name, dosage, times_str, "✎ Edit"),
                                  tags=("med_row",))

    # ==================================================================
    # Table click → populate form for editing
    # ==================================================================
    def _on_meal_table_click(self, event):
        """Click Edit on a meal row → focus the form fields."""
        region = self._meal_tree.identify_region(event.x, event.y)
        if region != "cell":
            return
        column = self._meal_tree.identify_column(event.x)
        if column != "#3":  # Edit column
            return
        item = self._meal_tree.identify_row(event.y)
        if not item:
            return
        values = self._meal_tree.item(item, "values")
        meal_name = values[0] if values else ""

        # Scroll to the meal section and highlight the relevant field
        self._canvas.yview_moveto(0.0)
        if meal_name == "Breakfast":
            self._breakfast_var.set(values[1] if values[1] != "—" else "")
        elif meal_name == "Lunch":
            self._lunch_var.set(values[1] if values[1] != "—" else "")
        elif meal_name == "Dinner":
            self._dinner_var.set(values[1] if values[1] != "—" else "")
        elif meal_name == "Snack":
            # Find the snack time value and highlight
            self._show_status(f"Edit '{meal_name}' time in the Snacks section above.", "edit")

    def _on_med_table_click(self, event):
        """Click Edit on a medicine row → populate the medicine form."""
        region = self._med_tree.identify_region(event.x, event.y)
        if region != "cell":
            return
        column = self._med_tree.identify_column(event.x)
        if column != "#4":  # Edit column
            return
        item = self._med_tree.identify_row(event.y)
        if not item:
            return
        values = self._med_tree.item(item, "values")
        med_name = values[0] if values else ""
        dosage = values[1] if values else ""
        times_str = values[2] if values else ""

        # Parse times back to list
        times_list = [t.strip() for t in times_str.split(",") if t.strip()]

        # Scroll to medicine section
        self._canvas.yview_moveto(0.25)

        # Find matching medicine row in form and highlight, or pre-fill a new one
        found = False
        for row in self._medicine_rows:
            if row["name_var"].get() == med_name:
                # Update existing row
                row["dosage_var"].set(dosage)
                # Clear and re-add time slots
                row["time_vars"].clear()
                for tv in row["time_vars"]:
                    tv.set("")
                found = True
                break

        if not found:
            self._show_status(
                f"Medicine '{med_name}' not in form. Add or edit above.", "edit")
        else:
            self._show_status(
                f"Editing '{med_name}' — update fields above and click Save.", "edit")

    # ==================================================================
    # Status
    # ==================================================================
    def _build_status(self):
        # Save button bar
        bar_frame = tk.Frame(self._inner, bg=COLORS["bg"])
        bar_frame.pack(fill="x", padx=20, pady=(8, 4))

        FlatButton(bar_frame, "Save Schedule", command=self._save_schedule,
                   kind="primary").pack(side="left", padx=(0, 8))
        FlatButton(bar_frame, "Reset to Defaults",
                   command=self._reset_defaults, kind="ghost").pack(side="left")

        self._status_lbl = tk.Label(bar_frame, text="",
                                    font=(FONT_BODY, 8),
                                    fg=COLORS["ink_muted"],
                                    bg=COLORS["bg"])
        self._status_lbl.pack(side="left", padx=16)

    # ==================================================================
    # Load / Save
    # ==================================================================
    def _load_schedule(self):
        """Load saved schedules from the database, falling back to defaults."""
        if self.db is None:
            return

        # --- Meal schedule ---
        raw_meals = self.db.get_setting(SETTING_KEY_MEALS)
        try:
            meals = json.loads(raw_meals) if raw_meals else DEFAULT_MEAL_SCHEDULE.copy()
        except (json.JSONDecodeError, TypeError):
            meals = DEFAULT_MEAL_SCHEDULE.copy()

        self._breakfast_var.set(meals.get("breakfast", ""))
        self._lunch_var.set(meals.get("lunch", ""))
        self._dinner_var.set(meals.get("dinner", ""))

        # Clear existing snack rows
        for child in list(self._snacks_container.winfo_children()):
            child.destroy()
        self._snack_vars.clear()

        for snack_time in meals.get("snacks", []):
            self._add_snack_row(snack_time)

        # --- Medicine schedule ---
        raw_meds = self.db.get_setting(SETTING_KEY_MEDS)
        try:
            meds = json.loads(raw_meds) if raw_meds else DEFAULT_MEDICINE_SCHEDULE.copy()
        except (json.JSONDecodeError, TypeError):
            meds = DEFAULT_MEDICINE_SCHEDULE.copy()

        # Clear existing medicine rows
        for child in list(self._meds_container.winfo_children()):
            child.destroy()
        self._medicine_rows.clear()

        for med in meds:
            self._add_medicine_row(
                name=med.get("name", ""),
                dosage=med.get("dosage", ""),
                times=med.get("times", []),
            )

        self._show_status("Schedule loaded.", "ok")
        self._refresh_summary_tables()

    def _save_schedule(self):
        """Persist the current schedule to the database."""
        if self.db is None:
            self._show_status("No database connected.", "error")
            return

        # --- Build meal schedule dict ---
        meals = {
            "breakfast": self._breakfast_var.get().strip(),
            "lunch": self._lunch_var.get().strip(),
            "dinner": self._dinner_var.get().strip(),
            "snacks": [v.get().strip() for v in self._snack_vars
                      if v.get().strip()],
        }

        # --- Build medicine schedule list ---
        meds = []
        for row in self._medicine_rows:
            name = row["name_var"].get().strip()
            dosage = row["dosage_var"].get().strip()
            times = [v.get().strip() for v in row["time_vars"]
                    if v.get().strip()]
            if name and times:  # only save complete entries
                meds.append({
                    "name": name,
                    "dosage": dosage,
                    "times": times,
                })

        try:
            self.db.set_setting(SETTING_KEY_MEALS, json.dumps(meals))
            self.db.set_setting(SETTING_KEY_MEDS, json.dumps(meds))
            ts = time.strftime("%H:%M:%S")
            self._show_status(f"✓ Schedule saved at {ts}", "ok")
            self._refresh_summary_tables()
        except Exception as e:
            self._show_status(f"Save failed: {e}", "error")

    def _reset_defaults(self):
        """Reset the form to default values (does not save automatically)."""
        # Clear and rebuild
        for child in list(self._snacks_container.winfo_children()):
            child.destroy()
        self._snack_vars.clear()

        for child in list(self._meds_container.winfo_children()):
            child.destroy()
        self._medicine_rows.clear()

        self._breakfast_var.set(DEFAULT_MEAL_SCHEDULE["breakfast"])
        self._lunch_var.set(DEFAULT_MEAL_SCHEDULE["lunch"])
        self._dinner_var.set(DEFAULT_MEAL_SCHEDULE["dinner"])

        for snack_time in DEFAULT_MEAL_SCHEDULE["snacks"]:
            self._add_snack_row(snack_time)

        self._show_status("Form reset to defaults — click Save to persist.", "edit")
        self._refresh_summary_tables()

    # ==================================================================
    # Public API for agent consumption
    # ==================================================================
    def get_meal_schedule(self):
        """Return the current meal schedule dict (from DB, not form)."""
        if self.db is None:
            return DEFAULT_MEAL_SCHEDULE.copy()
        raw = self.db.get_setting(SETTING_KEY_MEALS)
        try:
            return json.loads(raw) if raw else DEFAULT_MEAL_SCHEDULE.copy()
        except (json.JSONDecodeError, TypeError):
            return DEFAULT_MEAL_SCHEDULE.copy()

    def get_medicine_schedule(self):
        """Return the current medicine schedule list (from DB, not form)."""
        if self.db is None:
            return DEFAULT_MEDICINE_SCHEDULE.copy()
        raw = self.db.get_setting(SETTING_KEY_MEDS)
        try:
            return json.loads(raw) if raw else DEFAULT_MEDICINE_SCHEDULE.copy()
        except (json.JSONDecodeError, TypeError):
            return DEFAULT_MEDICINE_SCHEDULE.copy()

    # ==================================================================
    # Cloudflare Tunnel panel
    # ==================================================================
    def _build_tunnel_section(self):
        """Add a Cloudflare Tunnel status + manual-control card."""
        outer, inner = make_card(self._inner, "Cloudflare Tunnel")
        outer.pack(fill="x", padx=20, pady=(0, 10))

        desc = tk.Label(
            inner,
            text="Remote access to the web dashboard. Green = public tunnel "
                 "active, Red = local network only. Use the buttons below "
                 "to manually download, start, or re-broadcast the link.",
            font=(FONT_BODY, 8), fg=COLORS["ink_muted"],
            bg=COLORS["surface"], anchor="w", justify="left", wraplength=680,
        )
        desc.pack(fill="x", pady=(0, 10))

        # Status row — colored badge + status text
        status_frame = tk.Frame(inner, bg=COLORS["surface"])
        status_frame.pack(fill="x", pady=(0, 8))

        self._tunnel_dot = tk.Label(
            status_frame, text="  ",
            font=(FONT_BODY, 1), width=3,
            bg=COLORS["ink_muted"], relief="flat", bd=0,
        )
        self._tunnel_dot.pack(side="left", padx=(0, 8))

        self._tunnel_status_lbl = tk.Label(
            status_frame,
            text="Checking...", font=(FONT_BODY, 11, "bold"),
            fg=COLORS["ink_muted"], bg=COLORS["surface"],
        )
        self._tunnel_status_lbl.pack(side="left")

        # URL display
        self._tunnel_url_lbl = tk.Label(
            inner, text="", font=(FONT_MONO, 9),
            fg=COLORS["ink"], bg=COLORS["surface"],
            anchor="w", justify="left", wraplength=680,
            cursor="hand2",
        )
        self._tunnel_url_lbl.pack(fill="x", pady=(0, 2))

        # Detail / error line
        self._tunnel_detail_lbl = tk.Label(
            inner, text="", font=(FONT_BODY, 8),
            fg=COLORS["ink_muted"], bg=COLORS["surface"],
            anchor="w", justify="left", wraplength=680,
        )
        self._tunnel_detail_lbl.pack(fill="x", pady=(0, 10))

        # Button row
        btn_frame = tk.Frame(inner, bg=COLORS["surface"])
        btn_frame.pack(fill="x")

        self._tunnel_dl_btn = FlatButton(
            btn_frame, "Download cloudflared",
            command=self._on_tunnel_download, kind="secondary",
        )
        self._tunnel_dl_btn.pack(side="left", padx=(0, 6))

        self._tunnel_start_btn = FlatButton(
            btn_frame, "Start Tunnel / Generate Link",
            command=self._on_tunnel_start, kind="primary",
        )
        self._tunnel_start_btn.pack(side="left", padx=(0, 6))

        self._tunnel_broadcast_btn = FlatButton(
            btn_frame, "Broadcast Link",
            command=self._on_tunnel_broadcast, kind="secondary",
        )
        self._tunnel_broadcast_btn.pack(side="left")

    # ------------------------------------------------------------------
    # Tunnel button handlers
    # ------------------------------------------------------------------
    def _on_tunnel_download(self):
        """Manually trigger cloudflared download."""
        if not self.app:
            return
        self._tunnel_dot.configure(bg=COLORS["score2_ink"])
        self._tunnel_status_lbl.configure(
            text="Downloading cloudflared...", fg=COLORS["score2_ink"])
        self._show_status("Downloading cloudflared...", kind="edit")
        self._tunnel_dl_btn.configure(state=tk.DISABLED)
        threading.Thread(
            target=self.app.manual_download_cloudflared, daemon=True,
        ).start()
        # Poll for completion
        self.after(15000, self._refresh_tunnel_panel)
        self.after(15000, lambda: self._tunnel_dl_btn.configure(
            state=tk.NORMAL))

    def _on_tunnel_start(self):
        """Manually start the Cloudflare Tunnel."""
        if not self.app:
            return
        self._tunnel_dot.configure(bg=COLORS["score2_ink"])
        self._tunnel_status_lbl.configure(
            text="Starting tunnel...", fg=COLORS["score2_ink"])
        self._show_status("Starting Cloudflare Tunnel...", kind="edit")
        self._tunnel_start_btn.configure(state=tk.DISABLED)
        threading.Thread(
            target=self.app.manual_start_tunnel, daemon=True,
        ).start()
        self.after(25000, self._refresh_tunnel_panel)
        self.after(25000, lambda: self._tunnel_start_btn.configure(
            state=tk.NORMAL))

    def _on_tunnel_broadcast(self):
        """Re-send the current URL to Telegram."""
        if not self.app:
            return
        self.app.manual_broadcast_url()
        status = self.app.get_tunnel_status()
        if status["is_active"]:
            self._show_status("Tunnel link broadcast to Telegram", kind="ok")
        else:
            self._show_status(
                "Local URL broadcast to Telegram (no tunnel active)", kind="edit")

    # ------------------------------------------------------------------
    # Tunnel panel refresh (polls every 1 s)
    # ------------------------------------------------------------------
    def _refresh_tunnel_panel(self):
        """Poll the app's tunnel state and update the panel."""
        if not self.app:
            return
        # Stop polling if app is shutting down or tab was destroyed
        try:
            if self.app.shutdown_event.is_set():
                return
            if not self.winfo_exists():
                return
        except tk.TclError:
            return

        snap = self.app.get_tunnel_status()
        self._apply_tunnel_snapshot(snap)
        self.after(1000, self._refresh_tunnel_panel)

    def _apply_tunnel_snapshot(self, snap):
        """Render a tunnel state dict into the panel widgets."""
        state = snap["status"]
        url = snap.get("url") or ""

        # Map state → (badge_text, dot_color, text_color)
        STATE_STYLES = {
            "active":      ("✓ Tunnel Active",   COLORS["score0_ink"], COLORS["score0_bg"]),
            "local_only":  ("⚠ Local Only",      COLORS["score3_ink"], COLORS["score3_bg"]),
            "downloading": ("⬇ Downloading...",   COLORS["score2_ink"], COLORS["score2_bg"]),
            "starting":    ("⏳ Starting...",      COLORS["score2_ink"], COLORS["score2_bg"]),
            "error":       ("✗ Tunnel Failed",    COLORS["score3_ink"], COLORS["score3_bg"]),
            "stopped":     ("○ Not Started",      COLORS["ink_muted"],  COLORS["surface"]),
        }
        style = STATE_STYLES.get(state, STATE_STYLES["stopped"])
        badge_text, dot_color, dot_bg = style

        # Dot + status label
        self._tunnel_dot.configure(bg=dot_color)
        self._tunnel_status_lbl.configure(text=badge_text, fg=dot_color)

        # URL
        if url:
            self._tunnel_url_lbl.configure(text=url, fg=COLORS["primary"])
        else:
            self._tunnel_url_lbl.configure(
                text="No URL available yet", fg=COLORS["ink_muted"])

        # Detail line
        if state == "active":
            self._tunnel_detail_lbl.configure(
                text="Public Cloudflare Tunnel — accessible from anywhere.",
                fg=COLORS["score0_ink"])
        elif state == "local_only":
            self._tunnel_detail_lbl.configure(
                text="Only reachable on the local network. "
                     "Click 'Start Tunnel' for remote access.",
                fg=COLORS["score3_ink"])
        elif state == "error":
            self._tunnel_detail_lbl.configure(
                text="Tunnel failed. Check your internet connection and try again.",
                fg=COLORS["score3_ink"])
        elif state == "downloading":
            self._tunnel_detail_lbl.configure(
                text="Downloading cloudflared — this may take a minute...",
                fg=COLORS["score2_ink"])
        elif state == "starting":
            self._tunnel_detail_lbl.configure(
                text="Requesting tunnel from Cloudflare — up to 20 seconds...",
                fg=COLORS["score2_ink"])
        else:
            self._tunnel_detail_lbl.configure(
                text="Click 'Download cloudflared' then 'Start Tunnel'.",
                fg=COLORS["ink_muted"])

        # Enable/disable buttons based on state
        if state == "downloading":
            self._tunnel_dl_btn.configure(state=tk.DISABLED)
            self._tunnel_start_btn.configure(state=tk.DISABLED)
        elif state == "starting":
            self._tunnel_dl_btn.configure(state=tk.NORMAL)
            self._tunnel_start_btn.configure(state=tk.DISABLED)
        else:
            self._tunnel_dl_btn.configure(state=tk.NORMAL)
            self._tunnel_start_btn.configure(state=tk.NORMAL)

    # ==================================================================
    # Helpers
    # ==================================================================
    def _show_status(self, msg, kind=""):
        color_map = {
            "ok": COLORS["score0_ink"],
            "error": COLORS["score3_ink"],
            "edit": COLORS["primary"],
        }
        self._status_lbl.config(
            text=msg, fg=color_map.get(kind, COLORS["ink_muted"]))
        if kind == "ok":
            self.after(4000, lambda: self._status_lbl.config(
                text="", fg=COLORS["ink_muted"]))
