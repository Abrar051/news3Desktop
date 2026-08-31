#!/usr/bin/env python3
"""NEWS2 Patient Monitoring Dashboard — entry point.

Usage:
    python3 -m app.main                      # Bluetooth mode (default on PC)
    python3 -m app.main --simulate            # run with mock data (no hardware)
    python3 -m app.main --no-bluetooth        # Pi mode: local I2C/UART sensors
    python3 -m app.main --db-path /tmp/n.db   # custom database path
"""

import sys
import argparse
import os

# Ensure the project root is on the path so `app` imports work
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)


def parse_args():
    p = argparse.ArgumentParser(
        description="NEWS2 Patient Monitoring Dashboard")
    p.add_argument("--simulate", action="store_true",
                   help="Run with mock sensor data (no hardware required)")
    p.add_argument("--db-path", type=str, default=None,
                   help="Path to SQLite database (default: app/data/news2.db)")
    p.add_argument("--kiosk", action="store_true",
                   help="Run in fullscreen kiosk mode (tap top-right corner 5× in 3s to exit)")
    p.add_argument("--bluetooth", action="store_true", default=None,
                   help="Focus the Bluetooth Monitor tab on startup "
                        "(Bluetooth is on by default; this only changes "
                        "which tab opens first)")
    p.add_argument("--no-bluetooth", action="store_true",
                   help="Disable Bluetooth — Pi mode: read the attached "
                        "I2C/UART sensors directly")
    return p.parse_args()


def main():
    args = parse_args()

    # Late import so argparse is fast for --help
    from app.ui.app import News2App
    from app.config import settings

    if args.db_path:
        settings.DB_PATH = args.db_path

    app = News2App(simulate=args.simulate, db_path=args.db_path,
                   kiosk=args.kiosk,
                   bluetooth=not args.no_bluetooth,
                   open_bluetooth_tab=bool(args.bluetooth))
    app.mainloop()


if __name__ == "__main__":
    main()
