#!/usr/bin/env python3
"""Copy the Pi's live NEWS2 database into a portable application/ bundle.

Creates a consistent single-file snapshot (sqlite VACUUM INTO — no WAL
sidecars) so the transferred app starts with the current patient profile,
schedules, Telegram device roles, routing matrix, and registered chats.

Run on the Pi, once, after unzipping the portable artifact:

    python3 packaging/snapshot_db.py /path/to/application

The target folder defaults to ./application; the source defaults to this
repo's app/data/news2.db (override with --source).
"""

import argparse
import os
import sqlite3
import sys

SRC_DEFAULT = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "app", "data", "news2.db",
)


def main():
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("target", nargs="?", default="application",
                        help="path to the portable application folder "
                             "(default: ./application)")
    parser.add_argument("--source", default=SRC_DEFAULT,
                        help=f"path to the Pi's live DB "
                             f"(default: {SRC_DEFAULT})")
    args = parser.parse_args()

    src = os.path.abspath(args.source)
    if not os.path.isfile(src):
        sys.exit(f"ERROR: source DB not found: {src}")

    data_dir = os.path.join(os.path.abspath(args.target), "data")
    os.makedirs(data_dir, exist_ok=True)
    dst = os.path.join(data_dir, "news2.db")
    tmp = dst + ".snapshot"
    if os.path.exists(tmp):
        os.remove(tmp)

    # VACUUM INTO works on a read-only connection (backup-API based) and
    # gives a consistent snapshot even while the app is running (WAL).
    try:
        con = sqlite3.connect(f"file:{src}?mode=ro", uri=True)
    except sqlite3.OperationalError:
        con = sqlite3.connect(src)
    try:
        con.execute("VACUUM INTO ?", (tmp,))
    finally:
        con.close()

    os.replace(tmp, dst)
    size_mb = os.path.getsize(dst) / (1024 * 1024)
    print(f"OK: snapshot copied -> {dst} ({size_mb:.1f} MB)")
    print("Note: the Pi and desktop databases now diverge — further changes "
          "on either machine stay on that machine.")


if __name__ == "__main__":
    main()
