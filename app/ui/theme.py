"""Design tokens, fonts, and the central theme/style pass — dark clinical
monitoring console (deep navy surfaces, cyan/sky accent).

Everything recolours through COLORS — nearly all widgets read these tokens,
so the palette swap carries the whole app.  The ttk widgets (Notebook,
Treeview, Scrollbar, Spinbox, Entry) use the OS default theme unless the
central `apply_theme(root)` pass runs — call it once in app.py before any
widget is built.  It also fixes the historic gap where every tab set
style="Dashboard.TFrame" without that style ever being defined.
"""

import platform

# ----------------------------------------------------------------------
# Fonts — resolved at import time, on purpose: modules do
# `from app.ui.theme import FONT_BODY`, which copies the NAME, so a
# runtime mutation would never propagate.  Windows keeps Segoe UI /
# Consolas; elsewhere (Linux desktops, the Pi) Fira Sans / Fira Code.
# Tk silently substitutes a fallback (DejaVu) when a family is missing.
# ----------------------------------------------------------------------
if platform.system() == "Windows":
    FONT_DISPLAY = "Segoe UI Semibold"
    FONT_BODY = "Segoe UI"
    FONT_MONO = "Consolas"
else:
    FONT_DISPLAY = "Fira Sans"
    FONT_BODY = "Fira Sans"
    FONT_MONO = "Fira Code"

# ----------------------------------------------------------------------
# Colour palette
# ----------------------------------------------------------------------
COLORS = {
    # Base surfaces
    "bg": "#0E1621",            # window / tab background
    "surface": "#182231",       # cards, tree rows, tab strip
    "surface_raised": "#1E2A3D",  # hover / scrollbar thumb
    "border": "#26344A",        # card borders, dividers, hairlines
    "ink": "#E6EDF7",           # primary text
    "ink_muted": "#8CA0B6",     # secondary text
    "field_bg": "#121C2B",      # entry / spinbox wells

    # Accent (cyan/sky)
    "primary": "#38BDF8",
    "primary_dark": "#0EA5E9",
    "primary_tint": "#0B2438",     # dark tint for hover / selection
    "primary_hover": "#7DD3FC",
    "on_primary": "#0B1622",       # text ON an accent fill
    "accent": "#38BDF8",           # semantic alias (chips, highlights)

    # Status
    "success": "#4ADE80",
    "warning": "#FB923C",
    "danger": "#F87171",
    "grid": "#24314A",             # chart grid / spine colour
    "chip_bg": "#111A29",          # status chip / pill background
    "btn_danger": "#DC2626",
    "btn_danger_hover": "#B91C1C",

    # NEWS2 score bands (ink, bg, border)
    "score0_ink": "#4ADE80",
    "score0_bg": "#12301F",
    "score0_border": "#1E4A33",
    "score1_ink": "#FACC15",
    "score1_bg": "#2A2410",
    "score1_border": "#4A3F1C",
    "score2_ink": "#FB923C",
    "score2_bg": "#2E1D10",
    "score2_border": "#4E2F1A",
    "score3_ink": "#F87171",
    "score3_bg": "#31171C",
    "score3_border": "#52252C",

    # Risk bands
    "risk_low": "#4ADE80",
    "risk_low_bg": "#12301F",
    "risk_medium": "#FB923C",
    "risk_medium_bg": "#2E1D10",
    "risk_high": "#F87171",
    "risk_high_bg": "#31171C",

    # JSON viewer syntax
    "json_bg": "#0B1420",
    "json_text": "#C9D6E4",
    "json_key": "#7DD3FC",
    "json_str": "#86EFAC",
    "json_num": "#FBBF24",

    # Matplotlib series colours (dark-friendly)
    "LINE_COLORS": ["#38BDF8", "#4ADE80", "#FBBF24", "#F87171",
                    "#A78BFA", "#2DD4BF"],
    "plot_hr": "#F87171",
    "plot_spo2": "#38BDF8",
    "plot_rr": "#4ADE80",
    "plot_temp": "#FBBF24",
    "plot_hum": "#2DD4BF",
    "plot_pres": "#A78BFA",
    "plot_raw": "#64748B",
    "plot_fast": "#38BDF8",
    "plot_slow": "#FBBF24",
    "plot_peak": "#F87171",
    "plot_news2": "#A78BFA",
    "plot_agent": "#A78BFA",

    # "Monitor" waveform panels (harmonized existing dark ECG/PPG look)
    "monitor_bg": "#071012",
    "monitor_trace": "#00E676",
    "monitor_grid": "#0E3A32",
    "monitor_spine": "#1A4A4A",
    "monitor_text": "#A0D8C8",
    "monitor_no_signal": "#FF5252",
    "monitor_simulated": "#F57C00",
    "monitor_raw_bg": "#050D0F",
    "monitor_ir": "#00E676",
    "monitor_red": "#FF5252",
    "monitor_raw_grid": "#0A2828",
    "monitor_raw_spine": "#1A4040",
    "monitor_raw_label": "#80B8A8",
}

