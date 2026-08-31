#!/usr/bin/env bash
# NEWS2+ — Simulation mode (no sensors required).
cd "$(dirname "$0")" || exit 1
exec ./news2 --simulate "$@"
