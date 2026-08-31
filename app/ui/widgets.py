"""Reusable Tkinter widgets for the NEWS2 dashboard.

Ported from conciousness.py and extended with VitalCard + News2Badge.
"""

import tkinter as tk
from tkinter import ttk
from .theme import COLORS, FONT_DISPLAY, FONT_BODY, FONT_MONO


# ----------------------------------------------------------------------
# FlatButton — flat, borderless, hoverable button
# ----------------------------------------------------------------------
class FlatButton(tk.Button):
    """A flat, borderless, hoverable button used throughout the UI."""

    def __init__(self, master, text, command=None, kind="primary", **kw):
        base = dict(
            text=text, command=command, font=(FONT_BODY, 11, "bold"),
            relief="flat", bd=0, cursor="hand2", padx=16, pady=9,
            activeforeground="#fff",
        )
        if kind == "primary":
            base.update(bg=COLORS["primary"], fg=COLORS["on_primary"],
                        activebackground=COLORS["primary_hover"])
            self._hover_bg, self._normal_bg = COLORS["primary_hover"], COLORS["primary"]
        elif kind == "secondary":
            base.update(bg=COLORS["surface"], fg=COLORS["primary"],
                        activebackground=COLORS["primary_tint"],
                        activeforeground=COLORS["primary_hover"],
                        highlightbackground=COLORS["primary"],
                        highlightthickness=2)
            self._hover_bg, self._normal_bg = COLORS["primary_tint"], COLORS["surface"]
        elif kind == "ghost":
            base.update(bg=COLORS["bg"], fg=COLORS["ink_muted"],
                        activebackground=COLORS["surface_raised"],
                        activeforeground=COLORS["ink"],
                        font=(FONT_BODY, 9, "underline"),
                        padx=0, pady=2)
            self._hover_bg, self._normal_bg = COLORS["surface_raised"], COLORS["bg"]
        elif kind == "danger":
            base.update(bg=COLORS["btn_danger"], fg="#FFFFFF",
                        activebackground=COLORS["btn_danger_hover"])
            self._hover_bg, self._normal_bg = COLORS["btn_danger_hover"], COLORS["btn_danger"]
        base.update(kw)
        super().__init__(master, **base)
        self.bind("<Enter>", lambda e: self.configure(bg=self._hover_bg))
        self.bind("<Leave>", lambda e: self.configure(bg=self._normal_bg))


