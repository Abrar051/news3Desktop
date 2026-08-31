"""AI Based Analysis tab — DeepSeek LLM clinical interpretation of patient data."""

import tkinter as tk
from tkinter import ttk
import threading
import json
import math
import re
from datetime import datetime, timezone, timedelta

from app.ui.theme import COLORS, FONT_BODY, FONT_MONO, FONT_DISPLAY
from app.ui.widgets import FlatButton, make_card
from app.config.settings import DEEPSEEK_API_URL, DEEPSEEK_MODEL, DEEPSEEK_TIMEOUT_S


# ---------------------------------------------------------------------------
# Time-range presets
# ---------------------------------------------------------------------------
TIME_RANGES = {
    "Last 15 minutes": 15 * 60,
    "Last 30 minutes": 30 * 60,
    "Last 1 hour":     60 * 60,
    "Last 2 hours":     2 * 60 * 60,
    "Last 4 hours":     4 * 60 * 60,
    "Last 8 hours":     8 * 60 * 60,
    "Last 24 hours":   24 * 60 * 60,
    "All available":    None,
}

DB_KEY_NAME = "deepseek_api_key"


# ---------------------------------------------------------------------------
# Statistical helpers (compute stats for the prompt, not displayed)
# ---------------------------------------------------------------------------
def _compute_stats(rows):
    """Compute descriptive statistics from a list of reading dicts.

    Returns a dict with mean, std, min, max, count for each numeric column,
    plus risk/ACVPU distributions and time-range info.
    """
    if not rows:
        return None

    fields = [
        ("heart_rate",        "Heart Rate",         "BPM"),
        ("spo2",              "SpO₂",               "%"),
        ("respiratory_rate",  "Respiratory Rate",   "bpm"),
        ("temperature_c",     "Temperature",        "°C"),
        ("systolic_bp",       "Systolic BP",        "mmHg"),
        ("news2_total",       "NEWS2 Total",        ""),
    ]

    result = {"count": len(rows), "fields": {}}

    timestamps = [r.get("timestamp", "") for r in rows if r.get("timestamp")]
    if timestamps:
        result["time_first"] = timestamps[-1]
        result["time_last"] = timestamps[0]

    for key, label, unit in fields:
        vals = [r.get(key) for r in rows if r.get(key) is not None]
        if not vals:
            result["fields"][key] = {"label": label, "unit": unit, "count": 0}
            continue
        n = len(vals)
        mean = sum(vals) / n
        variance = sum((v - mean) ** 2 for v in vals) / (n - 1) if n > 1 else 0
        std = math.sqrt(variance)
        result["fields"][key] = {
            "label": label, "unit": unit,
            "count": n, "mean": mean, "std": std,
            "min": min(vals), "max": max(vals),
        }

    risk_counts = {"Low": 0, "Medium": 0, "High": 0, "Unknown": 0}
    for r in rows:
        risk = r.get("clinical_risk") or "Unknown"
        risk_counts[risk] = risk_counts.get(risk, 0) + 1
    result["risk_dist"] = risk_counts

    acvpu_counts = {}
    for r in rows:
        code = r.get("acvpu_code") or "-"
        acvpu_counts[code] = acvpu_counts.get(code, 0) + 1
    result["acvpu_dist"] = acvpu_counts

    o2_counts = {"air": 0, "oxygen": 0}
    for r in rows:
        aoo = r.get("air_or_oxygen") or "air"
        o2_counts[aoo] = o2_counts.get(aoo, 0) + 1
    result["o2_dist"] = o2_counts

    return result


def _format_stats_text(stats):
    """Render the stats dict as a compact text block for the DeepSeek prompt."""
    if not stats:
        return "No data available for the selected time range."

    lines = [f"Readings analysed: {stats['count']}"]
    if stats.get("time_first") and stats.get("time_last"):
        t0 = _fmt_ts(stats["time_first"])
        t1 = _fmt_ts(stats["time_last"])
        lines.append(f"Time range: {t0} → {t1}")
    lines.append("")

    for key, f in stats["fields"].items():
        if f["count"] == 0:
            lines.append(f"{f['label']}: no data")
            continue
        unit_str = f" {f['unit']}" if f["unit"] else ""
        lines.append(
            f"{f['label']}: mean={f['mean']:.1f}{unit_str}, "
            f"SD={f['std']:.1f}, min={f['min']:.1f}, "
            f"max={f['max']:.1f} (n={f['count']})"
        )

    lines.append("")
    risk_parts = []
    for risk in ["Low", "Medium", "High"]:
        c = stats["risk_dist"].get(risk, 0)
        pct = (c / stats["count"] * 100) if stats["count"] else 0
        risk_parts.append(f"{risk}: {c} ({pct:.0f}%)")
    lines.append(f"Risk distribution: {'  |  '.join(risk_parts)}")

    if stats["acvpu_dist"]:
        acvpu_parts = []
        for code, count in sorted(stats["acvpu_dist"].items()):
            pct = (count / stats["count"] * 100) if stats["count"] else 0
            acvpu_parts.append(f"{code}: {count} ({pct:.0f}%)")
        lines.append(f"ACVPU: {'  |  '.join(acvpu_parts)}")

    o2_parts = []
    for support in ["air", "oxygen"]:
        c = stats["o2_dist"].get(support, 0)
        pct = (c / stats["count"] * 100) if stats["count"] else 0
        o2_parts.append(f"{support}: {c} ({pct:.0f}%)")
    lines.append(f"Breathing support: {'  |  '.join(o2_parts)}")

    return "\n".join(lines)


