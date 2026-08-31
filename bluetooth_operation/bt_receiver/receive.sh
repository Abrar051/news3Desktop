#!/usr/bin/env bash
# Zero-Python receiver for Linux: only BlueZ's rfcomm tool + cat.
# Usage: ./receive.sh [pi_mac]
MAC="${1:-98:FE:54:09:5F:90}"
CHAN=1

if [ ! -e /dev/rfcomm0 ]; then
    echo "Starting rfcomm connect (enter your sudo password)..."
    sudo rfcomm connect hci0 "$MAC" "$CHAN" &
    while [ ! -e /dev/rfcomm0 ]; do sleep 1; done
fi

echo "Reading /dev/rfcomm0 - raw JSON lines, one per second. Ctrl-C to stop."
cat /dev/rfcomm0
