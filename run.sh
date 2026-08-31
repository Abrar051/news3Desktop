#!/bin/bash
# Launch the NEWS2 Patient Monitoring Dashboard
# Usage:
#   ./run.sh                    # Bluetooth mode (default) — vitals from the Pi
#   ./run.sh --simulate         # mock data (no hardware)
#   ./run.sh --no-bluetooth     # Pi mode — local I2C/UART sensors

cd "$(dirname "$0")"

# Pick a virtual environment whose Python actually runs on this machine:
#   - venv     — built on the Raspberry Pi (aarch64, hardware libs included)
#   - venv-x86 — built for x86_64 desktops (runtime subset, no Pi-only libs)
for VENV_DIR in venv-x86 venv; do
    if [ -x "$VENV_DIR/bin/python" ] && "$VENV_DIR/bin/python" -c 'pass' 2>/dev/null; then
        source "$VENV_DIR/bin/activate"
        break
    fi
done

if [ -z "$VIRTUAL_ENV" ]; then
    echo "No runnable virtual environment found. Run: ./setup_venv.sh"
    echo "(desktop PC: python3 -m venv venv-x86 && venv-x86/bin/pip install -r requirements-portable.txt)"
    exit 1
fi

python3 -m app.main "$@"