# ----------------------------------------------------------------------
# ToggleButton — pill-style toggle
# ----------------------------------------------------------------------
class ToggleButton(tk.Button):
    """Pill-style toggle used for binary selectors."""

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
# make_card — bordered card container with optional title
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
# VitalCard — single vital-sign reading card for the dashboard
# ----------------------------------------------------------------------
class VitalCard(tk.Frame):
    """A compact card showing one vital sign with its NEWS2 sub-score."""

    def __init__(self, master, label, units="", score_label="Score",
                 sensor_key="", **kw):
        super().__init__(master, bg=COLORS["surface"], highlightthickness=1,
                         highlightbackground=COLORS["border"], **kw)
        self.sensor_key = sensor_key

        # Score-coloured accent strip (left edge, 3px)
        self.accent = tk.Frame(self, bg=COLORS["border"], width=3)
        self.accent.pack(side="left", fill="y")

        body = tk.Frame(self, bg=COLORS["surface"])
        body.pack(side="left", fill="both", expand=True)

        # Header — vital name + units
        hdr = tk.Frame(body, bg=COLORS["surface"])
        hdr.pack(fill="x", padx=14, pady=(12, 0))
        tk.Label(hdr, text=label, font=(FONT_DISPLAY, 11, "bold"),
                 fg=COLORS["ink_muted"], bg=COLORS["surface"],
                 anchor="w").pack(side="left")
        tk.Label(hdr, text=units, font=(FONT_BODY, 9),
                 fg=COLORS["ink_muted"], bg=COLORS["surface"],
                 anchor="e").pack(side="right")

        # Value — large number display
        self.value_lbl = tk.Label(body, text="--", font=(FONT_DISPLAY, 30, "bold"),
                                  fg=COLORS["ink"], bg=COLORS["surface"],
                                  anchor="center")
        self.value_lbl.pack(fill="x", padx=14, pady=(4, 0))

        # Status line
        self.status_lbl = tk.Label(body, text="No reading", font=(FONT_BODY, 10),
                                   fg=COLORS["ink_muted"], bg=COLORS["surface"],
                                   anchor="center")
        self.status_lbl.pack(fill="x", padx=14)

        # Score badge
        self.score_frame = tk.Frame(body, bg=COLORS["surface"])
        self.score_frame.pack(fill="x", padx=14, pady=(4, 12))
        self.score_lbl = tk.Label(self.score_frame, text=f"{score_label}: --",
                                  font=(FONT_MONO, 9, "bold"),
                                  fg=COLORS["ink_muted"], bg=COLORS["score0_bg"],
                                  padx=8, pady=3)
        self.score_lbl.pack()

    def update(self, value_str, status="", score=None, score_ink=None,
               score_bg=None, status_ink=None):
        """Update the card display.

        Args:
            value_str: The numeric value as a string (e.g. "72") or "--"
            status: Status text (e.g. "Normal", "No reading")
            score: NEWS2 sub-score integer or None
            score_ink, score_bg: colours for the score badge
            status_ink: colour override for the status text
        """
        self.value_lbl.configure(text=value_str)
        self.status_lbl.configure(text=status)
        if status_ink:
            self.status_lbl.configure(fg=status_ink)
        else:
            self.status_lbl.configure(fg=COLORS["ink_muted"])

        if score is not None and score_ink and score_bg:
            self.score_lbl.configure(
                text=f"Score {score}",
                fg=score_ink, bg=score_bg)
            self.accent.configure(bg=score_ink)
        else:
            self.score_lbl.configure(
                text="Score: --",
                fg=COLORS["ink_muted"], bg=COLORS["score0_bg"])
            self.accent.configure(bg=COLORS["border"])

    def set_error(self):
        """Display the card in error / disconnected state."""
        self.value_lbl.configure(text="--", fg=COLORS["ink_muted"])
        self.status_lbl.configure(text="No reading", fg=COLORS["ink_muted"])
        self.score_lbl.configure(text="Score: --",
                                 fg=COLORS["ink_muted"], bg=COLORS["score0_bg"])
        self.accent.configure(bg=COLORS["border"])


# ----------------------------------------------------------------------
# News2Badge — large total-score display
# ----------------------------------------------------------------------
class News2Badge(tk.Frame):
    """Displays the aggregate NEWS2 total and clinical risk band."""

    def __init__(self, master, **kw):
        super().__init__(master, bg=COLORS["surface"], highlightthickness=2,
                         highlightbackground=COLORS["border"], **kw)
        self.configure(padx=20, pady=14)

        tk.Label(self, text="NEWS2 TOTAL SCORE", font=(FONT_MONO, 9, "bold"),
                 fg=COLORS["ink_muted"], bg=COLORS["surface"],
                 anchor="center").pack()

        self.total_lbl = tk.Label(self, text="-- / 15", font=(FONT_DISPLAY, 34, "bold"),
                                  fg=COLORS["ink"], bg=COLORS["surface"],
                                  anchor="center")
        self.total_lbl.pack(pady=(2, 0))

        self.risk_lbl = tk.Label(self, text="RISK: --", font=(FONT_DISPLAY, 12, "bold"),
                                 fg=COLORS["ink_muted"], bg=COLORS["surface"],
                                 anchor="center")
        self.risk_lbl.pack(pady=(0, 4))

        self.detail_lbl = tk.Label(self, text="", font=(FONT_MONO, 9),
                                   fg=COLORS["ink_muted"], bg=COLORS["surface"],
                                   anchor="center", wraplength=300)
        self.detail_lbl.pack()

    def update(self, total, risk, details=""):
        """Update the badge.

        Args:
            total: integer total score or None
            risk: "Low" / "Medium" / "High"
            details: component score breakdown string
        """
        if total is not None:
            self.total_lbl.configure(text=f"{total} / 15")
        else:
            self.total_lbl.configure(text="-- / 15")

        # Colour by risk
        if risk == "High":
            ink = COLORS["risk_high"]
            bg = COLORS["risk_high_bg"]
        elif risk == "Medium":
            ink = COLORS["risk_medium"]
            bg = COLORS["risk_medium_bg"]
        else:
            ink = COLORS["risk_low"]
            bg = COLORS["risk_low_bg"]

        self.total_lbl.configure(fg=ink)
        self.risk_lbl.configure(text=f"RISK: {risk}", fg=ink)
        self.configure(highlightbackground=ink)
        # Animate the fill colour
        for child in self.winfo_children():
            try:
                child.configure(bg=bg)
            except tk.TclError:
                pass
        try:
            self.configure(bg=bg)
        except tk.TclError:
            pass

        self.detail_lbl.configure(text=details, bg=bg, fg=ink)


