#!/usr/bin/env python3
"""
NEWS2 · ACVPU Consciousness Assessment
A modern, responsive Tkinter desktop port of the original HTML tool.

Decision-support aid only — follow local NEWS2 policy and clinical judgement.
"""

import json
import tkinter as tk
from tkinter import ttk
from datetime import datetime, timezone

# ----------------------------------------------------------------------
# Design tokens (mirrors the CSS custom properties in the source HTML)
# ----------------------------------------------------------------------
COLORS = {
    "bg": "#F5F7F8",
    "surface": "#FFFFFF",
    "border": "#DDE3E8",
    "ink": "#0B1F33",
    "ink_muted": "#5B6B7A",
    "primary": "#005EB8",
    "primary_dark": "#003D78",
    "primary_tint": "#E7F1FB",
    "score0_ink": "#1E7A42",
    "score0_bg": "#E8F6ED",
    "score0_border": "#BFE6CC",
    "score3_ink": "#B01E1E",
    "score3_bg": "#FCEAEA",
    "score3_border": "#F1C2C2",
    "field_bg": "#FBFCFD",
    "json_bg": "#0B1F33",
    "json_text": "#DCEFFF",
    "json_key": "#7FC6FF",
    "json_str": "#B9E6A5",
    "json_num": "#F2C46D",
}

FONT_DISPLAY = "Segoe UI Semibold"
FONT_BODY = "Segoe UI"
FONT_MONO = "Consolas"

ACVPU_INFO = {
    "A": {"label": "Alert", "score": 0,
          "desc": "Alert — fully awake and at expected baseline. Score 0."},
    "C": {"label": "New confusion", "score": 3,
          "desc": "New confusion — acute change from baseline mental state. Score 3."},
    "V": {"label": "Responds to Voice", "score": 3,
          "desc": "Responds to voice only. Score 3."},
    "P": {"label": "Responds to Pain", "score": 3,
          "desc": "Responds to pain only. Score 3."},
    "U": {"label": "Unresponsive", "score": 3,
          "desc": "Unresponsive to voice and pain. Score 3."},
}

LADDER_ORDER = [
    ("A", "Alert", 0),
    ("C", "New confusion", 3),
    ("V", "Voice", 3),
    ("P", "Pain", 3),
    ("U", "Unresponsive", 3),
]

# Responsive breakpoints (pixels of *available content width*, not the
# raw window width, so these behave consistently however the window is sized)
STACK_BREAKPOINT = 760     # below this: score rail moves under the main column
COMPACT_BREAKPOINT = 520   # below this: fields/buttons/result switch to a single column


def score_colors(score):
    if score == 0:
        return COLORS["score0_ink"], COLORS["score0_bg"], COLORS["score0_border"]
    return COLORS["score3_ink"], COLORS["score3_bg"], COLORS["score3_border"]


# ----------------------------------------------------------------------
# Reusable flat "modern" button
# ----------------------------------------------------------------------
class FlatButton(tk.Button):
    """A flat, borderless, hoverable button used throughout the UI."""

    def __init__(self, master, text, command=None, kind="primary", **kw):
        base = dict(
            text=text, command=command, font=(FONT_BODY, 11, "bold"),
            relief="flat", bd=0, cursor="hand2", padx=16, pady=10,
            activeforeground="#fff",
        )
        if kind == "primary":
            base.update(bg=COLORS["primary"], fg="#fff",
                        activebackground=COLORS["primary_dark"])
            self._hover_bg, self._normal_bg = COLORS["primary_dark"], COLORS["primary"]
        elif kind == "secondary":
            base.update(bg="#ffffff", fg=COLORS["primary_dark"],
                        activebackground=COLORS["primary_tint"],
                        activeforeground=COLORS["primary_dark"],
                        highlightbackground=COLORS["primary"],
                        highlightthickness=1)
            self._hover_bg, self._normal_bg = COLORS["primary_tint"], "#ffffff"
        elif kind == "ghost":
            base.update(bg=COLORS["bg"], fg=COLORS["ink_muted"],
                        activebackground=COLORS["border"],
                        activeforeground=COLORS["ink"], font=(FONT_BODY, 9, "underline"),
                        padx=0, pady=2)
            self._hover_bg, self._normal_bg = COLORS["bg"], COLORS["bg"]
        base.update(kw)
        super().__init__(master, **base)
        if kind in ("primary", "secondary"):
            self.bind("<Enter>", lambda e: self.configure(bg=self._hover_bg))
            self.bind("<Leave>", lambda e: self.configure(bg=self._normal_bg))