def _fmt_ts(ts_str):
    if not ts_str:
        return "?"
    s = ts_str.replace("T", " ").replace("Z", "")
    return s[:19] if len(s) > 19 else s


# ---------------------------------------------------------------------------
# DeepSeek API
# ---------------------------------------------------------------------------
def _build_prompt(stats_text):
    """Build the messages payload for DeepSeek — ask for structured output."""
    system_msg = (
        "You are a clinical decision-support assistant integrated into a NEWS2 "
        "patient monitoring dashboard. You will receive statistical summaries "
        "of vital signs collected from bedside sensors.\n\n"
        "Analyse the data and respond using EXACTLY this format:\n\n"
        "## Clinical Summary\n"
        "Write 2-3 clear sentences summarising the patient's overall state "
        "based on the data. Mention the NEWS2 total trend, any out-of-range "
        "parameters, and the dominant risk band.\n\n"
        "## Key Findings\n"
        "Bullet list (use •) of 3-5 specific observations from the data:\n"
        "- Note which parameters are normal vs. concerning\n"
        "- Mention the range and variability (e.g. 'HR stable at 70-75 BPM')\n"
        "- Flag any parameter with significant spread\n\n"
        "## Risk Assessment\n"
        "Interpret the NEWS2 score distribution and risk bands. Is the patient "
        "mostly Low, Medium, or High risk? Is risk increasing or stable?\n\n"
        "## Recommendations\n"
        "2-4 actionable, specific suggestions based on what the data shows "
        "(e.g. 'Consider more frequent SpO₂ monitoring due to variability', "
        "'Re-assess ACVPU if confusion noted').\n\n"
        "## Disclaimer\n"
        "Exactly: 'This is an AI-generated decision-support aid. Clinical "
        "judgement must take precedence. Follow local NEWS2 protocol.'\n\n"
        "IMPORTANT: Keep each section short and focused. Use plain language "
        "suitable for a busy clinician. Do NOT invent patient details. "
        "Use the exact section headings (## Name) as specified above."
    )

    user_msg = (
        "Please analyse the following NEWS2 patient monitoring data:\n\n"
        f"{stats_text}"
    )

    return [
        {"role": "system", "content": system_msg},
        {"role": "user", "content": user_msg},
    ]


def _call_deepseek(api_key, messages, on_complete, on_error):
    """Call DeepSeek API in a background thread."""
    def _run():
        try:
            import urllib.request
            import urllib.error

            payload = json.dumps({
                "model": DEEPSEEK_MODEL,
                "messages": messages,
                "temperature": 0.2,
                "max_tokens": 1200,
                "stream": False,
            }).encode("utf-8")

            req = urllib.request.Request(DEEPSEEK_API_URL, data=payload)
            req.add_header("Content-Type", "application/json")
            req.add_header("Authorization", f"Bearer {api_key}")

            resp = urllib.request.urlopen(req, timeout=DEEPSEEK_TIMEOUT_S)
            body = json.loads(resp.read().decode("utf-8"))
            content = body["choices"][0]["message"]["content"]
            on_complete(content)

        except urllib.error.HTTPError as e:
            err_body = e.read().decode("utf-8", errors="replace")
            try:
                err_json = json.loads(err_body)
                msg = err_json.get("error", {}).get("message", str(e))
            except Exception:
                msg = f"HTTP {e.code}: {err_body[:200]}"
            on_error(msg)
        except Exception as e:
            on_error(str(e))

    t = threading.Thread(target=_run, name="deepseek-api", daemon=True)
    t.start()


