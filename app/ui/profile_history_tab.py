"""Profile History tab — tabular view of all saved patient profiles.

Each row shows key fields with an *Edit* button that loads the profile into
the Risk Profile tab for updating.
"""

import tkinter as tk
from tkinter import ttk
import json

from app.ui.theme import COLORS, FONT_BODY, FONT_MONO, FONT_DISPLAY
from app.ui.widgets import FlatButton, make_card


class ProfileHistoryTab(ttk.Frame):
    """Notebook tab showing all patient profiles in a sortable table.

    Clicking *Edit* on any row loads that profile into the Risk Profile tab
    and switches to it so the user can update and re-save.
    """

    def __init__(self, parent, db, risk_factors_tab):
        super().__init__(parent)
        self.db = db
        self._risk_tab = risk_factors_tab  # for Edit → switch + load
        self.configure(style="Dashboard.TFrame")

        self._build_header()
        self._build_toolbar()
        self._build_tree()
        self._build_status()

        self.after(300, self._refresh)

    # ==================================================================
    # Header
    # ==================================================================
    def _build_header(self):
        header = tk.Frame(self, bg=COLORS["bg"])
        header.pack(fill="x", padx=20, pady=(16, 8))

        tk.Label(header, text="PROFILE HISTORY",
                 font=(FONT_MONO, 9, "bold"), fg=COLORS["primary"],
                 bg=COLORS["bg"]).pack(anchor="w")
        tk.Label(header, text="Saved Patient Profiles",
                 font=(FONT_DISPLAY, 18, "bold"), fg=COLORS["ink"],
                 bg=COLORS["bg"]).pack(anchor="w")
        tk.Label(header,
            text="Click Edit to load a profile into the Risk Profile tab for updating.  "
                 "Each save creates a new record — previous versions are preserved.",
            font=(FONT_BODY, 9), fg=COLORS["ink_muted"],
            bg=COLORS["bg"], anchor="w", justify="left", wraplength=700
        ).pack(fill="x", pady=(4, 0))

        tk.Frame(self, bg=COLORS["ink"], height=2).pack(
            fill="x", padx=20, pady=(4, 12))

    # ==================================================================
    # Toolbar
    # ==================================================================
    def _build_toolbar(self):
        bar = tk.Frame(self, bg=COLORS["bg"])
        bar.pack(fill="x", padx=20, pady=(0, 6))

        FlatButton(bar, "Refresh", command=self._refresh,
                   kind="secondary").pack(side="left", padx=(0, 8))
        FlatButton(bar, "New Profile", command=self._new_profile,
                   kind="primary").pack(side="left")

        self._count_lbl = tk.Label(bar, text="",
                                   font=(FONT_BODY, 9),
                                   fg=COLORS["ink_muted"],
                                   bg=COLORS["bg"])
        self._count_lbl.pack(side="right")

    # ==================================================================
    # Treeview
    # ==================================================================
    def _build_tree(self):
        outer, inner = make_card(self, None)
        outer.pack(fill="both", expand=True, padx=20, pady=(0, 10))

        # Columns
        columns = ("id", "timestamp", "age", "sex", "bmi",
                   "smoking", "conditions", "edit")
        self._tree = ttk.Treeview(inner, columns=columns, show="headings",
                                  selectmode="browse", height=12)

        # Column config
        col_config = {
            "id":         ("ID",        40,  "center"),
            "timestamp":  ("Saved",    140,  "w"),
            "age":        ("Age",       50,  "center"),
            "sex":        ("Sex",       70,  "center"),
            "bmi":        ("BMI",       60,  "center"),
            "smoking":    ("Smoking",   80,  "center"),
            "conditions": ("Conditions", 200, "w"),
            "edit":       ("",          70,  "center"),
        }
        for col, (heading, width, anchor) in col_config.items():
            self._tree.heading(col, text=heading)
            self._tree.column(col, width=width, anchor=anchor, minwidth=width)

        # Scrollbar
        vsb = ttk.Scrollbar(inner, orient="vertical",
                            command=self._tree.yview)
        self._tree.configure(yscrollcommand=vsb.set)
        self._tree.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")

        # Style tags
        self._tree.tag_configure("even", background=COLORS["field_bg"])
        self._tree.tag_configure("odd",  background=COLORS["surface"])

        # Bind double-click → edit
        self._tree.bind("<Double-1>", self._on_double_click)

    # ==================================================================
    # Status
    # ==================================================================
    def _build_status(self):
        self._status_lbl = tk.Label(self, text="",
                                    font=(FONT_BODY, 8),
                                    fg=COLORS["ink_muted"],
                                    bg=COLORS["bg"], anchor="w")
        self._status_lbl.pack(fill="x", padx=20, pady=(0, 12))

    # ==================================================================
    # Data loading
    # ==================================================================
    def _refresh(self):
        """Reload all profiles from the database."""
        if self.db is None:
            return

        # Clear existing
        for item in self._tree.get_children():
            self._tree.delete(item)

        profiles = self.db.get_all_patient_profiles(limit=200)
        for i, p in enumerate(profiles):
            pid = p.get("id", "?")
            ts = (p.get("timestamp") or "unknown")[:16].replace("T", " ")
            age = str(p.get("age") or p.get("age", "-"))
            sex = p.get("sex") or "-"
            bmi = f"{p['bmi']:.1f}" if p.get("bmi") else "-"
            smoking = p.get("smoking_status") or "-"

            # Conditions summary
            try:
                conds = json.loads(p.get("medical_conditions") or "[]")
            except (json.JSONDecodeError, TypeError):
                conds = []
            cond_str = ", ".join(conds) if conds else "—"

            tag = "even" if i % 2 == 0 else "odd"
            self._tree.insert("", "end",
                              iid=str(pid),
                              values=(pid, ts, age, sex, bmi,
                                      smoking, cond_str, "✎ Edit"),
                              tags=(tag,))

        count = len(profiles)
        self._count_lbl.config(text=f"{count} profile{'s' if count != 1 else ''}")
        self._status_lbl.config(
            text=f"Showing {count} saved profile{'s' if count != 1 else ''}.",
            fg=COLORS["ink_muted"])

    def _edit_profile(self, profile_id):
        """Load a profile into the Risk Factors tab and switch to it."""
        if self._risk_tab is None:
            return

        success = self._risk_tab.load_by_id(int(profile_id))
        if success:
            # Switch to the Risk Profile tab
            notebook = self.master  # parent is the ttk.Notebook
            notebook.select(self._risk_tab)
        else:
            self._status_lbl.config(
                text=f"Profile #{profile_id} not found in database.",
                fg=COLORS["score3_ink"])

    def _new_profile(self):
        """Clear the Risk Profile form and switch to it."""
        if self._risk_tab is None:
            return
        self._risk_tab._clear_form()
        notebook = self.master
        notebook.select(self._risk_tab)

    def _on_double_click(self, event):
        """Double-click a row to edit."""
        sel = self._tree.selection()
        if sel:
            self._edit_profile(sel[0])

    # ------------------------------------------------------------------
    # Make the "Edit" text in the last column clickable
    # ------------------------------------------------------------------
    def _on_tree_click(self, event):
        """Detect clicks on the Edit column."""
        region = self._tree.identify_region(event.x, event.y)
        if region != "cell":
            return

        column = self._tree.identify_column(event.x)
        # Column "#8" is the Edit column (1-indexed by tk)
        if column == "#8":
            item = self._tree.identify_row(event.y)
            if item:
                self._edit_profile(item)

    # ------------------------------------------------------------------
    # Override pack to bind the tree click handler after widget is mapped
    # ------------------------------------------------------------------
    def pack(self, *args, **kwargs):
        super().pack(*args, **kwargs)
        # Bind single-click on the tree for Edit column detection
        self._tree.bind("<ButtonRelease-1>", self._on_tree_click)