class ToggleButton(tk.Button):
    """Pill-style toggle used for the baseline mental-state selector."""

    def __init__(self, master, text, value, on_click):
        super().__init__(
            master, text=text, font=(FONT_BODY, 10, "bold"),
            relief="flat", bd=1, cursor="hand2", padx=10, pady=9,
            wraplength=160, justify="center",
            command=lambda: on_click(value),
        )
        self.value = value
        self.set_active(False)

    def set_active(self, active):
        if active:
            self.configure(bg=COLORS["primary_tint"], fg=COLORS["primary_dark"],
                            highlightbackground=COLORS["primary"])
        else:
            self.configure(bg=COLORS["field_bg"], fg=COLORS["ink_muted"],
                            highlightbackground=COLORS["border"])


# ----------------------------------------------------------------------
# Card container
# ----------------------------------------------------------------------
def make_card(parent, title=None):
    outer = tk.Frame(parent, bg=COLORS["border"])
    inner = tk.Frame(outer, bg=COLORS["surface"], padx=20, pady=18)
    inner.pack(fill="both", expand=True, padx=1, pady=1)
    if title:
        tk.Label(inner, text=title.upper(), font=(FONT_DISPLAY, 10, "bold"),
                  bg=COLORS["surface"], fg=COLORS["ink_muted"],
                  anchor="w").pack(fill="x", pady=(0, 12))
    return outer, inner