# ---------------------------------------------------------------------------
# Rich-text response renderer
# ---------------------------------------------------------------------------
def _render_rich_response(text_widget, raw_text):
    """Parse an AI response with ## headings, • bullets, and **bold**, apply styled tags."""
    text_widget.configure(state="normal")
    text_widget.delete("1.0", "end")

    bg = COLORS["field_bg"]
    text_widget.tag_configure("h2", font=(FONT_DISPLAY, 13, "bold"),
                               foreground=COLORS["primary"],
                               spacing1=14, spacing3=4)
    text_widget.tag_configure("bold", font=(FONT_BODY, 10, "bold"),
                               foreground=COLORS["ink"])
    text_widget.tag_configure("bullet", font=(FONT_BODY, 10),
                               foreground=COLORS["ink"],
                               lmargin1=16, lmargin2=24, spacing1=1)
    text_widget.tag_configure("disclaimer", font=(FONT_BODY, 8, "italic"),
                               foreground=COLORS["ink_muted"],
                               spacing1=14, lmargin1=0, lmargin2=0)
    text_widget.tag_configure("body", font=(FONT_BODY, 10),
                               foreground=COLORS["ink"],
                               lmargin1=0, lmargin2=0, spacing1=3)
    text_widget.tag_configure("placeholder", font=(FONT_BODY, 10, "italic"),
                               foreground=COLORS["ink_muted"])

    text_widget.configure(bg=bg)

    lines = raw_text.strip().split("\n")
    in_bullet_block = False

    for line in lines:
        stripped = line.strip()
        if not stripped:
            if not in_bullet_block:
                text_widget.insert("end", "\n")
            in_bullet_block = False
            continue

        # Section headings
        if stripped.startswith("## "):
            text_widget.insert("end", stripped[3:] + "\n", "h2")
            in_bullet_block = False
            continue

        # Alternative heading: **Name** or **Name:** on its own
        m = re.match(r"^\*\*([^*]+)\*\*:?\s*$", stripped)
        if m:
            text_widget.insert("end", m.group(1) + "\n", "h2")
            in_bullet_block = False
            continue

        # Bullet points
        if stripped.startswith(("•", "-", "*")) and len(stripped) > 1:
            txt = stripped[1:].strip() if stripped[0] in "•-*" else stripped
            text_widget.insert("end", "• " + txt + "\n", "bullet")
            in_bullet_block = True
            continue

        # Disclaimer line
        if "disclaimer" in stripped.lower() or "decision-support" in stripped.lower():
            text_widget.insert("end", stripped + "\n", "disclaimer")
            in_bullet_block = False
            continue

        # Inline bold
        if "**" in stripped:
            parts = re.split(r"(\*\*[^*]+\*\*)", stripped)
            for part in parts:
                if part.startswith("**") and part.endswith("**"):
                    text_widget.insert("end", part[2:-2], "bold")
                else:
                    text_widget.insert("end", part, "body")
            text_widget.insert("end", "\n")
            in_bullet_block = False
            continue

        # Regular body text
        text_widget.insert("end", stripped + "\n", "body")
        in_bullet_block = False

    text_widget.configure(state="disabled")


