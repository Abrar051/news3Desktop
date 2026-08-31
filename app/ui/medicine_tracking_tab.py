"""Medicine Tracking tab — log medication doses and monitor adherence.

Provides a form to record medicine intake (name, dosage, scheduled/actual times)
with automatic adherence status computation.  A summary bar shows today's
compliance at a glance.  Designed to feed data to a future medication-reminder
agent.
"""

import tkinter as tk
from tkinter import ttk
from datetime import datetime, timezone
import time

from app.ui.theme import COLORS, FONT_BODY, FONT_MONO, FONT_DISPLAY
from app.ui.widgets import (FlatButton, make_card, ScrollableTab, tab_header)


# Status colour map
STATUS_COLORS = {
    "taken":   COLORS["score0_ink"],
    "late":    COLORS["score2_ink"],
    "missed":  COLORS["score3_ink"],
    "pending": COLORS["ink_muted"],
}

STATUS_BG = {
    "taken":   COLORS["score0_bg"],
    "late":    COLORS["score2_bg"],
    "missed":  COLORS["score3_bg"],
    "pending": COLORS["field_bg"],
}


class MedicineTrackingTab(ScrollableTab):
    """Notebook tab for logging medication doses and tracking adherence."""

    def __init__(self, parent, db):
        super().__init__(parent)
        self.db = db

        self._editing_id = None

        self._build_header()
        self._build_adherence_bar()
        self._build_form()
        self._build_tree()
        self._build_status()

        self._refresh_all()
        self._tree.bind("<ButtonRelease-1>", self._on_tree_click)

    # ==================================================================
    # Scroll area
    # ==================================================================
    # ==================================================================
    # Header
    # ==================================================================
    def _build_header(self):
        tab_header(self.body, 'MEDICINE TRACKING', 'Medication Adherence Log',
                   desc='Track medication doses and monitor adherence.  Each log records when a dose was due and when it was actually taken — missed or late doses are flagged automatically.')
    # ==================================================================
    # Adherence summary bar
    # ==================================================================
    def _build_adherence_bar(self):
        outer, inner = make_card(self._inner, "Today's Adherence")
        outer.pack(fill="x", padx=20, pady=(0, 10))

        # Stats row
        stats_row = tk.Frame(inner, bg=COLORS["surface"])
        stats_row.pack(fill="x", pady=(0, 8))

        self._stat_taken = self._make_stat_tile(stats_row, "Taken on Time",
                                                COLORS["score0_ink"])
        self._stat_late = self._make_stat_tile(stats_row, "Late",
                                               COLORS["score2_ink"])
        self._stat_missed = self._make_stat_tile(stats_row, "Missed",
                                                 COLORS["score3_ink"])
        self._stat_pending = self._make_stat_tile(stats_row, "Pending",
                                                  COLORS["ink_muted"])

        # Progress bar
        bar_frame = tk.Frame(inner, bg=COLORS["surface"])
        bar_frame.pack(fill="x")

        tk.Label(bar_frame, text="Adherence:", font=(FONT_BODY, 9, "bold"),
                 fg=COLORS["ink_muted"], bg=COLORS["surface"]).pack(
                     side="left", padx=(0, 8))

        self._adherence_bar = tk.Canvas(bar_frame, bg=COLORS["border"],
                                        height=22, highlightthickness=0)
        self._adherence_bar.pack(side="left", fill="x", expand=True)

        self._adherence_lbl = tk.Label(bar_frame, text="--",
                                       font=(FONT_MONO, 10, "bold"),
                                       fg=COLORS["ink"],
                                       bg=COLORS["surface"], width=8)
        self._adherence_lbl.pack(side="left", padx=8)

    def _make_stat_tile(self, parent, label, color):
        """Create a small stat tile (value + label) inside a frame."""
        frame = tk.Frame(parent, bg=COLORS["surface"], padx=8)
        frame.pack(side="left")

        val_lbl = tk.Label(frame, text="--",
                           font=(FONT_DISPLAY, 20, "bold"),
                           fg=color, bg=COLORS["surface"])
        val_lbl.pack()

        tk.Label(frame, text=label,
                 font=(FONT_BODY, 8), fg=COLORS["ink_muted"],
                 bg=COLORS["surface"]).pack()

        return val_lbl

    def _update_adherence_bar(self):
        """Refresh today's stats and progress bar."""
        if self.db is None:
            return

        stats = self.db.get_todays_medicine_stats()
        total = stats["total"]
        taken = stats["taken"]
        late = stats["late"]
        missed = stats["missed"]
        pending = stats["pending"]

        self._stat_taken.config(text=str(taken))
        self._stat_late.config(text=str(late))
        self._stat_missed.config(text=str(missed))
        self._stat_pending.config(text=str(pending))

        # Progress bar
        bar_width = self._adherence_bar.winfo_width()
        if bar_width < 10:
            bar_width = 300

        self._adherence_bar.delete("all")

        if total == 0:
            self._adherence_lbl.config(text="No doses",
                                       fg=COLORS["ink_muted"])
            self._adherence_bar.create_rectangle(
                0, 0, bar_width, 22, fill=COLORS["border"], width=0)
            return

        # Stacked bar: taken (green) | late (amber) | missed (red) | pending (grey)
        taken_w = int(bar_width * taken / total)
        late_w = int(bar_width * late / total)
        missed_w = int(bar_width * missed / total)
        pending_w = bar_width - taken_w - late_w - missed_w

        x = 0
        if taken_w > 0:
            self._adherence_bar.create_rectangle(
                x, 0, x + taken_w, 22,
                fill=COLORS["score0_ink"], width=0)
            x += taken_w
        if late_w > 0:
            self._adherence_bar.create_rectangle(
                x, 0, x + late_w, 22,
                fill=COLORS["score2_ink"], width=0)
            x += late_w
        if missed_w > 0:
            self._adherence_bar.create_rectangle(
                x, 0, x + missed_w, 22,
                fill=COLORS["score3_ink"], width=0)
            x += missed_w
        if pending_w > 0:
            self._adherence_bar.create_rectangle(
                x, 0, x + pending_w, 22,
                fill=COLORS["border"], width=0)

        # Percentage label
        compliant = taken  # "on time" is the strongest signal
        pct = round(compliant / total * 100) if total > 0 else 0
        self._adherence_lbl.config(
            text=f"{pct}%",
            fg=COLORS["score0_ink"] if pct >= 80 else (
                COLORS["score2_ink"] if pct >= 50 else COLORS["score3_ink"]))

    # ==================================================================
    # Form
    # ==================================================================
    def _build_form(self):
        outer, inner = make_card(self._inner, "Log a Dose")
        outer.pack(fill="x", padx=20, pady=(0, 10))

        # Row 0 — Date + Medicine name
        row0 = tk.Frame(inner, bg=COLORS["surface"])
        row0.pack(fill="x", pady=(0, 4))

        self._med_date_var = tk.StringVar(
            value=datetime.now().strftime("%Y-%m-%d"))
        self._make_field(row0, "Date", 0, self._med_date_var,
                         width=12, unit="YYYY-MM-DD")

        self._med_name_var = tk.StringVar()
        self._make_field(row0, "Medicine Name", 0, self._med_name_var,
                         width=20, placeholder="e.g. Metformin", col=1)

        # Row 1 — Dosage + Scheduled time + Actual time
        row1 = tk.Frame(inner, bg=COLORS["surface"])
        row1.pack(fill="x", pady=(0, 4))

        self._dosage_var = tk.StringVar()
        self._make_field(row1, "Dosage", 0, self._dosage_var,
                         width=12, placeholder="e.g. 500mg")

        now_hm = datetime.now().strftime("%H:%M")
        self._sched_var = tk.StringVar(value=now_hm)
        self._make_field(row1, "Scheduled Time", 0, self._sched_var,
                         width=8, unit="HH:MM", col=1)

        self._actual_var = tk.StringVar(value="")
        self._make_field(row1, "Actual Time", 0, self._actual_var,
                         width=8, unit="HH:MM (leave blank if not yet taken)",
                         col=2)

        # Row 2 — Notes
        row2 = tk.Frame(inner, bg=COLORS["surface"])
        row2.pack(fill="x")

        tk.Label(row2, text="Notes",
                 font=(FONT_MONO, 8, "bold"), fg=COLORS["ink_muted"],
                 bg=COLORS["surface"]).pack(anchor="w")

        self._notes_text = tk.Text(row2, height=2, width=40,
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

        FlatButton(bar, "Save Dose", command=self._save,
                   kind="primary").pack(side="left", padx=(0, 8))
        FlatButton(bar, "Mark as Taken Now",
                   command=self._mark_taken_now,
                   kind="secondary").pack(side="left", padx=(0, 8))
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
        frame = tk.Frame(parent, bg=COLORS["surface"])
        frame.grid(row=0, column=col, sticky="w", padx=(0, 20), pady=2)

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

    @staticmethod
    def _set_placeholder(entry, text):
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
        outer, inner = make_card(self._inner, "Dose History")
        outer.pack(fill="both", expand=True, padx=20, pady=(0, 10))

        columns = ("id", "date", "medicine", "dosage", "scheduled",
                   "actual", "status", "notes", "edit")
        self._tree = ttk.Treeview(inner, columns=columns, show="headings",
                                  selectmode="extended", height=10)

        col_config = {
            "id":        ("ID",       40,  "center"),
            "date":      ("Date",     90,  "w"),
            "medicine":  ("Medicine", 140, "w"),
            "dosage":    ("Dosage",   90,  "center"),
            "scheduled": ("Scheduled", 80, "center"),
            "actual":    ("Actual",   80,  "center"),
            "status":    ("Status",   80,  "center"),
            "notes":     ("Notes",   120,  "w"),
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

        # Status colour tags
        for status, color in STATUS_COLORS.items():
            self._tree.tag_configure(f"status_{status}",
                                     foreground=color,
                                     background=STATUS_BG.get(status))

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
    # Status computation
    # ==================================================================
    @staticmethod
    def _compute_status(scheduled_time, actual_time, medicine_date):
        """Determine adherence status from scheduled vs actual time.

        Rules:
            - No actual_time + date is today + time hasn't passed → pending
            - No actual_time + date is past → missed
            - actual within 30 min of scheduled → taken
            - actual within 120 min of scheduled → late
            - actual > 120 min late → late
        """
        today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")

        if not actual_time:
            if medicine_date < today_str:
                return "missed"
            elif medicine_date == today_str:
                # Check if the scheduled time has passed
                now_hm = datetime.now().strftime("%H:%M")
                if scheduled_time and scheduled_time <= now_hm:
                    return "missed"
                return "pending"
            else:
                return "pending"  # future date

        # Parse times for comparison
        try:
            sched_parts = scheduled_time.split(":")
            sched_mins = int(sched_parts[0]) * 60 + int(sched_parts[1])
            actual_parts = actual_time.split(":")
            actual_mins = int(actual_parts[0]) * 60 + int(actual_parts[1])
        except (ValueError, IndexError, AttributeError):
            return "taken"  # can't parse — assume taken

        diff = actual_mins - sched_mins
        if diff <= 30:
            return "taken"
        elif diff <= 120:
            return "late"
        else:
            return "late"

    # ==================================================================
    # Data
    # ==================================================================
    def _refresh_all(self):
        self._refresh_table()
        self._update_adherence_bar()

    def _refresh_table(self):
        """Reload all medicine log entries from the database."""
        for item in self._tree.get_children():
            self._tree.delete(item)

        if self.db is None:
            return

        rows = self.db.query_medicine_log(limit=200)
        for i, r in enumerate(rows):
            rid = r.get("id", "?")
            date = r.get("medicine_date") or "-"
            med = r.get("medicine_name") or "-"
            dosage = r.get("dosage") or "-"
            sched = r.get("scheduled_time") or "-"
            actual = r.get("actual_time") or "—"
            status = r.get("status") or "pending"
            note = (r.get("notes") or "-")[:30]

            row_tag = "even" if i % 2 == 0 else "odd"
            status_tag = f"status_{status}"
            self._tree.insert("", "end", iid=str(rid),
                              values=(rid, date, med, dosage, sched,
                                      actual, status.capitalize(), note,
                                      "✎ Edit"),
                              tags=(row_tag, status_tag))

        count = len(rows)
        self._status_lbl.config(
            text=f"Showing {count} dose record{'s' if count != 1 else ''}.")

    # ==================================================================
    # Actions
    # ==================================================================
    def _save(self):
        """Insert or update a medicine log entry."""
        if self.db is None:
            self._show_form_status("No database connected.", "error")
            return

        med_date = self._med_date_var.get().strip()
        med_name = self._med_name_var.get().strip()
        dosage = self._dosage_var.get().strip()
        scheduled = self._sched_var.get().strip()
        actual = self._actual_var.get().strip() or None
        notes = self._notes_text.get("1.0", "end-1c").strip()

        if not med_date:
            self._show_form_status("Date is required.", "error")
            return
        if not med_name:
            self._show_form_status("Medicine name is required.", "error")
            return
        if not scheduled:
            self._show_form_status("Scheduled time is required.", "error")
            return

        status = self._compute_status(scheduled, actual, med_date)

        data = {
            "medicine_date": med_date,
            "medicine_name": med_name,
            "dosage": dosage or None,
            "scheduled_time": scheduled,
            "actual_time": actual,
            "status": status,
            "notes": notes or None,
        }

        try:
            if self._editing_id is not None:
                self.db.update_medicine_log(self._editing_id, **data)
                self._show_form_status(
                    f"✓ Dose #{self._editing_id} updated.", "ok")
                self._editing_id = None
            else:
                row_id = self.db.insert_medicine_log(**data)
                self._show_form_status(
                    f"✓ Dose saved (record #{row_id}) — status: {status}.", "ok")
        except Exception as e:
            self._show_form_status(f"Save failed: {e}", "error")
            return

        self._clear_form()
        self._refresh_all()

    def _mark_taken_now(self):
        """Quick-action: set actual time to now and save."""
        now_hm = datetime.now().strftime("%H:%M")
        self._actual_var.set(now_hm)
        self._save()

    def _clear_form(self):
        """Reset the form to defaults."""
        self._editing_id = None
        self._med_date_var.set(datetime.now().strftime("%Y-%m-%d"))
        self._med_name_var.set("")
        self._dosage_var.set("")
        now_hm = datetime.now().strftime("%H:%M")
        self._sched_var.set(now_hm)
        self._actual_var.set("")
        self._notes_text.delete("1.0", "end")
        self._show_form_status("Form cleared.", "")

    def _edit_entry(self, med_id):
        """Load a medicine log entry into the form for editing."""
        if self.db is None:
            return

        rows = self.db.query_medicine_log(limit=200)
        row = next((r for r in rows if r["id"] == int(med_id)), None)
        if row is None:
            self._show_form_status(
                f"Dose #{med_id} not found.", "error")
            return

        self._editing_id = int(med_id)
        self._med_date_var.set(row.get("medicine_date") or "")
        self._med_name_var.set(row.get("medicine_name") or "")
        self._dosage_var.set(row.get("dosage") or "")
        self._sched_var.set(row.get("scheduled_time") or "")
        self._actual_var.set(row.get("actual_time") or "")
        self._notes_text.delete("1.0", "end")
        self._notes_text.insert("1.0", row.get("notes") or "")
        self._show_form_status(
            f"Editing dose #{med_id} — change fields and click Save.", "edit")

    def _delete_selected(self):
        """Delete selected medicine log rows."""
        selected = self._tree.selection()
        if not selected:
            self._show_form_status("No rows selected.", "")
            return
        if self.db is None:
            return

        count = len(selected)
        for iid in selected:
            try:
                self.db.delete_medicine_log(int(iid))
            except Exception:
                pass

        self._show_form_status(
            f"✓ Deleted {count} record{'s' if count != 1 else ''}.", "ok")
        self._refresh_all()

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
