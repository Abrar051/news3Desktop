#!/usr/bin/env bash
# NEWS2+ — Bluetooth Monitor (simulation mode + Pi-Health SPP receiver).
# Pair "Pi-Health" once in the OS Bluetooth settings first.
cd "$(dirname "$0")" || exit 1
exec ./news2 --simulate --bluetooth "$@"
