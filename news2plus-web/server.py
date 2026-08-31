#!/usr/bin/env python3
"""NEWS2+ Web Dashboard — Flask + SocketIO server.

Reads from the same SQLite database as the Tkinter desktop app (WAL mode
allows concurrent readers). Serves a REST API at /api/v1/ and pushes
real-time dashboard updates via WebSocket.

Usage:
    python3 server.py                          # default port 5000
    python3 server.py --port 8080              # custom port
    NEWS2_DB_PATH=/path/to/news2.db python3 server.py  # custom DB path
"""

import sys
import os
import argparse
import threading

_PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
_NEWS2_ROOT = os.path.dirname(_PROJECT_ROOT)  # parent dir = news2+
sys.path.insert(0, os.path.abspath(_NEWS2_ROOT))

# Load .env file if present
_ENV_PATH = os.path.join(_PROJECT_ROOT, ".env")
if os.path.isfile(_ENV_PATH):
    with open(_ENV_PATH) as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())

from flask import Flask, send_from_directory
from flask_cors import CORS
from flask_socketio import SocketIO

from app.utils.data_logger import Database
from api.routes import api_bp, init_api
from api.socketio_events import start_broadcast_loop


def create_app(db_path=None):
    """Build and return the Flask application."""
    if db_path is None:
        db_path = os.environ.get(
            "NEWS2_DB_PATH",
            os.path.join(_NEWS2_ROOT, "app", "data", "news2.db"),
        )
    # Resolve relative paths against the project dir (where server.py and
    # .env live) — .env ships with paths relative to news2plus-web/.
    if not os.path.isabs(db_path):
        db_path = os.path.join(_PROJECT_ROOT, db_path)

    db = Database(os.path.abspath(db_path))
    db.setup()
    init_api(db)

    static_folder = os.path.join(_PROJECT_ROOT, "frontend", "dist")
    if os.path.isdir(static_folder):
        app = Flask(__name__, static_folder=static_folder, static_url_path="")
    else:
        app = Flask(__name__)

    CORS(app)
    app.register_blueprint(api_bp)
    socketio = SocketIO(app, cors_allowed_origins="*", async_mode="threading")

    if os.path.isdir(static_folder):
        @app.route("/", defaults={"path": ""})
        @app.route("/<path:path>")
        def serve_react(path):
            if path and os.path.exists(os.path.join(static_folder, path)):
                return send_from_directory(static_folder, path)
            return send_from_directory(static_folder, "index.html")
    else:
        # No React build yet — serve lightweight fallback dashboard
        fallback = os.path.join(_PROJECT_ROOT, "fallback_index.html")

        @app.route("/")
        def serve_fallback():
            if os.path.exists(fallback):
                return send_from_directory(_PROJECT_ROOT, "fallback_index.html")
            return "NEWS2+ API is running. Build the frontend with: cd frontend && npm run build"

    app.config["_db"] = db
    app.config["_socketio"] = socketio
    return app, socketio, db


def main():
    parser = argparse.ArgumentParser(description="NEWS2+ Web Dashboard Server")
    parser.add_argument("--port", "-p", type=int,
                        default=int(os.environ.get("FLASK_PORT", "5000")))
    parser.add_argument("--db-path", "-d", type=str, default=None)
    parser.add_argument("--host", type=str, default="0.0.0.0")
    args = parser.parse_args()

    app, socketio, db = create_app(db_path=args.db_path)
    shutdown_event = threading.Event()
    start_broadcast_loop(socketio, db, shutdown_event)

    db_path = os.environ.get("NEWS2_DB_PATH",
        os.path.join(_NEWS2_ROOT, "app", "data", "news2.db"))
    if not os.path.isabs(db_path):
        db_path = os.path.join(_PROJECT_ROOT, db_path)
    print(f"NEWS2+ Web Server -> http://{args.host}:{args.port}")
    print(f"Database: {os.path.abspath(db_path)}")
    static = os.path.join(_PROJECT_ROOT, "frontend", "dist")
    if os.path.isdir(static):
        print(f"Frontend:  serving from {static}")
    else:
        print("Frontend:  not built yet (cd frontend && npm run build)")

    try:
        socketio.run(app, host=args.host, port=args.port,
                     debug=False, use_reloader=False,
                     allow_unsafe_werkzeug=True)
    except KeyboardInterrupt:
        print("\nShutting down...")
    finally:
        shutdown_event.set()


if __name__ == "__main__":
    main()