# ----------------------------------------------------------------------
# Main Application
# ----------------------------------------------------------------------
class NewsApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("NEWS2 · ACVPU Consciousness Assessment")
        self.geometry("1200x800")
        self.minsize(360, 480)
        self.configure(bg=COLORS["bg"])

        # state
        self.baseline = "normal"          # 'normal' | 'chronic'
        self.history = []                 # stack of step names for back nav
        self.last_record = None
        self.toggle_buttons = []
        self.ladder_rows = {}
        self.active_buttons = []          # buttons in the currently visible step
        self._stacked = None              # right column: beside vs. below
        self.compact = None               # single-column "phone" mode

        self.current_wrap = 480  # sensible default before the first real layout pass

        self._build_scroll_container()
        self._build_layout()

        self.canvas.bind("<Configure>", self._on_canvas_resize)

        self.step_alert()

        # Always open expanded, and keep it responsive after that.
        self.after(0, self._maximize_window)

    # ---------------- scroll-safe container ----------------
    def _build_scroll_container(self):
        """Wrap everything in a canvas+scrollbar so the UI degrades to a
        scrollable view instead of clipping on small/short screens."""
        outer = tk.Frame(self, bg=COLORS["bg"])
        outer.pack(fill="both", expand=True)

        self.canvas = tk.Canvas(outer, bg=COLORS["bg"], highlightthickness=0)
        vscroll = ttk.Scrollbar(outer, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=vscroll.set)
        vscroll.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)

        self.scroll_frame = tk.Frame(self.canvas, bg=COLORS["bg"])
        self.canvas_window = self.canvas.create_window((0, 0), window=self.scroll_frame,
                                                         anchor="nw")
        self.scroll_frame.bind(
            "<Configure>",
            lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))

        # mouse-wheel scrolling (Windows/macOS use <MouseWheel>, X11 uses Button-4/5)
        self.canvas.bind_all("<MouseWheel>", self._on_mousewheel)
        self.canvas.bind_all("<Button-4>", lambda e: self.canvas.yview_scroll(-1, "units"))
        self.canvas.bind_all("<Button-5>", lambda e: self.canvas.yview_scroll(1, "units"))

    def _on_mousewheel(self, event):
        step = -1 if event.delta > 0 else 1
        self.canvas.yview_scroll(step, "units")

    def _on_canvas_resize(self, event):
        # keep the inner frame exactly as wide as the visible canvas
        self.canvas.itemconfig(self.canvas_window, width=event.width)
        self._update_stacked(event.width)
        self._update_subtitle_wrap(event.width)
        self._update_content_wraplengths(event.width)

    # ---------------- window sizing ----------------
    def _maximize_window(self):
        self.update_idletasks()
        try:
            self.state("zoomed")           # Windows / most Linux WMs
            return
        except tk.TclError:
            pass
        try:
            self.attributes("-zoomed", True)   # some X11 WMs
            return
        except tk.TclError:
            pass
        try:
            self.attributes("-fullscreen", False)
        except tk.TclError:
            pass
        # Fallback (e.g. macOS Tk): size the window to the full screen area.
        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        self.geometry(f"{sw}x{sh}+0+0")

    # ---------------- layout scaffold ----------------
    def _build_layout(self):
        app = self.scroll_frame

        # ---- header ----
        header = tk.Frame(app, bg=COLORS["bg"])
        header.pack(fill="x", padx=24, pady=(22, 10))
        tk.Frame(app, bg=COLORS["ink"], height=2).pack(fill="x", padx=24, pady=(0, 18))

        left_h = tk.Frame(header, bg=COLORS["bg"])
        left_h.pack(side="left", anchor="w")
        tk.Label(left_h, text="NEWS2 · NATIONAL EARLY WARNING SCORE",
                  font=(FONT_MONO, 10, "bold"), fg=COLORS["primary"],
                  bg=COLORS["bg"]).pack(anchor="w")
        tk.Label(left_h, text="Consciousness (ACVPU)",
                  font=(FONT_DISPLAY, 22, "bold"), fg=COLORS["ink"],
                  bg=COLORS["bg"]).pack(anchor="w")

        self.subtitle_lbl = tk.Label(
            header,
            text="Guided assessment for the ACVPU consciousness parameter, "
                 "with an editable JSON record.",
            font=(FONT_BODY, 10), fg=COLORS["ink_muted"], bg=COLORS["bg"],
            justify="right", wraplength=280)
        self.subtitle_lbl.pack(side="right", anchor="e")

        # ---- content grid ----
        self.grid_frame = tk.Frame(app, bg=COLORS["bg"])
        self.grid_frame.pack(fill="both", expand=True, padx=24, pady=(0, 24))
        self.grid_frame.grid_rowconfigure(0, weight=1)

        self.left_col = tk.Frame(self.grid_frame, bg=COLORS["bg"])
        self.right_col = tk.Frame(self.grid_frame, bg=COLORS["bg"])

        # ---- patient & assessor card ----
        pa_outer, pa = make_card(self.left_col, "Patient & assessor")
        pa_outer.pack(fill="x", pady=(0, 14))

        self.field_row = tk.Frame(pa, bg=COLORS["surface"])
        self.field_row.pack(fill="x")

        self.pid_wrap = tk.Frame(self.field_row, bg=COLORS["surface"])
        tk.Label(self.pid_wrap, text="Patient name / ID", font=(FONT_BODY, 9, "bold"),
                  fg=COLORS["ink_muted"], bg=COLORS["surface"]).pack(anchor="w")
        self.patient_var = tk.StringVar()
        e1 = tk.Entry(self.pid_wrap, textvariable=self.patient_var, font=(FONT_BODY, 11),
                       bg=COLORS["field_bg"], relief="flat", highlightthickness=1,
                       highlightbackground=COLORS["border"],
                       highlightcolor=COLORS["primary"])
        e1.pack(fill="x", ipady=6, pady=(4, 0))
        self._placeholder(e1, "e.g. Bed 12 · J. Okafor")

        self.assr_wrap = tk.Frame(self.field_row, bg=COLORS["surface"])
        tk.Label(self.assr_wrap, text="Assessed by", font=(FONT_BODY, 9, "bold"),
                  fg=COLORS["ink_muted"], bg=COLORS["surface"]).pack(anchor="w")
        self.assessor_var = tk.StringVar()
        e2 = tk.Entry(self.assr_wrap, textvariable=self.assessor_var, font=(FONT_BODY, 11),
                       bg=COLORS["field_bg"], relief="flat", highlightthickness=1,
                       highlightbackground=COLORS["border"],
                       highlightcolor=COLORS["primary"])
        e2.pack(fill="x", ipady=6, pady=(4, 0))
        self._placeholder(e2, "e.g. R. Chen, RN")

        self._layout_field_row()  # initial packing

        self.chronic_question_lbl = tk.Label(
            pa, text="Does this patient have a known baseline of chronic "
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

        # ---- assessment card ----
        assess_outer, assess = make_card(self.left_col, "Assessment")
        assess_outer.pack(fill="x", pady=(0, 14))
        self.step_area = tk.Frame(assess, bg=COLORS["surface"])
        self.step_area.pack(fill="both", expand=True)

        # ---- result card (hidden until an answer is reached) ----
        self.result_outer, result = make_card(self.left_col, "Result")
        self.result_top = tk.Frame(result, bg=COLORS["surface"])
        self.result_top.pack(fill="x")

        self.result_badge = tk.Label(self.result_top, text="A", font=(FONT_DISPLAY, 26, "bold"),
                                      width=3, height=1)

        self.result_meta = tk.Frame(self.result_top, bg=COLORS["surface"])
        self.result_score_line = tk.Label(self.result_meta, text="Score 0 / 3",
                                           font=(FONT_MONO, 10), fg=COLORS["ink_muted"],
                                           bg=COLORS["surface"], anchor="w")
        self.result_score_line.pack(fill="x")
        self.result_desc = tk.Label(self.result_meta, text="Alert.", font=(FONT_BODY, 12, "bold"),
                                     fg=COLORS["ink"], bg=COLORS["surface"],
                                     anchor="w", justify="left", wraplength=420)
        self.result_desc.pack(fill="x", pady=(2, 0))

        self._layout_result_top()  # initial packing

        self.json_output = tk.Text(result, height=9, font=(FONT_MONO, 10),
                                    bg=COLORS["json_bg"], fg=COLORS["json_text"],
                                    relief="flat", padx=14, pady=12, wrap="none",
                                    state="disabled", cursor="arrow")
        self.json_output.pack(fill="x", pady=(14, 0))
        self.json_output.tag_configure("key", foreground=COLORS["json_key"])
        self.json_output.tag_configure("str", foreground=COLORS["json_str"])
        self.json_output.tag_configure("num", foreground=COLORS["json_num"])

        self.action_row = tk.Frame(result, bg=COLORS["surface"])
        self.action_row.pack(fill="x", pady=(12, 0))
        self.copy_btn = FlatButton(self.action_row, "Copy JSON", command=self._copy_json,
                                    kind="primary")
        self.reset_btn = FlatButton(self.action_row, "New assessment", command=self._reset,
                                     kind="secondary")
        self.copy_feedback = tk.Label(self.action_row, text="Copied ✓", font=(FONT_BODY, 9),
                                       fg=COLORS["score0_ink"], bg=COLORS["surface"])
        self._layout_action_row()  # initial packing

        self.result_outer.pack_forget()  # hidden initially

        # ---- disclaimer ----
        self.disclaimer_lbl = tk.Label(
            self.left_col,
            text='Decision-support aid only — follow local NEWS2 policy and '
                 'clinical judgement. "New confusion" refers to an acute change '
                 "from the patient's own baseline, not confusion in general.",
            font=(FONT_BODY, 9), fg=COLORS["ink_muted"], bg=COLORS["bg"],
            wraplength=680, justify="left", anchor="w")
        self.disclaimer_lbl.pack(fill="x", pady=(6, 0))

        # ---- score rail (right column) ----
        rail_outer, rail = make_card(self.right_col, "Score rail")
        rail_outer.pack(fill="x")
        for code, label, score in LADDER_ORDER:
            ink, bg, border = score_colors(score)
            row = tk.Frame(rail, bg=COLORS["field_bg"], highlightthickness=1,
                            highlightbackground=COLORS["border"])
            row.pack(fill="x", pady=3)
            inner = tk.Frame(row, bg=COLORS["field_bg"])
            inner.pack(fill="x", padx=8, pady=6)
            letter = tk.Label(inner, text=code, font=(FONT_DISPLAY, 12, "bold"),
                               bg=COLORS["field_bg"], fg=ink, width=2, anchor="w")
            letter.pack(side="left")
            lab = tk.Label(inner, text=label, font=(FONT_BODY, 10),
                            bg=COLORS["field_bg"], fg=COLORS["ink"], anchor="w")
            lab.pack(side="left", fill="x", expand=True, padx=(6, 6))
            sc = tk.Label(inner, text=str(score), font=(FONT_MONO, 9, "bold"),
                           bg=bg, fg=ink, padx=6, pady=1)
            sc.pack(side="right")
            self.ladder_rows[code] = dict(row=row, ink=ink, bg=bg, border=border,
                                           default_bg=COLORS["field_bg"])
            self._dim_row(code)

        # initial column placement (assume wide until the first <Configure> fires)
        self._place_columns(stacked=False)
        self.compact = False

    # ---------------- responsive: right column beside vs. below ----------------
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

    def _update_stacked(self, content_width):
        available = content_width - 48  # account for grid_frame's own padding
        self._place_columns(available < STACK_BREAKPOINT)

    def _update_subtitle_wrap(self, content_width):
        if self._stacked:
            self.subtitle_lbl.configure(justify="left", wraplength=max(content_width - 60, 220))
            self.subtitle_lbl.pack_configure(side="top", anchor="w", pady=(4, 0))
        else:
            self.subtitle_lbl.configure(justify="right", wraplength=280)
            self.subtitle_lbl.pack_configure(side="right", anchor="e", pady=0)

    # ---------------- responsive: single-column "compact" mode ----------------
    def _update_content_wraplengths(self, canvas_width):
        """Derive the left column's *effective* width purely from the window
        size (never from a widget's own reported width) so this can never
        feed back into another <Configure> event and loop."""
        avail = canvas_width - 48  # grid_frame's own left/right padding
        left_w = avail if self._stacked else max(avail - 280, 240)  # 260 rail + 20 gap
        wrap = max(left_w - 44, 180)
        self.current_wrap = wrap

        if self.question_lbl_exists():
            self.question_lbl.configure(wraplength=wrap)
        self.result_desc.configure(wraplength=max(left_w - 150, 160))
        self.disclaimer_lbl.configure(wraplength=wrap)
        self.chronic_question_lbl.configure(wraplength=wrap)

        compact = left_w < COMPACT_BREAKPOINT
        if compact != self.compact:
            self.compact = compact
            self._layout_field_row()
            self._layout_result_top()
            self._layout_action_row()
            self._layout_button_group(self.active_buttons)

    def question_lbl_exists(self):
        return hasattr(self, "question_lbl") and self.question_lbl.winfo_exists()

    def _layout_field_row(self):
        self.pid_wrap.grid_forget()
        self.assr_wrap.grid_forget()
        if self.compact:
            self.field_row.grid_columnconfigure(0, weight=1)
            self.field_row.grid_columnconfigure(1, weight=0)
            self.pid_wrap.grid(row=0, column=0, sticky="ew", pady=(0, 10))
            self.assr_wrap.grid(row=1, column=0, sticky="ew")
        else:
            self.field_row.grid_columnconfigure(0, weight=1)
            self.field_row.grid_columnconfigure(1, weight=1)
            self.pid_wrap.grid(row=0, column=0, sticky="ew", padx=(0, 6))
            self.assr_wrap.grid(row=0, column=1, sticky="ew", padx=(6, 0))

    def _layout_result_top(self):
        self.result_badge.pack_forget()
        self.result_meta.pack_forget()
        if self.compact:
            self.result_badge.pack(anchor="w", pady=(0, 10))
            self.result_meta.pack(fill="x")
        else:
            self.result_badge.pack(side="left", padx=(0, 16))
            self.result_meta.pack(side="left", fill="x", expand=True)

    def _layout_action_row(self):
        self.copy_feedback.pack_forget()
        self._layout_button_group([self.copy_btn, self.reset_btn], parent_row="action")
        if self.compact:
            self.copy_feedback.pack(anchor="w", pady=(8, 0))
        else:
            self.copy_feedback.pack(side="left", padx=(10, 0))

    def _layout_button_group(self, buttons, parent_row=None):
        for i, btn in enumerate(buttons):
            if not btn.winfo_exists():
                continue
            btn.pack_forget()
            if self.compact:
                btn.pack(fill="x", pady=(0 if i == 0 else 8, 0))
            else:
                btn.pack(side="left", padx=(0 if i == 0 else 10, 0))

    # ---------------- helpers ----------------
    @staticmethod
    def _placeholder(entry, text):
        entry.insert(0, text)
        entry.configure(fg=COLORS["ink_muted"])

        def on_focus_in(_e):
            if entry.get() == text and str(entry.cget("fg")) == COLORS["ink_muted"]:
                entry.delete(0, "end")
                entry.configure(fg=COLORS["ink"])

        def on_focus_out(_e):
            if not entry.get():
                entry.insert(0, text)
                entry.configure(fg=COLORS["ink_muted"])

        entry.bind("<FocusIn>", on_focus_in)
        entry.bind("<FocusOut>", on_focus_out)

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
                if sub is not None and sub.cget("bg") == info["default_bg"]:
                    sub.configure(fg=fg)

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

    # ---------------- step flow (mirrors the original JS state machine) ----------------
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
        b1 = FlatButton(row, yes_label, command=lambda: self.show_result("A"), kind="primary")
        b2 = FlatButton(row, no_label, command=lambda: self.show_result("C"), kind="secondary")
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
        b1 = FlatButton(row, "Yes, responds to voice", command=lambda: self.show_result("V"),
                        kind="primary")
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
        b1 = FlatButton(row, "Yes, responds to pain", command=lambda: self.show_result("P"),
                        kind="primary")
        b2 = FlatButton(row, "No response", command=lambda: self.show_result("U"),
                        kind="secondary")
        self.active_buttons = [b1, b2]
        self._layout_button_group(self.active_buttons)
        self._back_link(self.step_area, self.step_voice)
        self.render_ladder(None)

    def _back_to_alert(self):
        if self.history:
            self.history.pop()
        self.step_alert()

    # ---------------- result ----------------
    def _field_value(self, var, placeholder):
        val = var.get().strip()
        return None if val in ("", placeholder) else val

    def build_record(self, code):
        info = ACVPU_INFO[code]
        return {
            "patient": self._field_value(self.patient_var, "e.g. Bed 12 · J. Okafor"),
            "assessor": self._field_value(self.assessor_var, "e.g. R. Chen, RN"),
            "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "baselineMentalState": "chronic_confusion" if self.baseline == "chronic" else "normal",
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
        ink, bg, border = score_colors(info["score"])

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


if __name__ == "__main__":
    app = NewsApp()
    app.mainloop()