# ----------------------------------------------------------------------
# ACVPU reference data
# ----------------------------------------------------------------------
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

# ----------------------------------------------------------------------
# Responsive breakpoints (pixels of available content width)
# ----------------------------------------------------------------------
STACK_BREAKPOINT = 760
COMPACT_BREAKPOINT = 520


def score_colors(score):
    """Return (ink, bg, border) for a NEWS2 score 0–3."""
    if score == 0:
        return COLORS["score0_ink"], COLORS["score0_bg"], COLORS["score0_border"]
    if score == 1:
        return COLORS["score1_ink"], COLORS["score1_bg"], COLORS["score1_border"]
    if score == 2:
        return COLORS["score2_ink"], COLORS["score2_bg"], COLORS["score2_border"]
    return COLORS["score3_ink"], COLORS["score3_bg"], COLORS["score3_border"]


# ----------------------------------------------------------------------
# Central style pass — call ONCE, before any widget is built
# ----------------------------------------------------------------------
def apply_theme(root):
    """Apply the dark clinical theme to root and all ttk widgets.

    Switches ttk to the 'clam' theme (the only built-in theme that
    honours per-widget style configuration on both Linux and Windows),
    defines the styles every tab already references (notably the
    previously-undefined Dashboard.TFrame), and darkens the matplotlib
    defaults.

    Returns the ttk.Style instance for reuse (e.g. responsive tab bar).
    """
    import tkinter.font as tkfont
    from tkinter import ttk

    style = ttk.Style(root)
    if "clam" in style.theme_names():
        style.theme_use("clam")

    # Tk named defaults — classic widgets created without font args
    for name in ("TkDefaultFont", "TkTextFont", "TkHeadingFont",
                 "TkMenuFont", "TkTooltipFont"):
        try:
            tkfont.nametofont(name).configure(family=FONT_BODY, size=10)
        except tk.TclError:
            pass
    try:
        tkfont.nametofont("TkFixedFont").configure(family=FONT_MONO, size=10)
    except tk.TclError:
        pass
    root.option_add("*insertBackground", COLORS["primary"])
    root.option_add("*selectBackground", COLORS["primary_tint"])
    root.option_add("*selectForeground", COLORS["ink"])

    # --- frames / notebook -------------------------------------------------
    style.configure(".", background=COLORS["bg"],
                    foreground=COLORS["ink"],
                    bordercolor=COLORS["border"],
                    focuscolor=COLORS["bg"])       # no dotted light ring
    style.configure("TFrame", background=COLORS["bg"])
    # Historically referenced by all 14 tabs but never defined.
    style.configure("Dashboard.TFrame", background=COLORS["bg"])

    style.configure("TNotebook", background=COLORS["bg"], borderwidth=0,
                    tabmargins=[0, 0, 0, 0])
    style.configure("TNotebook.Tab", background=COLORS["surface"],
                    foreground=COLORS["ink_muted"], borderwidth=0,
                    focuscolor=COLORS["bg"],
                    font=(FONT_BODY, 10, "bold"), padding=[14, 8])
    style.map("TNotebook.Tab",
              background=[("selected", COLORS["bg"]),
                          ("active", COLORS["surface_raised"])],
              foreground=[("selected", COLORS["accent"]),
                          ("active", COLORS["ink"])])

    # --- treeview ----------------------------------------------------------
    style.configure("Treeview", background=COLORS["surface"],
                    fieldbackground=COLORS["surface"],
                    foreground=COLORS["ink"],
                    bordercolor=COLORS["border"], rowheight=28,
                    font=(FONT_BODY, 10))
    style.configure("Treeview.Heading", background=COLORS["field_bg"],
                    foreground=COLORS["ink_muted"], relief="flat",
                    font=(FONT_BODY, 9, "bold"), padding=6)
    style.map("Treeview",
              background=[("selected", COLORS["primary_tint"])],
              foreground=[("selected", COLORS["ink"])])
    style.map("Treeview.Heading",
              background=[("active", COLORS["surface_raised"])])

    # --- scrollbars --------------------------------------------------------
    for orient in ("Vertical", "Horizontal"):
        style.configure(f"{orient}.TScrollbar",
                        background=COLORS["surface_raised"],
                        troughcolor=COLORS["bg"],
                        bordercolor=COLORS["bg"],
                        arrowcolor=COLORS["ink_muted"],
                        relief="flat", width=12)
        style.map(f"{orient}.TScrollbar",
                  background=[("active", COLORS["border"])])

    # --- entry-ish widgets -------------------------------------------------
    style.configure("TSpinbox", fieldbackground=COLORS["field_bg"],
                    background=COLORS["surface"], foreground=COLORS["ink"],
                    bordercolor=COLORS["border"],
                    lightcolor=COLORS["border"], darkcolor=COLORS["border"],
                    arrowcolor=COLORS["ink_muted"],
                    insertcolor=COLORS["ink"])
    style.configure("BigArrow.TSpinbox", arrowsize=22)  # dashboard BP dialog

    style.configure("TEntry", fieldbackground=COLORS["field_bg"],
                    foreground=COLORS["ink"], bordercolor=COLORS["border"],
                    insertcolor=COLORS["ink"],
                    lightcolor=COLORS["border"], darkcolor=COLORS["border"])
    style.configure("TCombobox", fieldbackground=COLORS["field_bg"],
                    background=COLORS["surface"], foreground=COLORS["ink"],
                    arrowcolor=COLORS["ink_muted"],
                    bordercolor=COLORS["border"],
                    selectbackground=COLORS["primary_tint"],
                    selectforeground=COLORS["ink"])
    style.map("TCombobox",
              fieldbackground=[("readonly", COLORS["field_bg"])],
              selectbackground=[("readonly", COLORS["field_bg"])],
              selectforeground=[("readonly", COLORS["ink"])])

    _apply_mpl_dark()
    return style


