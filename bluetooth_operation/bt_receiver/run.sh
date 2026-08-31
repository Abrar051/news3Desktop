#!/usr/bin/env bash
# One-command launcher for the Bluetooth receiver.
# Picks the best Python automatically:
#   - system python3 (has Bluetooth socket support) -> direct connect, no sudo
#   - otherwise the current python -> rfcomm serial fallback (one sudo password)
cd "$(dirname "$0")"

if /usr/bin/python3 -c 'import socket; socket.AF_BLUETOOTH' 2>/dev/null; then
    echo "[run.sh] using system python3 (direct Bluetooth socket)"
    exec /usr/bin/python3 bt_receive.py "$@"
else
    echo "[run.sh] system python3 has no Bluetooth support - using current python"
    exec python3 bt_receive.py "$@"
fi