# ---------------------------------------------------------------------------
# AI Analysis Tab
# ---------------------------------------------------------------------------
class AiAnalysisTab(ttk.Frame):
    """Tab that sends statistical summaries to DeepSeek for AI-generated
    clinical interpretation.  API key is persisted in the app database."""

    def __init__(self, parent, db):
        super().__init__(parent)
        self.db = db
        self.api_key = None
        self._loading = False
        self._load_dot_count = 0
        self._load_job = None
        self.configure(style="Dashboard.TFrame")

        self._build_config_bar()
        self._build_response_area()

        # Restore saved API key from database
        self._restore_key()

    # ------------------------------------------------------------------
    # Config bar — API key + range + run
    # ------------------------------------------------------------------
    def _build_config_bar(self):
        outer, inner = make_card(self, "Configuration")
        outer.pack(fill="x", padx=0, pady=(4, 8))

        # Row 1 — API key
        row1 = tk.Frame(inner, bg=COLORS["surface"])
        row1.pack(fill="x", pady=(0, 6))

        tk.Label(row1, text="DeepSeek API Key:", font=(FONT_BODY, 9, "bold"),
                 fg=COLORS["ink_muted"], bg=COLORS["surface"]).pack(
                     side="left", padx=(0, 6))

        self.key_var = tk.StringVar()
        self.key_entry = tk.Entry(row1, textvariable=self.key_var,
                                   font=(FONT_BODY, 9), width=44,
                                   bg=COLORS["field_bg"], relief="flat",
                                   show="•",
                                   highlightthickness=1,
                                   highlightbackground=COLORS["border"],
                                   highlightcolor=COLORS["primary"])
        self.key_entry.pack(side="left", padx=4)

        FlatButton(row1, "Save Key", command=self._save_key,
                   kind="secondary").pack(side="left", padx=4)
        FlatButton(row1, "Delete Key", command=self._delete_key,
                   kind="ghost").pack(side="left", padx=2)

        self.key_status = tk.Label(row1, text="", font=(FONT_BODY, 8),
                                    bg=COLORS["surface"])
        self.key_status.pack(side="left", padx=8)

        # Row 2 — range + run
        row2 = tk.Frame(inner, bg=COLORS["surface"])
        row2.pack(fill="x")

        tk.Label(row2, text="Analyse:", font=(FONT_BODY, 9, "bold"),
                 fg=COLORS["ink_muted"], bg=COLORS["surface"]).pack(
                     side="left", padx=(0, 6))

        self.range_var = tk.StringVar(value="Last 1 hour")
        range_menu = ttk.Combobox(row2, textvariable=self.range_var,
                                   values=list(TIME_RANGES.keys()),
                                   state="readonly", width=18,
                                   font=(FONT_BODY, 9))
        range_menu.pack(side="left", padx=4)

        self.run_btn = FlatButton(row2, "▶  Run Analysis",
                                   command=self.run_analysis, kind="primary")
        self.run_btn.pack(side="left", padx=(12, 0))

        self.status_lbl = tk.Label(row2, text="Ready",
                                    font=(FONT_BODY, 10, "bold"),
                                    fg=COLORS["ink_muted"],
                                    bg=COLORS["surface"])
        self.status_lbl.pack(side="right", padx=8)

        self.timer_lbl = tk.Label(row2, text="", font=(FONT_MONO, 9),
                                   fg=COLORS["ink_muted"],
                                   bg=COLORS["surface"])
        self.timer_lbl.pack(side="right", padx=4)

    # ------------------------------------------------------------------
    # Key management
    # ------------------------------------------------------------------
    def _restore_key(self):
        """Load a previously saved API key from the database."""
        saved = self.db.get_setting(DB_KEY_NAME)
        if saved:
            self.api_key = saved
            self.key_var.set(saved)
            self.key_status.configure(
                text="✓ Key loaded from database", fg=COLORS["score0_ink"])
        else:
            self.key_status.configure(
                text="No key saved", fg=COLORS["ink_muted"])

    def _save_key(self):
        key = self.key_var.get().strip()
        if key:
            self.api_key = key
            self.db.set_setting(DB_KEY_NAME, key)
            self.key_status.configure(
                text="✓ Key saved to database", fg=COLORS["score0_ink"])
        else:
            self.api_key = None
            self.db.delete_setting(DB_KEY_NAME)
            self.key_status.configure(
                text="Key cleared", fg=COLORS["ink_muted"])

    def _delete_key(self):
        self.api_key = None
        self.key_var.set("")
        self.db.delete_setting(DB_KEY_NAME)
        self.key_status.configure(
            text="✗ Key deleted from database", fg=COLORS["score3_ink"])

    # ------------------------------------------------------------------
    # Response area
    # ------------------------------------------------------------------
    def _build_response_area(self):
        outer, inner = make_card(self, "AI Clinical Analysis")
        outer.pack(fill="both", expand=True, padx=0, pady=(0, 4))

        self.response_text = tk.Text(
            inner,
            font=(FONT_BODY, 10),
            fg=COLORS["ink"],
            bg=COLORS["field_bg"],
            relief="flat", borderwidth=0,
            wrap="word", state="disabled",
            padx=20, pady=16,
        )
        resp_scroll = ttk.Scrollbar(inner, orient="vertical",
                                     command=self.response_text.yview)
        self.response_text.configure(yscrollcommand=resp_scroll.set)
        resp_scroll.pack(side="right", fill="y")
        self.response_text.pack(side="left", fill="both", expand=True)

        self._show_welcome()

    def _show_welcome(self):
        """Display the welcome / getting-started message."""
        self.response_text.configure(state="normal")
        self.response_text.delete("1.0", "end")

        bg = COLORS["field_bg"]
        self.response_text.tag_configure("h2", font=(FONT_DISPLAY, 13, "bold"),
                                          foreground=COLORS["primary"],
                                          spacing1=14, spacing3=6)
        self.response_text.tag_configure("body", font=(FONT_BODY, 10),
                                          foreground=COLORS["ink_muted"],
                                          lmargin1=0, lmargin2=0, spacing1=4)
        self.response_text.tag_configure("step", font=(FONT_BODY, 10),
                                          foreground=COLORS["ink"],
                                          lmargin1=12, lmargin2=20, spacing1=2)

        self.response_text.insert("end", "AI-Based Clinical Analysis\n", "h2")
        self.response_text.insert("end",
            "Get an AI-powered interpretation of your patient's vital sign "
            "trends using DeepSeek.\n\n", "body")
        self.response_text.insert("end",
            "1.  Enter your DeepSeek API key and click  Save Key  — "
            "it will be stored securely in the local database\n", "step")
        self.response_text.insert("end",
            "2.  Choose a time range from the dropdown\n", "step")
        self.response_text.insert("end",
            "3.  Click  ▶ Run Analysis\n\n", "step")
        self.response_text.insert("end",
            "🔒  Your key is saved only in the local SQLite database on this "
            "device. It is never sent anywhere except directly to the "
            "DeepSeek API.\n\n", "body")
        self.response_text.insert("end",
            "🔑  Get a free API key at  platform.deepseek.com/api_keys", "body")

        self.response_text.configure(state="disabled")

    def _set_response_text(self, text):
        self.response_text.configure(state="normal")
        self.response_text.delete("1.0", "end")
        self.response_text.insert("1.0", text, "placeholder")
        self.response_text.configure(state="disabled")

    # ------------------------------------------------------------------
    # Loading animation
    # ------------------------------------------------------------------
    def _start_loading(self):
        self._loading = True
        self._load_dot_count = 0
        self._load_start = datetime.now()
        self.run_btn.configure(state="disabled")
        self._animate_loading()

    def _stop_loading(self):
        self._loading = False
        if self._load_job:
            self.after_cancel(self._load_job)
            self._load_job = None
        self.run_btn.configure(state="normal")
        elapsed = (datetime.now() - self._load_start).total_seconds()
        self.timer_lbl.configure(text=f"({elapsed:.1f}s)")

    def _animate_loading(self):
        if not self._loading:
            return
        dots = "." * ((self._load_dot_count % 3) + 1)
        self._load_dot_count += 1
        self.status_lbl.configure(
            text=f"⏳ Analysing{dots.ljust(3)}",
            fg=COLORS["primary"])
        self._load_job = self.after(400, self._animate_loading)

    # ------------------------------------------------------------------
    # Run analysis
    # ------------------------------------------------------------------
    def run_analysis(self):
        """Gather data, compute stats, send to DeepSeek."""
        if self._loading:
            return

        if not self.api_key:
            self._set_response_text(
                "⚠  No API Key Configured\n\n"
                "Enter your DeepSeek API key in the field above and click "
                "Save Key, then try again.\n\n"
                "Get a free key at: platform.deepseek.com/api_keys"
            )
            self.status_lbl.configure(
                text="⚠ Missing API key", fg=COLORS["score3_ink"])
            return

        # Time range
        range_label = self.range_var.get()
        max_age_s = TIME_RANGES.get(range_label)
        since = None
        if max_age_s is not None:
            since_dt = datetime.now(timezone.utc) - timedelta(seconds=max_age_s)
            since = since_dt.isoformat().replace("+00:00", "Z")

        # Fetch data
        rows = self.db.query_readings(limit=10000, offset=0, since=since)
        if not rows:
            self._set_response_text(
                "📭  No Data Available\n\n"
                "No readings found for the selected time range. "
                "Let the dashboard collect some data first "
                "(use --simulate if you don't have sensors connected), "
                "then try again."
            )
            self.status_lbl.configure(text="No data", fg=COLORS["ink_muted"])
            return

        # Compute stats (sent to LLM, not displayed)
        stats = _compute_stats(rows)
        stats_text = _format_stats_text(stats)

        # Show loading
        self._set_response_text("")
        self._start_loading()
        self.timer_lbl.configure(text="")

        messages = _build_prompt(stats_text)

        def on_complete(content):
            self.after(0, lambda: self._on_analysis_done(content))

        def on_error(err_msg):
            self.after(0, lambda: self._on_analysis_error(err_msg))

        _call_deepseek(self.api_key, messages, on_complete, on_error)

    def _on_analysis_done(self, content):
        self._stop_loading()
        _render_rich_response(self.response_text, content)
        self.status_lbl.configure(text="✓ Analysis complete",
                                  fg=COLORS["score0_ink"])

    def _on_analysis_error(self, err_msg):
        self._stop_loading()
        self._set_response_text(
            "⚠  API Error\n\n"
            f"{err_msg}\n\n"
            "Check your API key (Account → API Keys at platform.deepseek.com) "
            "and internet connection, then try again."
        )
        self.status_lbl.configure(text="✗ API Error", fg=COLORS["score3_ink"])