def _apply_mpl_dark():
    """Dark defaults for every matplotlib figure (graphs, tachogram, trends)."""
    try:
        import matplotlib
        import matplotlib.pyplot as plt
        matplotlib.rcParams.update({
            "figure.facecolor": COLORS["bg"],
            "axes.facecolor": COLORS["field_bg"],
            "axes.edgecolor": COLORS["border"],
            "axes.labelcolor": COLORS["ink_muted"],
            "text.color": COLORS["ink_muted"],
            "xtick.color": COLORS["ink_muted"],
            "ytick.color": COLORS["ink_muted"],
            "grid.color": COLORS["grid"],
            "legend.facecolor": COLORS["surface"],
            "legend.edgecolor": COLORS["border"],
            "axes.prop_cycle": plt.cycler(color=COLORS["LINE_COLORS"]),
            "savefig.facecolor": COLORS["bg"],
        })
    except ImportError:
        pass  # Pi builds without matplotlib keep working


def darken_toolbar(toolbar):
    """Restyle a matplotlib NavigationToolbar2Tk for the dark theme.

    The toolbar's buttons are classic Tk widgets and ignore rcParams, so
    they must be recoloured explicitly.  Call AFTER toolbar.update() when
    a toolbar is rebuilt.
    """
    import tkinter as tk
    try:
        toolbar.configure(background=COLORS["bg"])
    except tk.TclError:
        pass
    for w in toolbar.winfo_children():
        try:
            w.configure(bg=COLORS["surface_raised"], fg=COLORS["ink_muted"],
                        activebackground=COLORS["primary_tint"],
                        activeforeground=COLORS["accent"])
        except tk.TclError:
            pass
