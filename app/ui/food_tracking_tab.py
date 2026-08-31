"""Food Tracking tab — log meals and track eating habits.

Provides a form to record meals (type, description, scheduled/actual times,
calories) and a table view of all logged meals.  Designed to feed data to a
future nutrition-analysis agent.
"""

import tkinter as tk
from tkinter import ttk
from datetime import datetime, timezone
import time

from app.ui.theme import COLORS, FONT_BODY, FONT_MONO, FONT_DISPLAY
from app.ui.widgets import (FlatButton, make_card, ScrollableTab, tab_header)


MEAL_TYPES = ["Breakfast", "Lunch", "Dinner", "Snack"]


class FoodTrackingTab(ScrollableTab):
    """Notebook tab for logging daily food intake."""

    def __init__(self, parent, db):
        super().__init__(parent)
        self.db = db

        # Editing state
        self._editing_id = None       # None = new entry, int = updating existing

        self._build_header()
        self._build_form()
        self._build_tree()
        self._build_status()

        self._refresh_table()
        # Bind click for Edit column detection
        self._tree.bind("<ButtonRelease-1>", self._on_tree_click)

    # ==================================================================
    # Scroll area
    # ==================================================================
    # ==================================================================
    # Header
    # ==================================================================
    def _build_header(self):
        tab_header(self.body, 'FOOD TRACKING', 'Daily Nutrition Log',
                   desc='Log meals with timing information.  Regular eating patterns support overall health monitoring and can help correlate food intake with vital sign trends.')
    # ==================================================================
    # Form
    # ==================================================================
    def _build_form(self):
        outer, inner = make_card(self._inner, "Log a Meal")
        outer.pack(fill="x", padx=20, pady=(0, 10))

        # Row 0 — Meal date + Meal type
        row0 = tk.Frame(inner, bg=COLORS["surface"])
        row0.pack(fill="x", pady=(0, 4))

        self._meal_date_var = tk.StringVar(
            value=datetime.now().strftime("%Y-%m-%d"))
        self._make_field(row0, "Date", 0, self._meal_date_var,
                         width=12, unit="YYYY-MM-DD")

        self._meal_type_var = tk.StringVar(value="Breakfast")
        self._make_combo(row0, "Meal Type", 0, MEAL_TYPES,
                         self._meal_type_var, col=1)

        # Row 1 — Scheduled time + Actual time
        row1 = tk.Frame(inner, bg=COLORS["surface"])
        row1.pack(fill="x", pady=(0, 4))

        now_hm = datetime.now().strftime("%H:%M")
        self._scheduled_var = tk.StringVar(value=now_hm)
        self._make_field(row1, "Scheduled Time", 0, self._scheduled_var,
                         width=8, unit="HH:MM")

        self._actual_var = tk.StringVar(value=now_hm)
        self._make_field(row1, "Actual Time", 0, self._actual_var,
                         width=8, unit="HH:MM", col=1)

        # Row 2 — Calories
        row2 = tk.Frame(inner, bg=COLORS["surface"])
        row2.pack(fill="x", pady=(0, 4))

        self._calories_var = tk.StringVar()
        self._make_field(row2, "Calories", 0, self._calories_var,
                         width=8, unit="kcal (optional)", placeholder="e.g. 450")

        # Row 3 — Food description
        row3 = tk.Frame(inner, bg=COLORS["surface"])
        row3.pack(fill="x", pady=(0, 4))

        tk.Label(row3, text="Food Description",
                 font=(FONT_MONO, 8, "bold"), fg=COLORS["ink_muted"],
                 bg=COLORS["surface"]).pack(anchor="w")

        self._food_desc_var = tk.StringVar()
        tk.Entry(row3, textvariable=self._food_desc_var,
                 font=(FONT_BODY, 12), width=40,
                 bg=COLORS["field_bg"], fg=COLORS["ink"],
                 relief="flat", highlightthickness=1,
                 highlightbackground=COLORS["border"],
                 highlightcolor=COLORS["primary"]
                 ).pack(fill="x", pady=(2, 0))

        # Row 4 — Notes
        row4 = tk.Frame(inner, bg=COLORS["surface"])
        row4.pack(fill="x")

        tk.Label(row4, text="Notes",
                 font=(FONT_MONO, 8, "bold"), fg=COLORS["ink_muted"],
                 bg=COLORS["surface"]).pack(anchor="w")

        self._notes_text = tk.Text(row4, height=2, width=40,
                                   font=(FONT_BODY, 11),
                                   bg=COLORS["field_bg"], fg=COLORS["ink"],
                                   relief="flat", highlightthickness=1,
                                   highlightbackground=COLORS["border"],
                                   highlightcolor=COLORS["primary"],
                                   wrap="word", padx=8, pady=6)
        self._notes_text.pack(fill="x", pady=(2, 0))

        # --- Action bar ---
        bar = tk.Frame(inner, bg=COLORS["surface"])
        bar.pack(fill="x", pady=(12, 0))

        FlatButton(bar, "Save Meal", command=self._save,
                   kind="primary").pack(side="left", padx=(0, 8))
        FlatButton(bar, "Clear Form", command=self._clear_form,
                   kind="ghost").pack(side="left")
        FlatButton(bar, "Delete Selected", command=self._delete_selected,
                   kind="danger").pack(side="right")

        self._form_status = tk.Label(bar, text="",
                                     font=(FONT_BODY, 8),
                                     fg=COLORS["ink_muted"],
                                     bg=COLORS["surface"])
        self._form_status.pack(side="right", padx=12)

    # ------------------------------------------------------------------
    # Field helpers
    # ------------------------------------------------------------------
    def _make_field(self, parent, label, row, var, width=10, unit=None,
                    placeholder=None, col=0):
        """Create a labelled Entry in a grid row."""
        frame = tk.Frame(parent, bg=COLORS["surface"])
        frame.grid(row=0, column=col, sticky="w", padx=(0, 24), pady=2)

        tk.Label(frame, text=label,
                 font=(FONT_MONO, 8, "bold"), fg=COLORS["ink_muted"],
                 bg=COLORS["surface"]).pack(anchor="w")

        entry_frame = tk.Frame(frame, bg=COLORS["surface"])
        entry_frame.pack(fill="x")

        entry = tk.Entry(entry_frame, textvariable=var, width=width,
                         font=(FONT_BODY, 12),
                         bg=COLORS["field_bg"], fg=COLORS["ink"],
                         relief="flat", highlightthickness=1,
                         highlightbackground=COLORS["border"],
                         highlightcolor=COLORS["primary"])
        entry.pack(side="left", pady=(2, 0))

        if unit:
            tk.Label(entry_frame, text=f" {unit}",
                     font=(FONT_BODY, 9), fg=COLORS["ink_muted"],
                     bg=COLORS["surface"]).pack(side="left", padx=(4, 0))

        if placeholder:
            self._set_placeholder(entry, placeholder)

        return var

    def _make_combo(self, parent, label, row, options, var, col=0):
        """Create a labelled Combobox."""
        frame = tk.Frame(parent, bg=COLORS["surface"])
        frame.grid(row=0, column=col, sticky="w", padx=(0, 24), pady=2)

        tk.Label(frame, text=label,
                 font=(FONT_MONO, 8, "bold"), fg=COLORS["ink_muted"],
                 bg=COLORS["surface"]).pack(anchor="w")

        combo = ttk.Combobox(frame, textvariable=var, values=options,
                             state="readonly", width=14,
                             font=(FONT_BODY, 12))
        combo.pack(pady=(2, 0))
        combo.set(options[0] if options else "")
        return var

    @staticmethod
    def _set_placeholder(entry, text):
        """Attach ghost-text placeholder behaviour to an Entry."""
        entry.insert(0, text)
        entry.config(fg=COLORS["ink_muted"])

        def on_focus_in(event):
            if (event.widget.get() == text and
                    str(event.widget.cget("fg")) == COLORS["ink_muted"]):
                event.widget.delete(0, "end")
                event.widget.config(fg=COLORS["ink"])

        def on_focus_out(event):
            if event.widget.get() == "":
                event.widget.insert(0, text)
                event.widget.config(fg=COLORS["ink_muted"])

        entry.bind("<FocusIn>", on_focus_in)
        entry.bind("<FocusOut>", on_focus_out)

    # ==================================================================
    # Treeview
    # ==================================================================
    def _build_tree(self):
        outer, inner = make_card(self._inner, "Meal History")
        outer.pack(fill="both", expand=True, padx=20, pady=(0, 10))

        columns = ("id", "date", "type", "food", "scheduled",
                   "actual", "cal", "note", "edit")
        self._tree = ttk.Treeview(inner, columns=columns, show="headings",
                                  selectmode="extended", height=10)

        col_config = {
            "id":        ("ID",       40,  "center"),
            "date":      ("Date",     90,  "w"),
            "type":      ("Meal",     90,  "center"),
            "food":      ("Food",    220,  "w"),
            "scheduled": ("Scheduled", 80, "center"),
            "actual":    ("Actual",   80,  "center"),
            "cal":       ("Cal",      60,  "center"),
            "note":      ("Notes",   150,  "w"),
            "edit":      ("",         70,  "center"),
        }
        for col, (heading, width, anchor) in col_config.items():
            self._tree.heading(col, text=heading)
            self._tree.column(col, width=width, anchor=anchor, minwidth=width)

        vsb = ttk.Scrollbar(inner, orient="vertical",
                            command=self._tree.yview)
        self._tree.configure(yscrollcommand=vsb.set)
        self._tree.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")

        self._tree.tag_configure("even", background=COLORS["field_bg"])
        self._tree.tag_configure("odd",  background=COLORS["surface"])

        self._tree.bind("<Double-1>", self._on_double_click)

    # ==================================================================
    # Status
    # ==================================================================
    def _build_status(self):
        self._status_lbl = tk.Label(self._inner, text="",
                                    font=(FONT_BODY, 8),
                                    fg=COLORS["ink_muted"],
                                    bg=COLORS["bg"], anchor="w")
        self._status_lbl.pack(fill="x", padx=20, pady=(0, 16))

    # ==================================================================
    # Data
    # ==================================================================
    def _refresh_table(self):
        """Reload all food log entries from the database."""
        for item in self._tree.get_children():
            self._tree.delete(item)

        if self.db is None:
            return

        rows = self.db.query_food_log(limit=200)
        for i, r in enumerate(rows):
            rid = r.get("id", "?")
            date = r.get("meal_date") or "-"
            meal = r.get("meal_type") or "-"
            food = r.get("food_description") or "-"
            sched = r.get("scheduled_time") or "-"
            actual = r.get("actual_time") or "-"
            cal = str(r["calories"]) if r.get("calories") else "-"
            note = (r.get("notes") or "-")[:40]

            tag = "even" if i % 2 == 0 else "odd"
            self._tree.insert("", "end", iid=str(rid),
                              values=(rid, date, meal, food, sched,
                                      actual, cal, note, "✎ Edit"),
                              tags=(tag,))

        count = len(rows)
        self._status_lbl.config(
            text=f"Showing {count} meal record{'s' if count != 1 else ''}.")

    # ==================================================================
    # Actions
    # ==================================================================
    def _save(self):
        """Insert or update a food log entry."""
        if self.db is None:
            self._show_form_status("No database connected.", "error")
            return

        meal_date = self._meal_date_var.get().strip()
        meal_type = self._meal_type_var.get().strip()
        food_desc = self._food_desc_var.get().strip()
        scheduled = self._scheduled_var.get().strip()
        actual = self._actual_var.get().strip()
        cal_str = self._calories_var.get().strip()
        notes = self._notes_text.get("1.0", "end-1c").strip()

        if not meal_date:
            self._show_form_status("Date is required.", "error")
            return
        if not meal_type:
            self._show_form_status("Meal type is required.", "error")
            return
        if not food_desc:
            self._show_form_status("Food description is required.", "error")
            return

        data = {
            "meal_date": meal_date,
            "meal_type": meal_type,
            "food_description": food_desc,
            "scheduled_time": scheduled or None,
            "actual_time": actual or None,
            "notes": notes or None,
        }

        if cal_str:
            try:
                data["calories"] = int(cal_str)
            except ValueError:
                self._show_form_status("Calories must be a number.", "error")
                return

        try:
            if self._editing_id is not None:
                self.db.update_food_log(self._editing_id, **data)
                self._show_form_status(
                    f"✓ Meal #{self._editing_id} updated.", "ok")
                self._editing_id = None
            else:
                row_id = self.db.insert_food_log(**data)
                self._show_form_status(
                    f"✓ Meal saved (record #{row_id}).", "ok")
        except Exception as e:
            self._show_form_status(f"Save failed: {e}", "error")
            return

        self._clear_form()
        self._refresh_table()

    def _clear_form(self):
        """Reset the form to defaults."""
        self._editing_id = None
        self._meal_date_var.set(datetime.now().strftime("%Y-%m-%d"))
        self._meal_type_var.set("Breakfast")
        now_hm = datetime.now().strftime("%H:%M")
        self._scheduled_var.set(now_hm)
        self._actual_var.set(now_hm)
        self._calories_var.set("")
        self._food_desc_var.set("")
        self._notes_text.delete("1.0", "end")
        self._show_form_status("Form cleared.", "")

    def _edit_entry(self, food_id):
        """Load a food log entry into the form for editing."""
        if self.db is None:
            return

        rows = self.db.query_food_log(limit=200)
        row = next((r for r in rows if r["id"] == int(food_id)), None)
        if row is None:
            self._show_form_status(
                f"Meal #{food_id} not found.", "error")
            return

        self._editing_id = int(food_id)
        self._meal_date_var.set(row.get("meal_date") or "")
        self._meal_type_var.set(row.get("meal_type") or "Breakfast")
        self._food_desc_var.set(row.get("food_description") or "")
        self._scheduled_var.set(row.get("scheduled_time") or "")
        self._actual_var.set(row.get("actual_time") or "")
        self._calories_var.set(
            str(row["calories"]) if row.get("calories") else "")
        self._notes_text.delete("1.0", "end")
        self._notes_text.insert("1.0", row.get("notes") or "")
        self._show_form_status(
            f"Editing meal #{food_id} — change fields and click Save.", "edit")

    def _delete_selected(self):
        """Delete selected food log rows."""
        selected = self._tree.selection()
        if not selected:
            self._show_form_status("No rows selected.", "")
            return
        if self.db is None:
            return

        count = len(selected)
        for iid in selected:
            try:
                self.db.delete_food_log(int(iid))
            except Exception:
                pass

        self._show_form_status(
            f"✓ Deleted {count} record{'s' if count != 1 else ''}.", "ok")
        self._refresh_table()

    # ==================================================================
    # Click handlers
    # ==================================================================
    def _on_tree_click(self, event):
        """Detect clicks on the Edit column."""
        region = self._tree.identify_region(event.x, event.y)
        if region != "cell":
            return
        column = self._tree.identify_column(event.x)
        if column == "#9":  # Edit column (1-indexed)
            item = self._tree.identify_row(event.y)
            if item:
                self._edit_entry(item)

    def _on_double_click(self, event):
        """Double-click any row to edit."""
        sel = self._tree.selection()
        if sel:
            self._edit_entry(sel[0])

    # ==================================================================
    # Helpers
    # ==================================================================
    def _show_form_status(self, msg, kind=""):
        color_map = {
            "ok": COLORS["score0_ink"],
            "error": COLORS["score3_ink"],
            "edit": COLORS["primary"],
        }
        self._form_status.config(
            text=msg, fg=color_map.get(kind, COLORS["ink_muted"]))
        if kind == "ok":
            self.after(4000, lambda: self._form_status.config(
                text="", fg=COLORS["ink_muted"]))
