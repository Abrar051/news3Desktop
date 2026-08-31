#!/bin/bash
# Launch NEWS2 Dashboard in fullscreen kiosk mode with REAL sensors (Pi).
# Usage:
#   ./run_kiosk.sh              # local sensors, kiosk mode (default)
#   ./run_kiosk.sh --simulate   # mock data for demo/testing

cd "$(dirname "$0")"

# Pick a virtual environment whose Python actually runs on this machine
# (venv = Pi/aarch64, venv-x86 = x86_64 desktops).
for VENV_DIR in venv-x86 venv; do
    if [ -x "$VENV_DIR/bin/python" ] && "$VENV_DIR/bin/python" -c 'pass' 2>/dev/null; then
        source "$VENV_DIR/bin/activate"
        break
    fi
done

if [ -z "$VIRTUAL_ENV" ]; then
    echo "No runnable virtual environment found. Run: ./setup_venv.sh"
    exit 1
fi

SIM_FLAG=""
if [ "$1" = "--simulate" ] || [ "$1" = "--sim" ]; then
    SIM_FLAG="--simulate"
fi

python3 -m app.main $SIM_FLAG --kiosk --no-bluetooth
