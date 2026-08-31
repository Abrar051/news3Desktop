"""Bluetooth receiver package — desktop-side Pi-Health SPP stream monitor.

The Pi runs bluetooth_operation/bt_transmit.py (Bluetooth Classic SPP,
RFCOMM channel 1) and the portable desktop app receives the JSON-lines
sensor stream here. Desktop-only: on the Pi the app runs in source mode
and this package is never started.
"""
