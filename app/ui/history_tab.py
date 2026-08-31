"""History tab — Treeview of past readings with filtering and export."""

import tkinter as tk
from tkinter import ttk
import json
import csv
import io
from datetime import datetime

from app.ui.theme import COLORS, FONT_BODY, FONT_MONO, FONT_DISPLAY
from app.ui.widgets import FlatButton


class HistoryTab(ttk.Frame):
    """Displays paginated readings from the SQLite database."""

    PAGE_SIZE = 100

    def __init__(self, parent, db):
        super().__init__(parent)
        self.db = db
        self.offset = 0
        self.total = 0
        self.configure(style="Dashboard.TFrame")

        self._build_filter_bar()
        self._build_tree()
        self._build_pagination()
        self._build_export_bar()

        self.load_page()

    # ------------------------------------------------------------------
    # Filter bar
    # ------------------------------------------------------------------
    def _build_filter_bar(self):
        bar = tk.Frame(self, bg=COLORS["bg"])
        bar.pack(fill="x", pady=(4, 8))

        tk.Label(bar, text="Filter:", font=(FONT_BODY, 9, "bold"),
                 fg=COLORS["ink_muted"], bg=COLORS["bg"]).pack(side="left", padx=(0, 8))

        tk.Label(bar, text="Since", font=(FONT_BODY, 8),
                 fg=COLORS["ink_muted"], bg=COLORS["bg"]).pack(side="left")
        self.since_var = tk.StringVar()
        tk.Entry(bar, textvariable=self.since_var, font=(FONT_BODY, 9),
                 width=18, bg=COLORS["field_bg"], relief="flat",
                 highlightthickness=1, highlightbackground=COLORS["border"],
                 highlightcolor=COLORS["primary"]).pack(side="left", padx=4)

        tk.Label(bar, text="Until", font=(FONT_BODY, 8),
                 fg=COLORS["ink_muted"], bg=COLORS["bg"]).pack(side="left")
        self.until_var = tk.StringVar()
        tk.Entry(bar, textvariable=self.until_var, font=(FONT_BODY, 9),
                 width=18, bg=COLORS["field_bg"], relief="flat",
                 highlightthickness=1, highlightbackground=COLORS["border"],
                 highlightcolor=COLORS["primary"]).pack(side="left", padx=4)

        FlatButton(bar, "Refresh", command=self.load_page, kind="secondary").pack(
            side="left", padx=12)

        self.page_info = tk.Label(bar, text="", font=(FONT_BODY, 8),
                                  fg=COLORS["ink_muted"], bg=COLORS["bg"])
        self.page_info.pack(side="right")

    # ------------------------------------------------------------------
    # Treeview
    # ------------------------------------------------------------------
    def _build_tree(self):
        tree_frame = tk.Frame(self, bg=COLORS["border"])
        tree_frame.pack(fill="both", expand=True)

        columns = ("timestamp", "hr", "spo2", "rr", "temp", "acvpu", "total", "risk")
        self.tree = ttk.Treeview(tree_frame, columns=columns, show="headings",
                                  selectmode="extended")

        # Column config
        col_labels = {
            "timestamp": "Timestamp", "hr": "HR", "spo2": "SpO₂",
            "rr": "RR", "temp": "Temp °C", "acvpu": "ACVPU",
            "total": "NEWS2", "risk": "Risk",
        }
        col_widths = {"timestamp": 180, "hr": 60, "spo2": 60, "rr": 60,
                      "temp": 80, "acvpu": 70, "total": 70, "risk": 70}

        for col in columns:
            self.tree.heading(col, text=col_labels[col])
            self.tree.column(col, width=col_widths[col], anchor="center",
                             minwidth=40)

        # Scrollbar
        vsb = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        tree_frame.grid_rowconfigure(0, weight=1)
        tree_frame.grid_columnconfigure(0, weight=1)

        # Tag styles for risk bands
        self.tree.tag_configure("risk_low", foreground=COLORS["risk_low"])
        self.tree.tag_configure("risk_medium", foreground=COLORS["risk_medium"])
        self.tree.tag_configure("risk_high", foreground=COLORS["risk_high"])

    # ------------------------------------------------------------------
    # Pagination
    # ------------------------------------------------------------------
    def _build_pagination(self):
        bar = tk.Frame(self, bg=COLORS["bg"])
        bar.pack(fill="x", pady=(8, 0))

        self.prev_btn = FlatButton(bar, "← Previous", command=self.prev_page,
                                   kind="ghost")
        self.prev_btn.pack(side="left")

        self.next_btn = FlatButton(bar, "Next →", command=self.next_page,
                                   kind="ghost")
        self.next_btn.pack(side="left", padx=(6, 0))

    # ------------------------------------------------------------------
    # Export
    # ------------------------------------------------------------------
    def _build_export_bar(self):
        bar = tk.Frame(self, bg=COLORS["bg"])
        bar.pack(fill="x", pady=(6, 0))

        FlatButton(bar, "Export JSON", command=self.export_json,
                   kind="ghost").pack(side="left")
        FlatButton(bar, "Export CSV", command=self.export_csv,
                   kind="ghost").pack(side="left", padx=(6, 0))
        FlatButton(bar, "Delete Selected", command=self.delete_selected,
                   kind="danger").pack(side="left", padx=(6, 0))

        self.export_status = tk.Label(bar, text="", font=(FONT_BODY, 8),
                                      fg=COLORS["score0_ink"], bg=COLORS["bg"])
        self.export_status.pack(side="left", padx=12)

        self.delete_status = tk.Label(bar, text="", font=(FONT_BODY, 8),
                                       fg=COLORS["score3_ink"], bg=COLORS["bg"])
        self.delete_status.pack(side="left", padx=12)

    # ------------------------------------------------------------------
    # Data loading
    # ------------------------------------------------------------------
    def load_page(self):
        """Fetch a page of data and populate the tree."""
        since = self.since_var.get().strip() or None
        until = self.until_var.get().strip() or None

        self.total = self.db.count_readings(since=since, until=until)

        rows = self.db.query_readings(
            limit=self.PAGE_SIZE, offset=self.offset,
            since=since, until=until)

        self._populate_tree(rows)

        # Pagination state
        self.prev_btn.configure(state="normal" if self.offset > 0 else "disabled")
        has_next = self.offset + self.PAGE_SIZE < self.total
        self.next_btn.configure(state="normal" if has_next else "disabled")

        showing = min(self.offset + len(rows), self.total)
        self.page_info.configure(
            text=f"Showing {self.offset + 1}–{showing} of {self.total} records")

    def _populate_tree(self, rows):
        """Fill the Treeview from query results."""
        for item in self.tree.get_children():
            self.tree.delete(item)

        for row in rows:
            risk = row.get("clinical_risk", "")
            risk_tag = ""
            if risk == "Low":
                risk_tag = "risk_low"
            elif risk == "Medium":
                risk_tag = "risk_medium"
            elif risk == "High":
                risk_tag = "risk_high"

            ts = row.get("timestamp", "")
            # Truncate the T+ timezone part for readability
            if ts and "T" in ts:
                ts_display = ts.replace("T", " ").replace("Z", "")
                if len(ts_display) > 19:
                    ts_display = ts_display[:19]

            values = (
                ts_display,
                self._fmt(row.get("heart_rate")),
                self._fmt(row.get("spo2")),
                self._fmt(row.get("respiratory_rate"), dec=1),
                self._fmt(row.get("temperature_c"), dec=1),
                row.get("acvpu_code") or "-",
                self._fmt(row.get("news2_total")),
                risk or "-",
            )
            self.tree.insert("", "end", iid=str(row["id"]), values=values, tags=(risk_tag,))

    @staticmethod
    def _fmt(val, dec=0):
        """Format a value, returning '-' for None."""
        if val is None:
            return "-"
        if dec:
            return f"{val:.{dec}f}"
        return str(val)

    def prev_page(self):
        self.offset = max(0, self.offset - self.PAGE_SIZE)
        self.load_page()

    def next_page(self):
        self.offset += self.PAGE_SIZE
        self.load_page()

    # ------------------------------------------------------------------
    # Export
    # ------------------------------------------------------------------
    def _get_all_rows(self):
        since = self.since_var.get().strip() or None
        until = self.until_var.get().strip() or None
        return self.db.query_readings(
            limit=10000, offset=0, since=since, until=until)

    def export_json(self):
        rows = self._get_all_rows()
        filename = f"news2_export_{datetime.now():%Y%m%d_%H%M%S}.json"
        with open(filename, "w") as f:
            json.dump(rows, f, indent=2, ensure_ascii=False)
        self._show_export_status(f"Exported {len(rows)} rows → {filename}")

    def export_csv(self):
        rows = self._get_all_rows()
        if not rows:
            self._show_export_status("No data to export")
            return

        filename = f"news2_export_{datetime.now():%Y%m%d_%H%M%S}.csv"
        with open(filename, "w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=rows[0].keys())
            writer.writeheader()
            writer.writerows(rows)
        self._show_export_status(f"Exported {len(rows)} rows → {filename}")

    def _show_export_status(self, msg):
        self.export_status.configure(text=msg)
        self.after(4000, lambda: self.export_status.configure(text=""))

    # ------------------------------------------------------------------
    # Delete
    # ------------------------------------------------------------------
    def delete_selected(self):
        """Delete selected rows after confirmation."""
        selected = self.tree.selection()
        if not selected:
            return
        self._confirm_delete(selected)

    def _confirm_delete(self, selected_iids):
        """Show confirmation dialog before deleting rows."""
        dlg = tk.Toplevel(self, bg=COLORS["bg"])
        dlg.title("Delete Selected Rows")
        dlg.geometry("420x220")
        dlg.resizable(False, False)
        dlg.transient(self)

        count = len(selected_iids)
        tk.Label(dlg, text="⚠ Delete Rows", font=(FONT_DISPLAY, 12, "bold"),
                 fg=COLORS["score3_ink"], bg=COLORS["bg"]).pack(pady=(16, 8))
        tk.Label(dlg, text=f"You have selected {count} row{'s' if count != 1 else ''}.\n"
                 f"This will permanently delete {'them' if count > 1 else 'it'} from the database.",
                 font=(FONT_BODY, 10), fg=COLORS["ink_muted"],
                 bg=COLORS["bg"], justify="center").pack()
        tk.Label(dlg, text="This action cannot be undone.",
                 font=(FONT_BODY, 10, "bold"), fg=COLORS["score3_ink"],
                 bg=COLORS["bg"]).pack(pady=(4, 0))

        btn_row = tk.Frame(dlg, bg=COLORS["bg"])
        btn_row.pack(pady=(14, 0))

        def do_delete():
            ids = [int(iid) for iid in selected_iids]
            self.db.delete_readings(ids)
            count_deleted = len(ids)
            dlg.destroy()
            self.offset = 0
            self.load_page()
            self.delete_status.configure(
                text=f"✓ Deleted {count_deleted} row{'s' if count_deleted != 1 else ''}")
            self.after(4000, lambda: self.delete_status.configure(text=""))

        FlatButton(btn_row, "Delete", command=do_delete,
                   kind="danger").pack(side="left", padx=4)
        FlatButton(btn_row, "Cancel", command=dlg.destroy, kind="ghost").pack(
            side="left", padx=4)

        dlg.bind("<Escape>", lambda e: dlg.destroy())
        dlg.grab_set()
