"""Patient Risk Profile tab — demographics, measurements, and risk factors.

Captures static cardiovascular risk factors that complement the real-time
PPG-derived metrics in the Cardiovascular tab.  Data persists in the SQLite
database and can be updated at any time.
"""

import tkinter as tk
from tkinter import ttk
import json
import time

from app.ui.theme import COLORS, FONT_BODY, FONT_MONO, FONT_DISPLAY
from app.ui.widgets import (FlatButton, make_card, ScrollableTab, tab_header)


# ---------------------------------------------------------------------------
# Dropdown options
# ---------------------------------------------------------------------------
SEX_OPTIONS = ["", "Male", "Female", "Other"]

SMOKING_OPTIONS = ["", "Never", "Former", "Current"]

ALCOHOL_OPTIONS = ["", "None", "Light (1-2 drinks/week)",
                   "Moderate (3-7 drinks/week)", "Heavy (8+ drinks/week)"]

CONDITION_OPTIONS = [
    "Hypertension",
    "Diabetes (Type 2)",
    "Diabetes (Type 1)",
    "Family history of CVD",
    "Obesity",
    "Dyslipidemia",
    "Smoking-related disease",
    "Chronic kidney disease",
    "Atrial fibrillation",
    "Previous MI / Stroke",
]


class RiskFactorsTab(ScrollableTab):
    """Notebook tab for patient demographics, measurements, and risk factors.

    Stores each save as a new row (full audit trail).  The *Load Last* button
    restores the most recent entry for editing.
    """

    def __init__(self, parent, registry, db=None):
        super().__init__(parent)
        self.registry = registry
        self.db = db

        # --- Entry variable storage ---
        self._vars = {}           # key → tk.StringVar
        self._check_vars = {}     # condition_name → tk.BooleanVar
        self._notes = None        # tk.Text widget
        self._bmi_lbl = None      # auto-calc label

        self._build_header()
        self._build_demographics_panel()
        self._build_physical_panel()
        self._build_lipid_panel()
        self._build_glucose_panel()
        self._build_lifestyle_panel()
        self._build_medical_history_panel()
        self._build_notes_panel()
        self._build_action_bar()
        self._build_status()

    # ==================================================================
    # Scroll area (same pattern as CardiovascularTab)
    # ==================================================================
    # ==================================================================
    # Header
    # ==================================================================
    def _build_header(self):
        tab_header(self.body, 'PATIENT RISK PROFILE', 'Cardiovascular Risk Factor Assessment',
                   desc='Record and track patient demographics, physical measurements, lipid panel, glucose, lifestyle factors, and medical history.  Each save creates a timestamped record for audit.')
    # ==================================================================
    # Section builders
    # ==================================================================
    def _make_field(self, parent, label, row, col, width=10, unit=None,
                    placeholder=None, key=None, trace_cb=None):
        """Create a labelled Entry field in a grid.

        Returns the StringVar so callers can attach traces or read values.
        """
        field_frame = tk.Frame(parent, bg=COLORS["surface"])
        field_frame.grid(row=row, column=col, sticky="w", padx=(0, 12),
                         pady=4)

        tk.Label(field_frame, text=label,
                 font=(FONT_MONO, 8, "bold"), fg=COLORS["ink_muted"],
                 bg=COLORS["surface"]).pack(anchor="w")

        var = tk.StringVar()
        if key:
            self._vars[key] = var

        entry = tk.Entry(field_frame, textvariable=var, width=width,
                         font=(FONT_BODY, 12),
                         bg=COLORS["field_bg"], fg=COLORS["ink"],
                         relief="flat", highlightthickness=1,
                         highlightbackground=COLORS["border"],
                         highlightcolor=COLORS["primary"])
        entry.pack(side="left", pady=(2, 0))

        if unit:
            tk.Label(field_frame, text=f" {unit}",
                     font=(FONT_BODY, 9), fg=COLORS["ink_muted"],
                     bg=COLORS["surface"]).pack(side="left", padx=(4, 0))

        if placeholder:
            self._set_placeholder(entry, placeholder)

        if trace_cb:
            var.trace_add("write", trace_cb)

        return var

    def _make_combo(self, parent, label, row, col, options, key=None,
                    width=22):
        """Create a labelled Combobox in a grid."""
        field_frame = tk.Frame(parent, bg=COLORS["surface"])
        field_frame.grid(row=row, column=col, sticky="w", padx=(0, 12),
                         pady=4)

        tk.Label(field_frame, text=label,
                 font=(FONT_MONO, 8, "bold"), fg=COLORS["ink_muted"],
                 bg=COLORS["surface"]).pack(anchor="w")

        var = tk.StringVar()
        if key:
            self._vars[key] = var

        combo = ttk.Combobox(field_frame, textvariable=var, values=options,
                             state="readonly", width=width,
                             font=(FONT_BODY, 12))
        combo.pack(pady=(2, 0))
        combo.set(options[0] if options else "")

        return var

    def _make_checkbutton(self, parent, text, row, col):
        """Create a styled Checkbutton with BooleanVar tracking."""
        var = tk.BooleanVar(value=False)
        self._check_vars[text] = var

        cb = tk.Checkbutton(parent, text=text, variable=var,
                            font=(FONT_BODY, 10),
                            bg=COLORS["surface"], fg=COLORS["ink"],
                            activebackground=COLORS["surface"],
                            activeforeground=COLORS["primary"],
                            selectcolor=COLORS["surface"],
                            relief="flat", anchor="w")
        cb.grid(row=row, column=col, sticky="w", padx=(0, 16), pady=3)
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
    # 1. Demographics
    # ==================================================================
    def _build_demographics_panel(self):
        outer, inner = make_card(self._inner, "Demographics")
        outer.pack(fill="x", padx=20, pady=(0, 10))

        grid = tk.Frame(inner, bg=COLORS["surface"])
        grid.pack(fill="x")

        self._make_field(grid, "Age", 0, 0, width=6, unit="years",
                         key="age", placeholder="e.g. 55")
        self._make_combo(grid, "Sex", 0, 1, SEX_OPTIONS, key="sex")

    # ==================================================================
    # 2. Physical Measurements (with auto-calc BMI)
    # ==================================================================
    def _build_physical_panel(self):
        outer, inner = make_card(self._inner, "Physical Measurements")
        outer.pack(fill="x", padx=20, pady=(0, 10))

        desc = tk.Label(inner,
            text="Height and weight are used to auto-calculate BMI.",
            font=(FONT_BODY, 8), fg=COLORS["ink_muted"],
            bg=COLORS["surface"], anchor="w", justify="left")
        desc.pack(fill="x", pady=(0, 8))

        grid = tk.Frame(inner, bg=COLORS["surface"])
        grid.pack(fill="x")

        self._make_field(grid, "Height", 0, 0, width=8, unit="cm",
                         key="height_cm", placeholder="e.g. 170",
                         trace_cb=lambda *_: self._compute_bmi())
        self._make_field(grid, "Weight", 0, 1, width=8, unit="kg",
                         key="weight_kg", placeholder="e.g. 70",
                         trace_cb=lambda *_: self._compute_bmi())

        # BMI display (auto-computed)
        bmi_frame = tk.Frame(grid, bg=COLORS["surface"])
        bmi_frame.grid(row=0, column=2, sticky="w", padx=(8, 0), pady=4)

        tk.Label(bmi_frame, text="BMI",
                 font=(FONT_MONO, 8, "bold"), fg=COLORS["ink_muted"],
                 bg=COLORS["surface"]).pack(anchor="w")

        bmi_val_frame = tk.Frame(bmi_frame, bg=COLORS["surface"])
        bmi_val_frame.pack(fill="x")

        self._bmi_lbl = tk.Label(bmi_val_frame, text="—",
                                 font=(FONT_DISPLAY, 24, "bold"),
                                 fg=COLORS["ink_muted"], bg=COLORS["surface"])
        self._bmi_lbl.pack(side="left")

        tk.Label(bmi_val_frame, text=" kg/m²",
                 font=(FONT_BODY, 9), fg=COLORS["ink_muted"],
                 bg=COLORS["surface"]).pack(side="left", padx=(2, 0),
                                            pady=(8, 0))

        self._bmi_category_lbl = tk.Label(bmi_frame, text="",
                                          font=(FONT_BODY, 8),
                                          fg=COLORS["ink_muted"],
                                          bg=COLORS["surface"],
                                          anchor="w")
        self._bmi_category_lbl.pack(fill="x")

        # Waist circumference (row 1)
        self._make_field(grid, "Waist", 1, 0, width=8, unit="cm",
                         key="waist_cm", placeholder="e.g. 90")

    def _compute_bmi(self):
        """Auto-calculate BMI from height/weight fields."""
        h = self._vars.get("height_cm")
        w = self._vars.get("weight_kg")
        if not h or not w:
            return

        try:
            height_m = float(h.get()) / 100.0
            weight = float(w.get())
        except (ValueError, AttributeError):
            return

        if height_m <= 0 or weight <= 0:
            return

        bmi = weight / (height_m ** 2)
        self._bmi_lbl.config(text=f"{bmi:.1f}", fg=COLORS["ink"])

        # Category
        if bmi < 18.5:
            cat, col = "Underweight", COLORS["score1_ink"]
        elif bmi < 25:
            cat, col = "Normal weight", COLORS["score0_ink"]
        elif bmi < 30:
            cat, col = "Overweight", COLORS["score2_ink"]
        else:
            cat, col = "Obese", COLORS["score3_ink"]
        self._bmi_category_lbl.config(text=cat, fg=col)

    # ==================================================================
    # 3. Lipid Panel
    # ==================================================================
    def _build_lipid_panel(self):
        outer, inner = make_card(self._inner, "Lipid Panel")
        outer.pack(fill="x", padx=20, pady=(0, 10))

        desc = tk.Label(inner,
            text="All values in mmol/L.  To convert from mg/dL: divide by 38.67 "
                 "(cholesterol) or 88.57 (triglycerides).",
            font=(FONT_BODY, 8), fg=COLORS["ink_muted"],
            bg=COLORS["surface"], anchor="w", justify="left")
        desc.pack(fill="x", pady=(0, 8))

        grid = tk.Frame(inner, bg=COLORS["surface"])
        grid.pack(fill="x")

        self._make_field(grid, "Total Cholesterol", 0, 0, width=8,
                         unit="mmol/L", key="total_cholesterol",
                         placeholder="e.g. 5.2")
        self._make_field(grid, "LDL Cholesterol", 0, 1, width=8,
                         unit="mmol/L", key="ldl_cholesterol",
                         placeholder="e.g. 3.0")
        self._make_field(grid, "HDL Cholesterol", 0, 2, width=8,
                         unit="mmol/L", key="hdl_cholesterol",
                         placeholder="e.g. 1.2")
        self._make_field(grid, "Triglycerides", 0, 3, width=8,
                         unit="mmol/L", key="triglycerides",
                         placeholder="e.g. 1.8")

    # ==================================================================
    # 4. Blood Glucose
    # ==================================================================
    def _build_glucose_panel(self):
        outer, inner = make_card(self._inner, "Blood Glucose")
        outer.pack(fill="x", padx=20, pady=(0, 10))

        grid = tk.Frame(inner, bg=COLORS["surface"])
        grid.pack(fill="x")

        self._make_field(grid, "Fasting Glucose", 0, 0, width=8,
                         unit="mmol/L", key="fasting_glucose",
                         placeholder="e.g. 5.4")
        self._make_field(grid, "HbA1c", 0, 1, width=8,
                         unit="%", key="hba1c",
                         placeholder="e.g. 5.7")

    # ==================================================================
    # 5. Lifestyle Factors
    # ==================================================================
    def _build_lifestyle_panel(self):
        outer, inner = make_card(self._inner, "Lifestyle Factors")
        outer.pack(fill="x", padx=20, pady=(0, 10))

        grid = tk.Frame(inner, bg=COLORS["surface"])
        grid.pack(fill="x")

        self._make_combo(grid, "Smoking Status", 0, 0, SMOKING_OPTIONS,
                         key="smoking_status", width=24)
        self._make_combo(grid, "Alcohol Consumption", 0, 1,
                         ALCOHOL_OPTIONS, key="alcohol_consumption",
                         width=32)
        self._make_field(grid, "Exercise", 0, 2, width=5,
                         unit="days/week", key="exercise_days_per_week",
                         placeholder="0-7")

    # ==================================================================
    # 6. Medical History (checkboxes)
    # ==================================================================
    def _build_medical_history_panel(self):
        outer, inner = make_card(self._inner, "Medical History")
        outer.pack(fill="x", padx=20, pady=(0, 10))

        desc = tk.Label(inner,
            text="Check all conditions that apply to this patient.",
            font=(FONT_BODY, 8), fg=COLORS["ink_muted"],
            bg=COLORS["surface"], anchor="w", justify="left")
        desc.pack(fill="x", pady=(0, 8))

        grid = tk.Frame(inner, bg=COLORS["surface"])
        grid.pack(fill="x")

        num_cols = 2
        for i, cond in enumerate(CONDITION_OPTIONS):
            row = i // num_cols
            col = i % num_cols
            self._make_checkbutton(grid, cond, row, col)

    # ==================================================================
    # 7. Notes
    # ==================================================================
    def _build_notes_panel(self):
        outer, inner = make_card(self._inner, "Additional Notes")
        outer.pack(fill="x", padx=20, pady=(0, 10))

        self._notes = tk.Text(inner, height=3, width=60,
                              font=(FONT_BODY, 11),
                              bg=COLORS["field_bg"], fg=COLORS["ink"],
                              relief="flat", highlightthickness=1,
                              highlightbackground=COLORS["border"],
                              highlightcolor=COLORS["primary"],
                              wrap="word", padx=8, pady=8)
        self._notes.pack(fill="x")

    # ==================================================================
    # 8. Action bar (Save / Load / Clear)
    # ==================================================================
    def _build_action_bar(self):
        bar = tk.Frame(self._inner, bg=COLORS["bg"])
        bar.pack(fill="x", padx=20, pady=(4, 2))

        FlatButton(bar, "Save Profile", command=self._save_profile,
                   kind="primary").pack(side="left", padx=(0, 8))
        FlatButton(bar, "Load Last", command=self._load_last,
                   kind="secondary").pack(side="left", padx=(0, 8))
        FlatButton(bar, "Clear Form", command=self._clear_form,
                   kind="ghost").pack(side="left")

    # ==================================================================
    # 9. Status label
    # ==================================================================
    def _build_status(self):
        self._status_lbl = tk.Label(self._inner, text="Ready — no data loaded.",
                                    font=(FONT_BODY, 8),
                                    fg=COLORS["ink_muted"],
                                    bg=COLORS["bg"], anchor="w")
        self._status_lbl.pack(fill="x", padx=20, pady=(0, 16))

    # ==================================================================
    # Actions
    # ==================================================================
    def _save_profile(self):
        """Read all fields, compute BMI, insert into database."""
        if self.db is None:
            self._status_lbl.config(
                text="No database connected — cannot save.",
                fg=COLORS["score3_ink"])
            return

        # Collect entry field values
        data = {}
        for key, var in self._vars.items():
            val = var.get().strip()
            if val == "":
                continue  # skip empty fields → NULL

            # Type conversion for numeric fields
            if key in ("age", "exercise_days_per_week"):
                try:
                    data[key] = int(val)
                except ValueError:
                    continue
            elif key in ("height_cm", "weight_kg", "waist_cm",
                         "total_cholesterol", "ldl_cholesterol",
                         "hdl_cholesterol", "triglycerides",
                         "fasting_glucose", "hba1c"):
                try:
                    data[key] = float(val)
                except ValueError:
                    continue
            else:
                data[key] = val

        # Compute BMI from height/weight
        if "height_cm" in data and "weight_kg" in data:
            try:
                h_m = data["height_cm"] / 100.0
                if h_m > 0:
                    data["bmi"] = round(data["weight_kg"] / (h_m ** 2), 1)
            except (KeyError, ZeroDivisionError):
                pass

        # Collect medical conditions
        conditions = [name for name, var in self._check_vars.items()
                      if var.get()]
        if conditions:
            data["medical_conditions"] = json.dumps(conditions)

        # Collect notes
        if self._notes:
            notes_text = self._notes.get("1.0", "end-1c").strip()
            if notes_text:
                data["notes"] = notes_text

        if not data:
            self._status_lbl.config(
                text="No data entered — nothing to save.",
                fg=COLORS["ink_muted"])
            return

        try:
            row_id = self.db.insert_patient_profile(**data)
            ts = time.strftime("%Y-%m-%d %H:%M:%S")
            self._status_lbl.config(
                text=f"✓ Profile saved (record #{row_id}) at {ts}",
                fg=COLORS["score0_ink"])
        except Exception as e:
            self._status_lbl.config(
                text=f"Save failed: {e}",
                fg=COLORS["score3_ink"])

    def load_by_id(self, profile_id):
        """Load a specific profile by its database ID (called from History tab)."""
        if self.db is None:
            return False

        profile = self.db.get_patient_profile_by_id(profile_id)
        if profile is None:
            return False

        self._populate_from_dict(profile)
        ts = profile.get("timestamp", "unknown")[:19].replace("T", " ")
        self._status_lbl.config(
            text=f"✓ Loaded record #{profile_id} from {ts} (edit mode)",
            fg=COLORS["ink"])
        return True

    def _load_last(self):
        """Load the most recent profile from the database."""
        if self.db is None:
            self._status_lbl.config(
                text="No database connected — cannot load.",
                fg=COLORS["score3_ink"])
            return

        profile = self.db.get_latest_patient_profile()
        if profile is None:
            self._status_lbl.config(
                text="No saved profiles found in database.",
                fg=COLORS["ink_muted"])
            return

        self._populate_from_dict(profile)
        ts = profile.get("timestamp", "unknown")[:19].replace("T", " ")
        rid = profile.get("id", "?")
        self._status_lbl.config(
            text=f"✓ Loaded record #{rid} from {ts}",
            fg=COLORS["ink"])

    def _populate_from_dict(self, profile):
        """Fill all form fields from a profile dict (shared by _load_last and load_by_id)."""
        for key, var in self._vars.items():
            val = profile.get(key)
            if val is not None:
                var.set(str(val))
            else:
                var.set("")

        med_raw = profile.get("medical_conditions")
        if med_raw:
            try:
                conditions = json.loads(med_raw)
            except (json.JSONDecodeError, TypeError):
                conditions = []
        else:
            conditions = []

        for name, var in self._check_vars.items():
            var.set(name in conditions)

        if self._notes:
            self._notes.delete("1.0", "end")
            note_text = profile.get("notes") or ""
            self._notes.insert("1.0", note_text)

        self._compute_bmi()

    def _clear_form(self):
        """Reset all fields to defaults."""
        for var in self._vars.values():
            var.set("")
        for var in self._check_vars.values():
            var.set(False)
        if self._notes:
            self._notes.delete("1.0", "end")
        self._bmi_lbl.config(text="—", fg=COLORS["ink_muted"])
        self._bmi_category_lbl.config(text="")
        self._status_lbl.config(text="Form cleared.",
                                fg=COLORS["ink_muted"])
