"""ACVPU Consciousness Assessment tab — ported from conciousness.py.

Fits inside a ttk.Frame instead of being a standalone Tk window.
Emits on_assessment_complete(code, record) so the dashboard can react.
"""

import json
import tkinter as tk
from tkinter import ttk
from datetime import datetime, timezone

from app.ui.theme import (
    COLORS, FONT_DISPLAY, FONT_BODY, FONT_MONO,
    ACVPU_INFO, LADDER_ORDER, STACK_BREAKPOINT, COMPACT_BREAKPOINT,
    score_colors as _score_colors,
)
from app.ui.widgets import FlatButton, ToggleButton, make_card


class AcvpuPanel(ttk.Frame):
    """The full ACVPU assessment wizard, embedded in a notebook tab."""

    def __init__(self, parent, on_assessment_complete=None, **kwargs):
        super().__init__(parent, **kwargs)
        self.configure(style="Dashboard.TFrame")
        self.on_complete = on_assessment_complete

        # State (same as conciousness.py)
        self.baseline = "normal"
        self.history = []
        self.last_record = None
        self.toggle_buttons = []
        self.ladder_rows = {}
        self.active_buttons = []
        self._stacked = None
        self.compact = None
        self.current_wrap = 480

        self._build_scroll_container()
        self._build_layout()
        self.step_alert()

    # ------------------------------------------------------------------
    # Scroll-safe container
    # ------------------------------------------------------------------
    def _build_scroll_container(self):
        canvas_frame = tk.Frame(self, bg=COLORS["bg"])
        canvas_frame.pack(fill="both", expand=True)

        self.canvas = tk.Canvas(canvas_frame, bg=COLORS["bg"], highlightthickness=0)
        vscroll = ttk.Scrollbar(canvas_frame, orient="vertical",
                                command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=vscroll.set)
        vscroll.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)

        self.scroll_frame = tk.Frame(self.canvas, bg=COLORS["bg"])
        self.canvas_window = self.canvas.create_window(
            (0, 0), window=self.scroll_frame, anchor="nw")

        self.scroll_frame.bind(
            "<Configure>",
            lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))

        # Mouse-wheel scrolling
        self.canvas.bind_all("<MouseWheel>", self._on_mousewheel)
        self.canvas.bind_all("<Button-4>", lambda e: self.canvas.yview_scroll(-1, "units"))
        self.canvas.bind_all("<Button-5>", lambda e: self.canvas.yview_scroll(1, "units"))

    def _on_mousewheel(self, event):
        step = -1 if event.delta > 0 else 1
        self.canvas.yview_scroll(step, "units")

    # ------------------------------------------------------------------
    # Canvas resize handlers
    # ------------------------------------------------------------------
    def _on_canvas_resize(self, event):
        self.canvas.itemconfig(self.canvas_window, width=event.width)
        self._update_stacked(event.width)
        self._update_subtitle_wrap(event.width)
        self._update_content_wraplengths(event.width)

    def _update_stacked(self, content_width):
        available = content_width - 48
        self._place_columns(available < STACK_BREAKPOINT)

    def _update_subtitle_wrap(self, content_width):
        if not hasattr(self, "subtitle_lbl"):
            return
        if self._stacked:
            self.subtitle_lbl.configure(justify="left",
                                        wraplength=max(content_width - 60, 220))
            self.subtitle_lbl.pack_configure(side="top", anchor="w", pady=(4, 0))
        else:
            self.subtitle_lbl.configure(justify="right", wraplength=280)
            self.subtitle_lbl.pack_configure(side="right", anchor="e", pady=0)

    def _update_content_wraplengths(self, canvas_width):
        avail = canvas_width - 48
        left_w = avail if self._stacked else max(avail - 280, 240)
        wrap = max(left_w - 44, 180)
        self.current_wrap = wrap

        if self._question_label_exists():
            self.question_lbl.configure(wraplength=wrap)
        if hasattr(self, "result_desc"):
            self.result_desc.configure(wraplength=max(left_w - 150, 160))
        if hasattr(self, "disclaimer_lbl"):
            self.disclaimer_lbl.configure(wraplength=wrap)
        if hasattr(self, "chronic_question_lbl"):
            self.chronic_question_lbl.configure(wraplength=wrap)

        compact = left_w < COMPACT_BREAKPOINT
        if compact != self.compact:
            self.compact = compact
            self._layout_field_row()
            self._layout_result_top()
            self._layout_action_row()
            self._layout_button_group(self.active_buttons)

    def _question_label_exists(self):
        return hasattr(self, "question_lbl") and self.question_lbl.winfo_exists()

    # ------------------------------------------------------------------
    # Layout scaffold
    # ------------------------------------------------------------------
    def _build_layout(self):
        app = self.scroll_frame

        # Header
        header = tk.Frame(app, bg=COLORS["bg"])
        header.pack(fill="x", padx=24, pady=(18, 8))
        tk.Frame(app, bg=COLORS["border"], height=2).pack(fill="x", padx=24, pady=(0, 14))

        left_h = tk.Frame(header, bg=COLORS["bg"])
        left_h.pack(side="left", anchor="w")
        tk.Label(left_h, text="NEWS2 · CONSCIOUSNESS ASSESSMENT",
                 font=(FONT_MONO, 9, "bold"), fg=COLORS["primary"],
                 bg=COLORS["bg"]).pack(anchor="w")
        tk.Label(left_h, text="ACVPU",
                 font=(FONT_DISPLAY, 16, "bold"), fg=COLORS["ink"],
                 bg=COLORS["bg"]).pack(anchor="w")

        self.subtitle_lbl = tk.Label(
            header,
            text="Guided assessment for the ACVPU consciousness parameter, "
                 "with an editable JSON record.",
            font=(FONT_BODY, 10), fg=COLORS["ink_muted"], bg=COLORS["bg"],
            justify="right", wraplength=280)
        self.subtitle_lbl.pack(side="right", anchor="e")

        # Content grid
        self.grid_frame = tk.Frame(app, bg=COLORS["bg"])
        self.grid_frame.pack(fill="both", expand=True, padx=24, pady=(0, 20))
        self.grid_frame.grid_rowconfigure(0, weight=1)

        self.left_col = tk.Frame(self.grid_frame, bg=COLORS["bg"])
        self.right_col = tk.Frame(self.grid_frame, bg=COLORS["bg"])

        # Patient & Assessor card
        pa_outer, pa = make_card(self.left_col, "Patient & Assessor")
        pa_outer.pack(fill="x", pady=(0, 14))

        self.field_row = tk.Frame(pa, bg=COLORS["surface"])
        self.field_row.pack(fill="x")

        self._build_field("Patient name / ID", "e.g. Bed 12 · J. Okafor")
        self._build_field("Assessed by", "e.g. R. Chen, RN")

        self._layout_field_row()

        # Chronic confusion toggle
        self.chronic_question_lbl = tk.Label(
            pa,
            text="Does this patient have a known baseline of chronic "
                 "confusion (e.g. dementia)?",
            font=(FONT_BODY, 9, "bold"), fg=COLORS["ink_muted"],
            bg=COLORS["surface"], wraplength=520, justify="left", anchor="w")
        self.chronic_question_lbl.pack(fill="x", pady=(14, 6))

        toggle_row = tk.Frame(pa, bg=COLORS["surface"])
        toggle_row.pack(fill="x")
        t1 = ToggleButton(toggle_row, "No — usual baseline is normal", "normal",
                          self._set_baseline)
        t2 = ToggleButton(toggle_row, "Yes — known chronic confusion", "chronic",
                          self._set_baseline)
        t1.pack(side="left", fill="x", expand=True, padx=(0, 4))
        t2.pack(side="left", fill="x", expand=True, padx=(4, 0))
        self.toggle_buttons = [t1, t2]
        t1.set_active(True)

        # Assessment card
        assess_outer, assess = make_card(self.left_col, "Assessment")
        assess_outer.pack(fill="x", pady=(0, 14))
        self.step_area = tk.Frame(assess, bg=COLORS["surface"])
        self.step_area.pack(fill="both", expand=True)

        # Result card (hidden initially)
        self.result_outer, result = make_card(self.left_col, "Result")
        self.result_top = tk.Frame(result, bg=COLORS["surface"])
        self.result_top.pack(fill="x")

        self.result_badge = tk.Label(self.result_top, text="A",
                                     font=(FONT_DISPLAY, 24, "bold"), width=3, height=1)
        self.result_meta = tk.Frame(self.result_top, bg=COLORS["surface"])
        self.result_score_line = tk.Label(
            self.result_meta, text="Score 0 / 3", font=(FONT_MONO, 10),
            fg=COLORS["ink_muted"], bg=COLORS["surface"], anchor="w")
        self.result_score_line.pack(fill="x")
        self.result_desc = tk.Label(
            self.result_meta, text="Alert.", font=(FONT_BODY, 12, "bold"),
            fg=COLORS["ink"], bg=COLORS["surface"], anchor="w",
            justify="left", wraplength=420)
        self.result_desc.pack(fill="x", pady=(2, 0))
        self._layout_result_top()

        # JSON output
        self.json_output = tk.Text(
            result, height=9, font=(FONT_MONO, 10),
            bg=COLORS["json_bg"], fg=COLORS["json_text"],
            relief="flat", padx=14, pady=12, wrap="none",
            state="disabled", cursor="arrow")
        self.json_output.pack(fill="x", pady=(14, 0))
        self.json_output.tag_configure("key", foreground=COLORS["json_key"])
        self.json_output.tag_configure("str", foreground=COLORS["json_str"])
        self.json_output.tag_configure("num", foreground=COLORS["json_num"])

        # Action buttons
        self.action_row = tk.Frame(result, bg=COLORS["surface"])
        self.action_row.pack(fill="x", pady=(12, 0))
        self.copy_btn = FlatButton(self.action_row, "Copy JSON",
                                   command=self._copy_json, kind="primary")
        self.reset_btn = FlatButton(self.action_row, "New assessment",
                                    command=self._reset, kind="secondary")
        self.copy_feedback = tk.Label(self.action_row, text="Copied ✓",
                                      font=(FONT_BODY, 9),
                                      fg=COLORS["score0_ink"], bg=COLORS["surface"])
        self._layout_action_row()
        self.result_outer.pack_forget()

        # Disclaimer
        self.disclaimer_lbl = tk.Label(
            self.left_col,
            text='Decision-support aid only — follow local NEWS2 policy and '
                 'clinical judgement. "New confusion" refers to an acute change '
                 "from the patient's own baseline, not confusion in general.",
            font=(FONT_BODY, 9), fg=COLORS["ink_muted"], bg=COLORS["bg"],
            wraplength=680, justify="left", anchor="w")
        self.disclaimer_lbl.pack(fill="x", pady=(6, 0))

        # Score rail (right column)
        rail_outer, rail = make_card(self.right_col, "Score Rail")
        rail_outer.pack(fill="x")
        for code, label, score in LADDER_ORDER:
            ink, bg, border = _score_colors(score)
            row = tk.Frame(rail, bg=COLORS["field_bg"], highlightthickness=1,
                           highlightbackground=COLORS["border"])
            row.pack(fill="x", pady=3)
            inner = tk.Frame(row, bg=COLORS["field_bg"])
            inner.pack(fill="x", padx=8, pady=6)
            letter = tk.Label(inner, text=code, font=(FONT_DISPLAY, 12, "bold"),
                              bg=COLORS["field_bg"], fg=ink, width=2, anchor="w")
            letter.pack(side="left")
            tk.Label(inner, text=label, font=(FONT_BODY, 10),
                     bg=COLORS["field_bg"], fg=COLORS["ink"],
                     anchor="w").pack(side="left", fill="x", expand=True, padx=(6, 6))
            sc = tk.Label(inner, text=str(score), font=(FONT_MONO, 9, "bold"),
                          bg=bg, fg=ink, padx=6, pady=1)
            sc.pack(side="right")
            self.ladder_rows[code] = dict(
                row=row, ink=ink, bg=bg, border=border,
                default_bg=COLORS["field_bg"])
            self._dim_row(code)

        # Initial column placement
        self._place_columns(stacked=False)
        self.compact = False

        # Bind canvas resize
        self.canvas.bind("<Configure>", self._on_canvas_resize)

    # ------------------------------------------------------------------
    # Field builders
    # ------------------------------------------------------------------
    def _build_field(self, label, placeholder):
        """Create a labelled Entry widget."""
        wrap = tk.Frame(self.field_row, bg=COLORS["surface"])
        tk.Label(wrap, text=label, font=(FONT_BODY, 9, "bold"),
                 fg=COLORS["ink_muted"], bg=COLORS["surface"]).pack(anchor="w")
        var = tk.StringVar()
        entry = tk.Entry(wrap, textvariable=var, font=(FONT_BODY, 11),
                         bg=COLORS["field_bg"], relief="flat", highlightthickness=1,
                         highlightbackground=COLORS["border"],
                         highlightcolor=COLORS["primary"])
        entry.pack(fill="x", ipady=6, pady=(4, 0))
        self._set_placeholder(entry, placeholder)
        # Store
        if not hasattr(self, "patient_var"):
            self.patient_var = var
            self.pid_wrap = wrap
        else:
            self.assessor_var = var
            self.assr_wrap = wrap

    # ------------------------------------------------------------------
    # Responsive helpers
    # ------------------------------------------------------------------
    def _place_columns(self, stacked):
        if self._stacked == stacked:
            return
        self._stacked = stacked
        self.left_col.grid_forget()
        self.right_col.grid_forget()
        if stacked:
            self.grid_frame.grid_columnconfigure(0, weight=1)
            self.grid_frame.grid_columnconfigure(1, weight=0, minsize=0)
            self.left_col.grid(row=0, column=0, sticky="nsew")
            self.right_col.grid(row=1, column=0, sticky="ew", pady=(14, 0))
        else:
            self.grid_frame.grid_columnconfigure(0, weight=1)
            self.grid_frame.grid_columnconfigure(1, weight=0, minsize=260)
            self.left_col.grid(row=0, column=0, sticky="nsew", padx=(0, 20))
            self.right_col.grid(row=0, column=1, sticky="new")

    def _layout_field_row(self):
        self.pid_wrap.grid_forget()
        self.assr_wrap.grid_forget()
        if self.compact:
            self.field_row.grid_columnconfigure(0, weight=1)
            self.pid_wrap.grid(row=0, column=0, sticky="ew", pady=(0, 10))
            self.assr_wrap.grid(row=1, column=0, sticky="ew")
        else:
            self.field_row.grid_columnconfigure(0, weight=1)
            self.field_row.grid_columnconfigure(1, weight=1)
            self.pid_wrap.grid(row=0, column=0, sticky="ew", padx=(0, 6))
            self.assr_wrap.grid(row=0, column=1, sticky="ew", padx=(6, 0))

    def _layout_result_top(self):
        if not hasattr(self, "result_badge"):
            return
        self.result_badge.pack_forget()
        self.result_meta.pack_forget()
        if self.compact:
            self.result_badge.pack(anchor="w", pady=(0, 10))
            self.result_meta.pack(fill="x")
        else:
            self.result_badge.pack(side="left", padx=(0, 16))
            self.result_meta.pack(side="left", fill="x", expand=True)

    def _layout_action_row(self):
        if not hasattr(self, "copy_btn"):
            return
        self.copy_feedback.pack_forget()
        self._layout_button_group([self.copy_btn, self.reset_btn])
        if self.compact:
            self.copy_feedback.pack(anchor="w", pady=(8, 0))
        else:
            self.copy_feedback.pack(side="left", padx=(10, 0))

    def _layout_button_group(self, buttons, **_kw):
        for i, btn in enumerate(buttons):
            if not btn.winfo_exists():
                continue
            btn.pack_forget()
            if self.compact:
                btn.pack(fill="x", pady=(0 if i == 0 else 8, 0))
            else:
                btn.pack(side="left", padx=(0 if i == 0 else 10, 0))

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _set_placeholder(entry, text):
        """Add placeholder behaviour to a tk.Entry."""
        from app.ui.widgets import set_placeholder
        set_placeholder(entry, text)

    def _set_baseline(self, value):
        self.baseline = value
        for btn in self.toggle_buttons:
            btn.set_active(btn.value == value)
        self.step_alert()

    def _clear_step_area(self):
        for w in self.step_area.winfo_children():
            w.destroy()
        self.active_buttons = []

    def _dim_row(self, code, live_code=None):
        info = self.ladder_rows[code]
        is_live = (code == live_code)
        info["row"].configure(
            highlightbackground=info["ink"] if is_live else COLORS["border"],
            highlightthickness=2 if is_live else 1,
        )
        fg = info["ink"] if is_live else COLORS["ink_muted"]
        for child in info["row"].winfo_children():
            for sub in child.winfo_children():
                try:
                    if sub.cget("bg") == info["default_bg"]:
                        sub.configure(fg=fg)
                except tk.TclError:
                    pass

    def render_ladder(self, live_code):
        for code in self.ladder_rows:
            self._dim_row(code, live_code)

    def _breadcrumb(self, parent, text):
        tk.Label(parent, text=text, font=(FONT_MONO, 9), fg=COLORS["ink_muted"],
                 bg=COLORS["surface"]).pack(anchor="w", pady=(0, 8))

    def _question(self, parent, text):
        lbl = tk.Label(parent, text=text, font=(FONT_BODY, 13, "bold"),
                       fg=COLORS["ink"], bg=COLORS["surface"], justify="left",
                       anchor="w", wraplength=self.current_wrap)
        lbl.pack(fill="x", pady=(0, 14))
        self.question_lbl = lbl
        return lbl

    def _buttons_row(self, parent):
        row = tk.Frame(parent, bg=COLORS["surface"])
        row.pack(fill="x")
        return row

    def _back_link(self, parent, command):
        FlatButton(parent, "← Back", command=command, kind="ghost").pack(
            anchor="w", pady=(14, 0))

    # ------------------------------------------------------------------
    # Step flow
    # ------------------------------------------------------------------
    def step_alert(self):
        self.history = ["alert"]
        self._clear_step_area()
        self.result_outer.pack_forget()
        self._breadcrumb(self.step_area, "STEP 1 OF 2")
        self._question(self.step_area,
                       "Is the patient alert — spontaneously awake, eyes open, "
                       "aware of their surroundings?")
        row = self._buttons_row(self.step_area)
        b1 = FlatButton(row, "Yes, alert", command=self.step_confusion, kind="primary")
        b2 = FlatButton(row, "No", command=self.step_voice, kind="secondary")
        self.active_buttons = [b1, b2]
        self._layout_button_group(self.active_buttons)
        self.render_ladder(None)

    def step_confusion(self):
        self.history.append("confusion")
        self._clear_step_area()
        if self.baseline == "chronic":
            question = ("This patient normally has some baseline confusion. Is "
                        "their mental state right now the same as their usual baseline?")
            yes_label, no_label = "Yes, same as usual baseline", "No, worse than baseline"
        else:
            question = "Is the patient showing any new confusion or disorientation right now?"
            yes_label, no_label = "No new confusion", "Yes, new confusion"

        self._breadcrumb(self.step_area, "STEP 2 OF 2")
        self._question(self.step_area, question)
        row = self._buttons_row(self.step_area)
        b1 = FlatButton(row, yes_label, command=lambda: self.show_result("A"),
                        kind="primary")
        b2 = FlatButton(row, no_label, command=lambda: self.show_result("C"),
                        kind="secondary")
        self.active_buttons = [b1, b2]
        self._layout_button_group(self.active_buttons)
        self._back_link(self.step_area, self._back_to_alert)
        self.render_ladder(None)

    def step_voice(self):
        self.history.append("voice")
        self._clear_step_area()
        self._breadcrumb(self.step_area, "STEP 2 OF 3")
        self._question(self.step_area,
                       "Does the patient respond to voice — opens eyes, makes a "
                       "sound, or moves when spoken to?")
        row = self._buttons_row(self.step_area)
        b1 = FlatButton(row, "Yes, responds to voice",
                        command=lambda: self.show_result("V"), kind="primary")
        b2 = FlatButton(row, "No", command=self.step_pain, kind="secondary")
        self.active_buttons = [b1, b2]
        self._layout_button_group(self.active_buttons)
        self._back_link(self.step_area, self._back_to_alert)
        self.render_ladder(None)

    def step_pain(self):
        self.history.append("pain")
        self._clear_step_area()
        self._breadcrumb(self.step_area, "STEP 3 OF 3")
        self._question(self.step_area,
                       "Does the patient respond to a painful stimulus (e.g. "
                       "trapezius squeeze, sternal rub)?")
        row = self._buttons_row(self.step_area)
        b1 = FlatButton(row, "Yes, responds to pain",
                        command=lambda: self.show_result("P"), kind="primary")
        b2 = FlatButton(row, "No response",
                        command=lambda: self.show_result("U"), kind="secondary")
        self.active_buttons = [b1, b2]
        self._layout_button_group(self.active_buttons)
        self._back_link(self.step_area, self.step_voice)
        self.render_ladder(None)

    def _back_to_alert(self):
        if self.history:
            self.history.pop()
        self.step_alert()

    # ------------------------------------------------------------------
    # Result
    # ------------------------------------------------------------------
    def _field_value(self, var, placeholder):
        val = var.get().strip()
        return None if val in ("", placeholder) else val

    def build_record(self, code):
        info = ACVPU_INFO[code]
        return {
            "patient": self._field_value(self.patient_var,
                                         "e.g. Bed 12 · J. Okafor"),
            "assessor": self._field_value(self.assessor_var,
                                          "e.g. R. Chen, RN"),
            "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "baseline_mental_state": ("chronic_confusion"
                                      if self.baseline == "chronic" else "normal"),
            "acvpu": code,
            "label": info["label"],
            "score": info["score"],
            "description": info["desc"],
        }

    def _render_json(self, record):
        self.json_output.configure(state="normal")
        self.json_output.delete("1.0", "end")
        self.json_output.insert("end", "{\n")
        keys = list(record.keys())
        for i, key in enumerate(keys):
            val = record[key]
            comma = "," if i < len(keys) - 1 else ""
            self.json_output.insert("end", "  ")
            self.json_output.insert("end", f'"{key}"', "key")
            self.json_output.insert("end", ": ")
            if val is None:
                self.json_output.insert("end", "null")
            elif isinstance(val, (int, float)):
                self.json_output.insert("end", str(val), "num")
            else:
                self.json_output.insert("end", f'"{val}"', "str")
            self.json_output.insert("end", f"{comma}\n")
        self.json_output.insert("end", "}")
        self.json_output.configure(state="disabled")

    def show_result(self, code):
        self.render_ladder(code)
        self.last_record = self.build_record(code)
        info = ACVPU_INFO[code]
        ink, bg, border = _score_colors(info["score"])

        self.result_badge.configure(text=code, bg=bg, fg=ink,
                                    highlightbackground=border, highlightthickness=2)
        self.result_score_line.configure(text=f'ACVPU · Score {info["score"]} / 3')
        self.result_desc.configure(text=info["desc"])
        self._render_json(self.last_record)

        self.result_outer.pack_forget()
        self.result_outer.pack(fill="x", pady=(0, 14))

        for w in list(self.step_area.winfo_children()):
            if isinstance(w, FlatButton) and w.cget("text") == "← Change last answer":
                w.destroy()
        FlatButton(self.step_area, "← Change last answer",
                   command=lambda: self._change_last_answer(code),
                   kind="ghost").pack(anchor="w", pady=(14, 0))

        self.copy_feedback.pack_forget()
        self.canvas.after(10, lambda: self.canvas.yview_moveto(0.0))

        # Notify parent
        if self.on_complete:
            self.on_complete(code, self.last_record)

    def _change_last_answer(self, code):
        self.result_outer.pack_forget()
        if code in ("A", "C"):
            self.step_confusion()
        elif code == "V":
            self.step_voice()
        else:
            self.step_pain()

    def _copy_json(self):
        if not self.last_record:
            return
        text = json.dumps(self.last_record, indent=2, ensure_ascii=False)
        self.clipboard_clear()
        self.clipboard_append(text)
        if self.compact:
            self.copy_feedback.pack(anchor="w", pady=(8, 0))
        else:
            self.copy_feedback.pack(side="left", padx=(10, 0))
        self.after(1500, self.copy_feedback.pack_forget)

    def _reset(self):
        self.history = []
        self.last_record = None
        self.result_outer.pack_forget()
        self.step_alert()
