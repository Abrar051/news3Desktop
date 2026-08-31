#!/usr/bin/env bash
# NEWS2+ — Live mode (hardware sensors when present; otherwise the app
# self-degrades and the PPG agent synthesizes waveforms).
cd "$(dirname "$0")" || exit 1
exec ./news2 "$@"