# ----------------------------------------------------------------------
# tab_header — standard tab header (eyebrow + title + desc + divider)
# ----------------------------------------------------------------------
def tab_header(parent, eyebrow, title, desc=None, desc_wraplength=900):
    """Standard header used at the top of every tab."""
    hdr = tk.Frame(parent, bg=COLORS["bg"])
    hdr.pack(fill="x", padx=20, pady=(16, 8))
    tk.Label(hdr, text=eyebrow, font=(FONT_MONO, 9, "bold"),
             fg=COLORS["primary"], bg=COLORS["bg"],
             anchor="w").pack(fill="x")
    tk.Label(hdr, text=title, font=(FONT_DISPLAY, 16, "bold"),
             fg=COLORS["ink"], bg=COLORS["bg"],
             anchor="w").pack(fill="x", pady=(2, 0))
    if desc:
        tk.Label(hdr, text=desc, font=(FONT_BODY, 10),
                 fg=COLORS["ink_muted"], bg=COLORS["bg"],
                 anchor="w", justify="left",
                 wraplength=desc_wraplength).pack(fill="x", pady=(2, 0))
    tk.Frame(parent, bg=COLORS["border"], height=2).pack(fill="x", padx=20)


# ----------------------------------------------------------------------
# ScrollableTab — canvas-backed scrollable tab with mousewheel support
# ----------------------------------------------------------------------
class ScrollableTab(ttk.Frame):
    """Tab base with a scroll area + mousewheel handling.

    Replaces the copy-pasted canvas-scroller in the long tabs.  Content
    goes into `self.body` (the inner frame).  The inner frame's width
    tracks the canvas so content fills a maximized window instead of
    stopping at its natural width.
    """

    def __init__(self, master):
        super().__init__(master, style="Dashboard.TFrame")

        self._canvas = tk.Canvas(self, bg=COLORS["bg"], highlightthickness=0)
        vsb = ttk.Scrollbar(self, orient="vertical",
                            command=self._canvas.yview)
        self._canvas.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y")
        self._canvas.pack(side="left", fill="both", expand=True)

        self.body = tk.Frame(self._canvas, bg=COLORS["bg"])
        self._inner = self.body      # legacy name used by converted tabs
        self._win_id = self._canvas.create_window((0, 0), window=self.body,
                                                  anchor="nw")

        self.body.bind("<Configure>",
                       lambda e: self._canvas.configure(
                           scrollregion=self._canvas.bbox("all")))
        self._canvas.bind("<Configure>",
                          lambda e: self._canvas.itemconfig(self._win_id,
                                                            width=e.width))

        self._canvas.bind("<Enter>", self._bind_mousewheel)
        self._canvas.bind("<Leave>", self._unbind_mousewheel)
        self.body.bind("<Enter>", self._bind_mousewheel)
        self.body.bind("<Leave>", self._unbind_mousewheel)

    def _bind_mousewheel(self, event):
        self._canvas.bind_all("<MouseWheel>", self._on_mousewheel)
        self._canvas.bind_all("<Button-4>",
                              lambda e: self._canvas.yview_scroll(-1, "units"))
        self._canvas.bind_all("<Button-5>",
                              lambda e: self._canvas.yview_scroll(1, "units"))

    def _unbind_mousewheel(self, event):
        self._canvas.unbind_all("<MouseWheel>")
        self._canvas.unbind_all("<Button-4>")
        self._canvas.unbind_all("<Button-5>")

    def _on_mousewheel(self, event):
        self._canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")


# ----------------------------------------------------------------------
# placeholder helper — ghost text in Entry widgets
# ----------------------------------------------------------------------
def set_placeholder(entry, text):
    """Add placeholder behaviour to a tk.Entry."""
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
