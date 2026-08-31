# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the portable NEWS2+ bundle (onedir).

Built by GitHub Actions on ubuntu-22.04 (glibc 2.35) and windows-latest —
see .github/workflows/build-portable.yml. One spec, both OSes.
"""

import os

ROOT = os.path.dirname(os.path.abspath(SPECPATH))  # spec lives in packaging/

a = Analysis(
    [os.path.join(ROOT, "launcher.py")],
    pathex=[ROOT, os.path.join(ROOT, "news2plus-web")],
    binaries=[],
    datas=[
        # server.py (bundled as top-level module `server`) serves
        # fallback_index.html from its own directory = _MEIPASS root.
        (os.path.join(ROOT, "news2plus-web", "fallback_index.html"), "."),
    ],
    hiddenimports=[
        "server",                      # web re-entry module
        "engineio", "socketio",
        "flask_socketio", "flask_cors", "simple_websocket",
        # engineio/socketio pick their async-mode modules at runtime via
        # importlib — the threading-mode ones must be forced into the bundle
        # (frozen async-mode detection otherwise raises "Invalid async_mode").
        "engineio.async_drivers.threading",
        "socketio.async_simple_client",
        "PIL._tkinter_finder",         # known PyInstaller+tkinter-on-CI helper
        "apscheduler",                 # python-telegram-bot job-queue backend
    ],
    excludes=[
        # Voice STT stack — import is guarded at telegram_bot.py:1017 but
        # PyInstaller statically analyzes all imports; ~500MB if included.
        "faster_whisper", "ctranslate2", "onnxruntime", "av",
        "huggingface_hub", "tokenizers", "hf_xet", "transformers",
        "safetensors", "torch", "flatbuffers",
        # Pi-only hardware (guarded in code, uninstallable on Windows)
        "adafruit_blinka", "adafruit_pureio", "adafruit_bme280",
        "adafruit_mlx90614", "adafruit_bus_device", "adafruit_platformdetect",
        "adafruit_connectionmanager", "adafruit_requests", "adafruit_typing",
        "board", "busio", "digitalio", "analogio", "neopixel",
        "rpi_ws281x", "smbus2", "lgpio", "RPi", "gpiozero",
        # GUI toolkits the matplotlib hook might otherwise drag in
        "PyQt5", "PyQt6", "pyside2", "pyside6", "wx", "gtk",
    ],
    hookspath=[],
    hooksconfig={"matplotlib": {"backends": ["tkagg"]}},  # only TkAgg is used
    runtime_hooks=[],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="news2",
    debug=False,
    strip=False,
    upx=False,        # UPX off: fewer AV false positives
    console=False,    # windowed on Windows, no-op on Linux
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="news2",
)
