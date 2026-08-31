#!/usr/bin/env python3
"""Frozen-aware launcher for NEWS2+.

Two modes:
  default        -> delegate to app.main (Tkinter dashboard)
  --flask-server -> re-enter as the bundled web server
                    (news2plus-web/server.py, bundled as top-level module
                    `server`); used by app.ui.app._start_web_server via
                    [sys.executable, "--flask-server", ...]

In frozen builds the SQLite DB lives at <exe-dir>/data/news2.db (the exe
sits next to _internal/ in onedir mode, so dirname(sys.executable) is the
bundle root). Source mode keeps the historic app/data/news2.db location.
"""

import os
import sys

SRC_ROOT = os.path.dirname(os.path.abspath(__file__))

# Source-mode parity: make both the repo root and news2plus-web/ importable
# (news2plus-web has no __init__.py; `server` imports as a top-level module).
# Harmless no-ops in frozen builds — the bundled paths don't shadow modules.
for _p in (SRC_ROOT, os.path.join(SRC_ROOT, "news2plus-web")):
    if os.path.isdir(_p) and _p not in sys.path:
        sys.path.insert(0, _p)


def _default_db_path():
    if getattr(sys, "frozen", False):
        app_dir = os.path.dirname(os.path.abspath(sys.executable))
        return os.path.join(app_dir, "data", "news2.db")
    return None  # source mode: app/data/news2.db


def main():
    argv = sys.argv[1:]

    # --- Web-server sentinel mode ----------------------------------------
    if "--flask-server" in argv:
        argv.remove("--flask-server")
        # DB default: env (already set by the GUI parent) wins; else
        # exe-dir data. server.py accepts --db-path directly too.
        dbp = _default_db_path()
        if dbp:
            os.environ.setdefault("NEWS2_DB_PATH", dbp)
            os.makedirs(os.path.dirname(dbp), exist_ok=True)
        sys.argv = [sys.argv[0]] + argv
        from server import main as server_main
        server_main()
        return

    # --- GUI mode ----------------------------------------------------------
    if getattr(sys, "frozen", False) and not any(
            a == "--db-path" or a.startswith("--db-path=") for a in argv):
        dbp = _default_db_path()
        if dbp:
            os.makedirs(os.path.dirname(dbp), exist_ok=True)
            argv = argv + ["--db-path", dbp]
    sys.argv = [sys.argv[0]] + argv
    from app.main import main
    main()


if __name__ == "__main__":
    main()
