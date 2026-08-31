"""Data Import tab — drag-and-drop CSV upload for non-technical users.

Provides a simple GUI to upload CSV files into any NEWS2+ database table.
Auto-detects the target table from column names, shows a preview of the
first 5 rows before importing, and reports results with error details.

Works like a file upload wizard — no CLI or SQL knowledge needed.
"""

import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import os
import csv
import threading

from app.ui.theme import COLORS, FONT_BODY, FONT_MONO, FONT_DISPLAY
from app.ui.widgets import FlatButton, make_card
from app.utils.data_importer import import_csv, detect_table, TABLE_SCHEMAS


class DataImportTab(ttk.Frame):
    """Notebook tab: CSV file upload wizard for the NEWS2+ database."""

    def __init__(self, parent, db):
        super().__init__(parent)
        self.db = db
        self.configure(style="Dashboard.TFrame")

        self._csv_path = None
        self._csv_columns = []
        self._csv_rows = []
        self._detected_table = None
        self._importing = False

        self._build_ui()

    # ==================================================================
    # UI layout
    # ==================================================================

    def _build_ui(self):
        # Header
        header = tk.Frame(self, bg=COLORS["bg"])
        header.pack(fill="x", padx=24, pady=(16, 8))

        tk.Label(header, text="DATA IMPORT",
                 font=(FONT_MONO, 9, "bold"), fg=COLORS["primary"],
                 bg=COLORS["bg"]).pack(anchor="w")
        tk.Label(header, text="Upload CSV Data",
                 font=(FONT_DISPLAY, 18, "bold"), fg=COLORS["ink"],
                 bg=COLORS["bg"]).pack(anchor="w")
        tk.Label(header, text="Import synthetic or exported data into the "
                 "database. No CLI or SQL required.",
                 font=(FONT_BODY, 9), fg=COLORS["ink_muted"],
                 bg=COLORS["bg"]).pack(anchor="w", pady=(2, 0))
        tk.Frame(self, bg=COLORS["ink"], height=2).pack(
            fill="x", padx=24, pady=(8, 14))

        # --- Step 1: File selection ---
        outer1, inner1 = make_card(self, "Step 1 — Select CSV File")
        outer1.pack(fill="x", padx=24, pady=(0, 10))

        row1 = tk.Frame(inner1, bg=COLORS["surface"])
        row1.pack(fill="x", pady=(4, 8))

        self._file_btn = FlatButton(row1, "Browse…", self._browse_file,
                                     kind="primary")
        self._file_btn.pack(side="left", padx=(0, 12))

        self._file_lbl = tk.Label(
            row1, text="No file selected",
            font=(FONT_BODY, 10), fg=COLORS["ink_muted"],
            bg=COLORS["surface"], anchor="w")
        self._file_lbl.pack(side="left", fill="x", expand=True)

        self._auto_btn = FlatButton(
            row1, "Generate Test Data", self._generate_test_data,
            kind="ghost")
        self._auto_btn.pack(side="right")

        # File info summary
        self._file_info = tk.Label(
            inner1, text="", font=(FONT_MONO, 9),
            fg=COLORS["ink_muted"], bg=COLORS["surface"],
            anchor="w", justify="left")
        self._file_info.pack(fill="x", pady=(0, 4))

        # --- Step 2: Target table ---
        outer2, inner2 = make_card(self, "Step 2 — Target Table")
        outer2.pack(fill="x", padx=24, pady=(0, 10))

        row2 = tk.Frame(inner2, bg=COLORS["surface"])
        row2.pack(fill="x", pady=(4, 4))

        tk.Label(row2, text="Import into:", font=(FONT_BODY, 10),
                 fg=COLORS["ink"], bg=COLORS["surface"]).pack(
            side="left", padx=(0, 10))

        self._table_var = tk.StringVar(value="auto")
        self._table_combo = ttk.Combobox(
            row2, textvariable=self._table_var,
            values=["auto (detect from columns)"] +
                   list(TABLE_SCHEMAS.keys()),
            state="readonly", width=32, font=(FONT_BODY, 10))
        self._table_combo.pack(side="left")
        self._table_combo.bind("<<ComboboxSelected>>", self._on_table_changed)

        self._table_info = tk.Label(
            inner2, text="", font=(FONT_BODY, 8),
            fg=COLORS["ink_muted"], bg=COLORS["surface"],
            anchor="w", justify="left")
        self._table_info.pack(fill="x", pady=(4, 0))

        # --- Step 3: Preview ---
        outer3, inner3 = make_card(self, "Step 3 — Preview & Import")
        outer3.pack(fill="both", expand=True, padx=24, pady=(0, 10))

        # Column mapping summary
        self._preview_info = tk.Label(
            inner3, text="Select a CSV file to preview its contents.",
            font=(FONT_BODY, 9), fg=COLORS["ink_muted"],
            bg=COLORS["surface"], anchor="w", justify="left")
        self._preview_info.pack(fill="x", pady=(4, 4))

        # Preview tree
        tree_frame = tk.Frame(inner3, bg=COLORS["surface"])
        tree_frame.pack(fill="both", expand=True, pady=(0, 8))

        self._tree = ttk.Treeview(tree_frame, show="headings", height=6)
        vsb = ttk.Scrollbar(tree_frame, orient="vertical",
                            command=self._tree.yview)
        hsb = ttk.Scrollbar(tree_frame, orient="horizontal",
                            command=self._tree.xview)
        self._tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)

        self._tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        tree_frame.grid_rowconfigure(0, weight=1)
        tree_frame.grid_columnconfigure(0, weight=1)

        # Import button + status
        btn_row = tk.Frame(inner3, bg=COLORS["surface"])
        btn_row.pack(fill="x")

        self._import_btn = FlatButton(
            btn_row, "Import into Database", self._do_import,
            kind="primary")
        self._import_btn.pack(side="left", padx=(0, 12))
        self._import_btn.configure(state="disabled")

        self._import_status = tk.Label(
            btn_row, text="",
            font=(FONT_BODY, 10), fg=COLORS["ink_muted"],
            bg=COLORS["surface"], anchor="w")
        self._import_status.pack(side="left", fill="x", expand=True)

        # Results area (collapsible)
        self._results_frame = tk.Frame(inner3, bg=COLORS["surface"])
        self._results_text = tk.Text(
            self._results_frame, height=4, font=(FONT_MONO, 9),
            fg=COLORS["ink"], bg=COLORS["field_bg"],
            relief="solid", borderwidth=1,
            state="disabled", wrap="word")
        self._results_text.pack(fill="x")

    # ==================================================================
    # Step 1: File selection
    # ==================================================================

    def _browse_file(self):
        """Open a file dialog and load the selected CSV."""
        path = filedialog.askopenfilename(
            title="Select CSV File",
            filetypes=[("CSV files", "*.csv"), ("All files", "*.*")],
        )
        if not path:
            return

        self._csv_path = path
        self._file_lbl.configure(
            text=os.path.basename(path), fg=COLORS["ink"])
        self._load_csv()

    def _load_csv(self):
        """Read the CSV file, detect the table, and show a preview."""
        if not self._csv_path:
            return

        try:
            with open(self._csv_path, "r", newline="", encoding="utf-8") as f:
                sample = f.read(8192)
                f.seek(0)
                try:
                    dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
                except csv.Error:
                    dialect = csv.excel

                reader = csv.DictReader(f, dialect=dialect)
                if reader.fieldnames is None:
                    raise ValueError("CSV has no header row")

                self._csv_columns = [c.strip() for c in reader.fieldnames]
                self._csv_rows = []
                for row in reader:
                    self._csv_rows.append({k.strip(): v for k, v in row.items()})
        except Exception as e:
            messagebox.showerror("CSV Error", f"Could not read CSV:\n{e}")
            self._reset_preview()
            return

        # Show file info
        size_kb = os.path.getsize(self._csv_path) / 1024
        self._file_info.configure(
            text=f"📄 {len(self._csv_rows)} rows × {len(self._csv_columns)} "
                 f"columns  |  {size_kb:.1f} KB  |  "
                 f"Columns: {', '.join(self._csv_columns[:8])}"
                 f"{'…' if len(self._csv_columns) > 8 else ''}")

        # Auto-detect table
        detected, score = detect_table(self._csv_columns)
        self._detected_table = detected

        if detected:
            self._table_var.set(f"auto (detect from columns)")
            matched = set(self._csv_columns) & set(
                TABLE_SCHEMAS[detected]["columns"])
            unmatched = set(self._csv_columns) - set(
                TABLE_SCHEMAS[detected]["columns"])
            self._table_info.configure(
                text=f"✓ Auto-detected: *{detected}* ({score} columns matched)  "
                     f"|  Matched: {', '.join(sorted(matched)[:6])}"
                     f"{'…' if len(matched) > 6 else ''}"
                     f"  |  Ignored: {', '.join(sorted(unmatched)[:4]) if unmatched else 'none'}",
                fg=COLORS["score0_ink"])
        else:
            self._table_info.configure(
                text="⚠ Could not auto-detect table. Please select one manually.",
                fg=COLORS["score2_ink"])

        # Update preview
        self._update_preview()
        self._import_btn.configure(state="normal")

    def _reset_preview(self):
        """Clear all preview state."""
        self._csv_path = None
        self._csv_columns = []
        self._csv_rows = []
        self._detected_table = None
        self._file_lbl.configure(text="No file selected",
                                  fg=COLORS["ink_muted"])
        self._file_info.configure(text="")
        self._table_info.configure(text="")
        self._table_var.set("auto (detect from columns)")
        self._import_btn.configure(state="disabled")
        self._import_status.configure(text="")
        self._results_frame.pack_forget()

        for col in self._tree["columns"]:
            self._tree.heading(col, text="")
        self._tree["columns"] = []
        for item in self._tree.get_children():
            self._tree.delete(item)
        self._preview_info.configure(
            text="Select a CSV file to preview its contents.")

    # ==================================================================
    # Step 2: Table selection
    # ==================================================================

    def _on_table_changed(self, event=None):
        """Update the table info when user selects a table manually."""
        val = self._table_var.get()
        if val.startswith("auto"):
            return
        if val in TABLE_SCHEMAS:
            known = TABLE_SCHEMAS[val]["columns"]
            matched = set(self._csv_columns) & set(known) if self._csv_columns else set()
            self._table_info.configure(
                text=f"Table: {val} ({len(known)} known columns)  "
                     f"|  CSV matches: {len(matched)}/{len(self._csv_columns)}",
                fg=COLORS["ink"])

    # ==================================================================
    # Step 3: Preview & Import
    # ==================================================================

    def _update_preview(self):
        """Populate the preview Treeview with the first 5 CSV rows."""
        # Clear existing
        for col in self._tree["columns"]:
            self._tree.heading(col, text="")
        self._tree["columns"] = []
        for item in self._tree.get_children():
            self._tree.delete(item)

        if not self._csv_columns:
            return

        # Set up columns
        self._tree["columns"] = self._csv_columns
        for col in self._csv_columns:
            self._tree.heading(col, text=col)
            self._tree.column(col, width=max(80, min(150, len(col) * 9)),
                              minwidth=60, anchor="center")

        # Show first 5 rows
        for row in self._csv_rows[:5]:
            values = [row.get(c, "") for c in self._csv_columns]
            self._tree.insert("", "end", values=values)

        self._preview_info.configure(
            text=f"Preview: first {min(5, len(self._csv_rows))} of "
                 f"{len(self._csv_rows)} rows  |  "
                 f"{len(self._csv_columns)} columns detected")

    def _do_import(self):
        """Run the import in a background thread."""
        if self._importing or not self._csv_path:
            return

        # Resolve target table
        val = self._table_var.get()
        if val.startswith("auto"):
            table_name = None  # will auto-detect
        else:
            table_name = val

        self._importing = True
        self._import_btn.configure(state="disabled", text="Importing…")
        self._import_status.configure(
            text="⏳ Importing data…", fg=COLORS["score1_ink"])
        self._results_frame.pack_forget()

        def run():
            result = import_csv(
                self.db, self._csv_path,
                table_name=table_name, auto_detect=(table_name is None),
                skip_existing_ids=True,
            )
            self.after(0, lambda: self._on_import_done(result))

        t = threading.Thread(target=run, daemon=True)
        t.start()

    def _on_import_done(self, result):
        """Update the UI after import completes."""
        self._importing = False
        self._import_btn.configure(state="normal", text="Import into Database")

        if "error" in result:
            self._import_status.configure(
                text=f"❌ {result['error']}", fg=COLORS["score3_ink"])
            return

        ok = result["rows_inserted"]
        total = result["rows_read"]
        errors = len(result["errors"])

        if errors == 0:
            self._import_status.configure(
                text=f"✅ Successfully imported {ok} of {total} rows "
                     f"into '{result['table']}'.",
                fg=COLORS["score0_ink"])
        else:
            self._import_status.configure(
                text=f"⚠️ Imported {ok}/{total} rows into "
                     f"'{result['table']}' — {errors} errors.",
                fg=COLORS["score2_ink"])

        # Show detailed results
        self._results_frame.pack(fill="x", pady=(8, 0))
        self._results_text.configure(state="normal")
        self._results_text.delete("1.0", "end")

        lines = [
            f"Import complete — {result['table']}\n",
            f"  Rows read:     {total}\n",
            f"  Rows inserted: {ok}\n",
            f"  ID cols dropped: {result.get('skipped_ids', 0)}\n",
        ]
        if errors:
            lines.append(f"\n  Errors ({errors}):\n")
            for err in result["errors"][:15]:
                lines.append(f"    • {err}\n")
            if len(result["errors"]) > 15:
                lines.append(f"    … and {len(result['errors']) - 15} more\n")

        for line in lines:
            self._results_text.insert("end", line)
        self._results_text.configure(state="disabled")

        # Suggest next steps
        if ok > 0:
            import_table = result["table"]
            if import_table in ("readings", "ppg_features", "risk_scores"):
                self._import_status.configure(
                    text=self._import_status.cget("text") +
                    "  |  Now check the relevant tab or ask the Telegram AI!")

    # ==================================================================
    # Quick test data generator
    # ==================================================================

    def _generate_test_data(self):
        """Generate synthetic test data and auto-import it."""
        from app.utils.data_importer import generate_test_data

        # Ask which tables
        tables_to_gen = messagebox.askyesno(
            "Generate Test Data",
            "This will generate synthetic readings, PPG features, "
            "risk scores, clinical events, food log, medicine log, "
            "and a patient profile — then import them all.\n\n"
            "Continue?")
        if not tables_to_gen:
            return

        self._import_status.configure(
            text="⏳ Generating test data…", fg=COLORS["score1_ink"])
        self.update()

        try:
            result = generate_test_data(self.db)
            self._import_status.configure(
                text=f"✅ Generated & imported {result['total_rows']} rows "
                     f"across {result['tables']} tables.",
                fg=COLORS["score0_ink"])
        except Exception as e:
            self._import_status.configure(
                text=f"❌ {e}", fg=COLORS["score3_ink"])
