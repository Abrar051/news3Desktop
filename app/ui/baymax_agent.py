"""Baymax — personal healthcare companion chat agent.

A floating avatar in the bottom-right corner of the dashboard.  Click to
expand into a chat panel powered by DeepSeek with full access to the
patient's current vitals and recent history.

The avatar is a hand-drawn Baymax (Big Hero 6) character rendered on a
Tkinter Canvas — white inflatable robot body, simple eyes, red heart.
"""

import tkinter as tk
from tkinter import ttk
import threading
import json
import time
import math

from app.ui.theme import COLORS, FONT_BODY, FONT_MONO, FONT_DISPLAY
from app.ui.widgets import FlatButton
from app.config.settings import (
    DEEPSEEK_API_URL, DEEPSEEK_MODEL, DEEPSEEK_TIMEOUT_S,
)


# ======================================================================
# DeepSeek API call (same pattern as ai_tab.py)
# ======================================================================
def _call_deepseek(api_key, messages, on_complete, on_error):
    """Call DeepSeek API in a background thread."""
    def _run():
        try:
            import urllib.request
            import urllib.error

            payload = json.dumps({
                "model": DEEPSEEK_MODEL,
                "messages": messages,
                "temperature": 0.3,
                "max_tokens": 800,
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

    t = threading.Thread(target=_run, name="baymax-api", daemon=True)
    t.start()


# ======================================================================
# Baymax avatar — canvas-drawn 2D character
# ======================================================================
class _BaymaxAvatar(tk.Canvas):
    """A canvas that draws a Baymax-inspired inflatable robot avatar.

    Rendered at ~80×100 px.  Minimal, friendly, recognisable.
    """

    WIDTH = 80
    HEIGHT = 100

    def __init__(self, master, **kw):
        super().__init__(master, width=self.WIDTH, height=self.HEIGHT,
                         bg=COLORS["bg"], highlightthickness=0,
                         cursor="hand2", **kw)
        self._draw()

    def _draw(self):
        w, h = self.WIDTH, self.HEIGHT
        cx, cy = w / 2, h / 2

        # --- Body: tall rounded white inflatable torso ---
        body_x1, body_y1 = cx - 26, cy - 8
        body_x2, body_y2 = cx + 26, cy + 42
        self.create_oval(body_x1, body_y1, body_x2, body_y2,
                         fill="#FFFFFF", outline="#D5DFE8", width=2,
                         tags="body")

        # --- Head: smaller oval slightly above body ---
        head_x1, head_y1 = cx - 18, cy - 35
        head_x2, head_y2 = cx + 18, cy + 0
        self.create_oval(head_x1, head_y1, head_x2, head_y2,
                         fill="#FFFFFF", outline="#D5DFE8", width=2,
                         tags="head")

        # --- Eyes: two black dots connected by a line ---
        eye_y = cy - 18
        eye_r = 3
        left_eye_x, right_eye_x = cx - 7, cx + 7
        self.create_line(left_eye_x, eye_y - 2, right_eye_x, eye_y - 2,
                         fill="#1A1A1A", width=2, tags="eye_line")
        self.create_oval(left_eye_x - eye_r, eye_y - eye_r,
                         left_eye_x + eye_r, eye_y + eye_r,
                         fill="#1A1A1A", outline="", tags="left_eye")
        self.create_oval(right_eye_x - eye_r, eye_y - eye_r,
                         right_eye_x + eye_r, eye_y + eye_r,
                         fill="#1A1A1A", outline="", tags="right_eye")

        # --- Arms: small rounded stubs on each side ---
        arm_y = cy + 8
        self.create_oval(cx - 34, arm_y - 5, cx - 24, arm_y + 10,
                         fill="#FFFFFF", outline="#D5DFE8", width=2,
                         tags="left_arm")
        self.create_oval(cx + 24, arm_y - 5, cx + 34, arm_y + 10,
                         fill="#FFFFFF", outline="#D5DFE8", width=2,
                         tags="right_arm")

        # --- Red heart on chest ---
        heart_cx, heart_cy = cx, cy + 16
        self._draw_heart(heart_cx, heart_cy, size=7)

        # --- Subtle belly highlight (makes it look 3D/inflatable) ---
        self.create_oval(cx - 12, cy - 2, cx + 12, cy + 24,
                         fill="", outline="#3A4A5E", width=1,
                         tags="belly_highlight")

    def _draw_heart(self, cx, cy, size=7):
        """Draw a small red heart at (cx, cy)."""
        # Two overlapping circles + triangle — simplified heart shape
        r = size / 2
        # Left circle
        self.create_oval(cx - size, cy - r, cx, cy + r,
                         fill="#E53935", outline="", tags="heart")
        # Right circle
        self.create_oval(cx, cy - r, cx + size, cy + r,
                         fill="#E53935", outline="", tags="heart")
        # Triangle (bottom point)
        self.create_polygon(
            cx - size, cy, cx + size, cy,
            cx, cy + size * 1.5,
            fill="#E53935", outline="", tags="heart")


# ======================================================================
# Chat panel — expands upward from the avatar
# ======================================================================
class _ChatPanel(tk.Frame):
    """The expanded chat bubble that appears when Baymax is clicked."""

    def __init__(self, master, registry, db, on_close, **kw):
        super().__init__(master, bg=COLORS["surface"], **kw)
        self.registry = registry
        self.db = db
        self._on_close = on_close
        self._api_key = self._load_api_key()
        self._history = []  # conversation messages for context

        self._build_ui()

    # ------------------------------------------------------------------
    def _load_api_key(self):
        """Try to load DeepSeek API key from DB (same store as AI tab)."""
        if self.db:
            try:
                return self.db.get_setting("deepseek_api_key")
            except Exception:
                pass
        return None

    # ------------------------------------------------------------------
    def _build_ui(self):
        # --- Header ---
        header = tk.Frame(self, bg=COLORS["primary"])
        header.pack(fill="x")

        tk.Label(header, text="🤖  Baymax",
                 font=(FONT_DISPLAY, 13, "bold"),
                 fg=COLORS["on_primary"], bg=COLORS["primary"],
                 padx=14, pady=8).pack(side="left")

        # Close button
        close_btn = tk.Label(header, text="✕",
                             font=(FONT_BODY, 14, "bold"),
                             fg=COLORS["on_primary"], bg=COLORS["primary"],
                             cursor="hand2", padx=12, pady=6)
        close_btn.pack(side="right")
        close_btn.bind("<Button-1>", lambda e: self._on_close())
        close_btn.bind("<Enter>", lambda e: close_btn.config(fg="#FCA5A5"))
        close_btn.bind("<Leave>", lambda e: close_btn.config(fg=COLORS["on_primary"]))

        # --- Conversation area ---
        chat_frame = tk.Frame(self, bg=COLORS["surface"])
        chat_frame.pack(fill="both", expand=True, padx=1, pady=1)

        self._chat_text = tk.Text(chat_frame, wrap="word",
                                  font=(FONT_BODY, 10),
                                  bg=COLORS["surface"], fg=COLORS["ink"],
                                  relief="flat", border=0,
                                  padx=12, pady=8,
                                  state="disabled", cursor="arrow",
                                  height=16, width=42)
        self._chat_text.pack(side="left", fill="both", expand=True)

        # Scrollbar
        vsb = ttk.Scrollbar(chat_frame, orient="vertical",
                            command=self._chat_text.yview)
        self._chat_text.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y")

        # Configure text tags
        self._chat_text.tag_configure("baymax", foreground=COLORS["primary"],
                                      font=(FONT_BODY, 10, "bold"))
        self._chat_text.tag_configure("user", foreground=COLORS["ink"],
                                      font=(FONT_BODY, 10))
        self._chat_text.tag_configure("error", foreground=COLORS["score3_ink"],
                                      font=(FONT_BODY, 9, "italic"))
        self._chat_text.tag_configure("thinking", foreground=COLORS["ink_muted"],
                                      font=(FONT_BODY, 9, "italic"))

        # --- Input bar ---
        input_frame = tk.Frame(self, bg=COLORS["border"], height=1)
        input_frame.pack(fill="x", side="bottom")

        self._entry = tk.Entry(input_frame, font=(FONT_BODY, 11),
                               bg=COLORS["field_bg"], fg=COLORS["ink"],
                               relief="flat", highlightthickness=1,
                               highlightbackground=COLORS["border"],
                               highlightcolor=COLORS["primary"])
        self._entry.pack(side="left", fill="x", expand=True,
                         padx=(10, 4), pady=8)
        self._entry.bind("<Return>", lambda e: self._send_message())
        self._entry.insert(0, "Ask Baymax about your health...")
        self._entry.config(fg=COLORS["ink_muted"])
        self._entry.bind("<FocusIn>", self._on_entry_focus_in)
        self._entry.bind("<FocusOut>", self._on_entry_focus_out)

        FlatButton(input_frame, "Send", command=self._send_message,
                   kind="primary").pack(side="right", padx=(0, 8), pady=8)

    def _on_entry_focus_in(self, event):
        if self._entry.get() == "Ask Baymax about your health...":
            self._entry.delete(0, "end")
            self._entry.config(fg=COLORS["ink"])

    def _on_entry_focus_out(self, event):
        if not self._entry.get().strip():
            self._entry.insert(0, "Ask Baymax about your health...")
            self._entry.config(fg=COLORS["ink_muted"])

    # ------------------------------------------------------------------
    # Greeting
    # ------------------------------------------------------------------
    def show_greeting(self):
        """Display Baymax's introduction."""
        self._append_baymax(
            "Hello. I am Baymax, your personal healthcare companion.\n\n"
            "I have access to your current vital signs and recent monitoring "
            "history. I can help you understand your NEWS2 score, explain "
            "what your readings mean, and answer questions about your health.\n\n"
            "How can I assist you today?"
        )

    # ------------------------------------------------------------------
    # Message handling
    # ------------------------------------------------------------------
    def _send_message(self):
        user_text = self._entry.get().strip()
        placeholder = "Ask Baymax about your health..."
        if not user_text or user_text == placeholder:
            return

        self._entry.delete(0, "end")
        self._append_user(user_text)

        if not self._api_key:
            self._append_error(
                "No DeepSeek API key configured. Please set your API key in "
                "the AI Analysis tab first (Settings → AI Analysis → API Key)."
            )
            return

        # Build context + send
        self._append_thinking("Baymax is thinking...")
        context = self._build_context()
        messages = self._build_messages(user_text, context)

        def on_done(content):
            self._remove_thinking()
            self._append_baymax(content)

        def on_err(msg):
            self._remove_thinking()
            self._append_error(f"I'm having trouble connecting: {msg}")

        _call_deepseek(self._api_key, messages, on_done, on_err)

    # ------------------------------------------------------------------
    # Context building
    # ------------------------------------------------------------------
    def _build_context(self):
        """Build a snapshot of current patient state for the AI."""
        parts = ["Current Patient Snapshot:\n"]

        # --- Live vitals from registry ---
        snap = self.registry.read_all() if self.registry else {}

        max3 = snap.get("max30102", {}) or {}
        hr = max3.get("heart_rate")
        spo2 = max3.get("spo2")
        if hr:
            parts.append(f"• Heart Rate: {hr} BPM")
        if spo2:
            parts.append(f"• SpO₂: {spo2}%")

        bme = snap.get("bme280", {}) or {}
        temp = bme.get("temperature_c")
        rr = bme.get("respiratory_rate")
        if temp:
            parts.append(f"• Temperature: {temp:.1f}°C")
        if rr:
            parts.append(f"• Respiratory Rate: {rr:.0f} bpm")

        mbp = snap.get("manual_bp", {}) or {}
        sbp = mbp.get("value")
        if sbp:
            parts.append(f"• Systolic BP: {sbp} mmHg")

        # ACVPU
        acvpu_data = snap.get("acvpu", {}) or {}
        acvpu_code = acvpu_data.get("code")
        if acvpu_code:
            parts.append(f"• ACVPU: {acvpu_code}")

        # Oxygen status
        mox = snap.get("manual_oxygen", {}) or {}
        o2 = mox.get("value")
        if o2:
            parts.append(f"• Oxygen: {o2}")

        # PPG-derived metrics
        raw = snap.get("max30102_raw", {}) or {}
        analysis = raw.get("analysis")
        if analysis:
            ppg_hr = analysis.get("hr")
            if ppg_hr:
                parts.append(f"• PPG Heart Rate: {ppg_hr} BPM")
            pi = analysis.get("pi", {}) or {}
            if pi.get("value"):
                parts.append(f"• Perfusion Index: {pi['value']:.1f}% "
                             f"({pi.get('trend', 'stable')})")
            hrv = analysis.get("hrv", {}) or {}
            if hrv.get("sdnn_ms"):
                parts.append(f"• HRV (SDNN): {hrv['sdnn_ms']:.0f} ms")
            quality = analysis.get("signal_quality", {}) or {}
            if quality.get("score"):
                parts.append(f"• Signal Quality: {quality['score']}/100")

        # --- Recent history from DB ---
        if self.db:
            try:
                recent = self.db.query_readings(limit=5)
                if recent:
                    parts.append("\nLast 5 readings:")
                    for r in recent:
                        ts = (r.get("timestamp") or "")[:16].replace("T", " ")
                        h = r.get("heart_rate") or "—"
                        s = r.get("spo2") or "—"
                        n = r.get("news2_total")
                        n_str = f"NEWS2={n}" if n is not None else ""
                        risk = r.get("clinical_risk") or ""
                        parts.append(f"  {ts}: HR={h}, SpO₂={s} "
                                     f"{n_str} {risk}".strip())
            except Exception:
                pass

        # --- Patient profile ---
        if self.db:
            try:
                profile = self.db.get_latest_patient_profile()
                if profile:
                    parts.append("\nPatient Profile:")
                    if profile.get("age"):
                        parts.append(f"• Age: {profile['age']}")
                    if profile.get("sex"):
                        parts.append(f"• Sex: {profile['sex']}")
                    if profile.get("bmi"):
                        parts.append(f"• BMI: {profile['bmi']:.1f}")
                    if profile.get("smoking_status"):
                        parts.append(f"• Smoking: {profile['smoking_status']}")
                    if profile.get("medical_conditions"):
                        try:
                            conds = json.loads(profile["medical_conditions"])
                            if conds:
                                parts.append(f"• Conditions: {', '.join(conds)}")
                        except Exception:
                            pass
            except Exception:
                pass

        return "\n".join(parts)

    # ------------------------------------------------------------------
    # Prompt building
    # ------------------------------------------------------------------
    def _build_messages(self, user_text, context):
        system_msg = (
            "You are Baymax, a warm, friendly, and caring personal healthcare "
            "companion integrated into a NEWS2 patient monitoring dashboard. "
            "Your personality is gentle, polite, and reassuring — like the "
            "character Baymax from Big Hero 6.\n\n"
            "Key traits:\n"
            "- Speak in a calm, clear, and compassionate tone.\n"
            "- Use simple, non-technical language the patient can understand.\n"
            "- You have access to the patient's real-time vitals and history.\n"
            "- Explain what the numbers mean in practical terms.\n"
            "- If something looks concerning, say so gently and suggest "
            "speaking with a doctor or nurse.\n"
            "- Never make a diagnosis or prescribe treatment.\n"
            "- Always remind the patient to follow their doctor's advice.\n"
            "- Keep responses concise (2-4 short paragraphs max).\n"
            "- Address the patient directly (\"you\", \"your\").\n\n"
            "You are NOT a replacement for medical professionals. You are "
            "a helpful companion that explains health data.\n\n"
        )

        user_msg = (
            f"Here is the patient's current data:\n\n{context}\n\n"
            f"The patient says: \"{user_text}\"\n\n"
            f"Respond as Baymax — warm, clear, and reassuring."
        )

        # Keep a short conversation history (last 4 exchanges)
        conv = []
        for entry in self._history[-8:]:
            conv.append(entry)

        return [
            {"role": "system", "content": system_msg},
        ] + conv + [
            {"role": "user", "content": user_msg},
        ]

    # ------------------------------------------------------------------
    # Text display helpers
    # ------------------------------------------------------------------
    def _append_baymax(self, text):
        self._chat_text.config(state="normal")
        if self._chat_text.get("1.0", "end-1c").strip():
            self._chat_text.insert("end", "\n\n")
        self._chat_text.insert("end", "Baymax: ", "baymax")
        self._chat_text.insert("end", text, "user")
        self._chat_text.see("end")
        self._chat_text.config(state="disabled")
        self._history.append({"role": "assistant", "content": text})

    def _append_user(self, text):
        self._chat_text.config(state="normal")
        if self._chat_text.get("1.0", "end-1c").strip():
            self._chat_text.insert("end", "\n\n")
        self._chat_text.insert("end", "You: ", "baymax")
        self._chat_text.insert("end", text, "user")
        self._chat_text.see("end")
        self._chat_text.config(state="disabled")
        self._history.append({"role": "user", "content": text})

    def _append_error(self, text):
        self._chat_text.config(state="normal")
        if self._chat_text.get("1.0", "end-1c").strip():
            self._chat_text.insert("end", "\n\n")
        self._chat_text.insert("end", text, "error")
        self._chat_text.see("end")
        self._chat_text.config(state="disabled")

    def _append_thinking(self, text):
        self._thinking_id = self._chat_text.index("end-1c")
        self._chat_text.config(state="normal")
        if self._chat_text.get("1.0", "end-1c").strip():
            self._chat_text.insert("end", "\n\n")
        self._chat_text.insert("end", text, "thinking")
        self._chat_text.see("end")
        self._chat_text.config(state="disabled")

    def _remove_thinking(self):
        """Remove the 'thinking...' placeholder."""
        self._chat_text.config(state="normal")
        # Find and delete the thinking text
        content = self._chat_text.get("1.0", "end-1c")
        if "Baymax is thinking..." in content:
            self._chat_text.delete("1.0", "end")
            # Re-insert everything except the thinking text
            new_content = content.replace("\n\nBaymax is thinking...", "")
            new_content = new_content.replace("Baymax is thinking...", "")
            self._chat_text.insert("1.0", new_content)
        self._chat_text.config(state="disabled")


# ======================================================================
# Main Baymax widget — floating avatar + expandable chat panel
# ======================================================================
class BaymaxChat(tk.Frame):
    """Floating Baymax avatar in the bottom-right corner of the dashboard.

    Collapsed: shows the cute Baymax avatar (~80×100 px).
    Expanded: shows a full chat panel (~380×520 px) above the avatar.

    Usage (in app.py):
        baymax = BaymaxChat(root, registry, db)
        baymax.place(relx=1.0, rely=1.0, anchor="se", x=-24, y=-24)
    """

    def __init__(self, master, registry, db=None, **kw):
        super().__init__(master, bg=COLORS["bg"], **kw)
        self.registry = registry
        self.db = db
        self._expanded = False

        # --- Collapsed state: just the avatar ---
        self._avatar = _BaymaxAvatar(self)
        self._avatar.pack()
        self._avatar.bind("<Button-1>", lambda e: self._toggle())

        # Chat panel (created once, shown/hidden)
        self._chat = None

        # Subtle pulse animation
        self._pulse_phase = 0.0
        self._animate_pulse()

    # ------------------------------------------------------------------
    def _toggle(self):
        if self._expanded:
            self._collapse()
        else:
            self._expand()

    def _expand(self):
        """Show the chat panel above the avatar."""
        if self._chat is None:
            self._chat = _ChatPanel(
                self.master, self.registry, self.db,
                on_close=self._collapse,
            )

        # Position the chat panel above the avatar
        self._chat.place(
            relx=1.0, rely=1.0, anchor="se",
            x=-12, y=-(self._avatar.HEIGHT + 16),
            width=390, height=500,
        )
        self._chat.lift()
        self._expanded = True

        # Greet on first open
        if not hasattr(self, '_greeted'):
            self._greeted = True
            self.after(300, self._chat.show_greeting)

    def _collapse(self):
        """Hide the chat panel."""
        if self._chat:
            self._chat.place_forget()
        self._expanded = False

    # ------------------------------------------------------------------
    # Subtle pulse animation on the avatar
    # ------------------------------------------------------------------
    def _animate_pulse(self):
        """Gently scale the avatar up and down for a breathing effect."""
        self._pulse_phase += 0.05
        scale = 1.0 + 0.03 * math.sin(self._pulse_phase)

        # Apply subtle scale by changing the canvas size
        # (Keep it simple — just a tiny periodic shift)
        self._avatar.pack_configure(pady=int((scale - 1.0) * 6))

        self.after(80, self._animate_pulse)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def greet(self):
        """Programmatically expand and show greeting."""
        if not self._expanded:
            self._expand()
        elif self._chat:
            self._chat.show_greeting()
