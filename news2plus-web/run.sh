#!/bin/bash
# Launch the NEWS2+ Web Dashboard
# Usage:
#   ./run.sh                  # Flask on port 5000
#   PORT=8080 ./run.sh        # custom port
#   TUNNEL=1 ./run.sh         # also start Cloudflare Tunnel

cd "$(dirname "$0")"

# venv is in the parent (news2+) directory
VENV="../venv"
if [ -f "$VENV/bin/activate" ]; then
    source "$VENV/bin/activate"
else
    echo "Virtual environment not found at $VENV — using system Python"
fi

# Load .env if present
if [ -f ".env" ]; then
    set -a; source .env; set +a
fi

PORT="${FLASK_PORT:-${PORT:-5000}}"

echo "============================================"
echo "  NEWS2+ Web Dashboard"
echo "  http://localhost:$PORT"
echo "============================================"

python3 server.py --port "$PORT" --host 0.0.0.0 &
FLASK_PID=$!
sleep 2

if [ "$TUNNEL" = "1" ]; then
    # Search for cloudflared: env var → persistent ~/.local/bin → /tmp → $PATH
    CF="${CLOUDFLARED_PATH}"
    if [ -z "$CF" ] || [ ! -f "$CF" ]; then
        if [ -f "$HOME/.local/bin/cloudflared" ]; then
            CF="$HOME/.local/bin/cloudflared"
        elif [ -f "/tmp/cloudflared" ]; then
            CF="/tmp/cloudflared"
        else
            CF="$(which cloudflared 2>/dev/null || true)"
        fi
    fi
    if [ -n "$CF" ] && [ -f "$CF" ]; then
        echo ""
        echo "Starting Cloudflare Tunnel..."
        "$CF" tunnel --url "http://localhost:$PORT" &
        TUNNEL_PID=$!
        echo "Tunnel will print a *.trycloudflare.com URL above"
    else
        echo ""
        echo "cloudflared not found at $CF. Install from:"
        echo "  https://github.com/cloudflare/cloudflared/releases"
    fi
fi

echo ""
echo "Press Ctrl+C to stop."

cleanup() {
    echo ""
    echo "Shutting down..."
    kill $FLASK_PID 2>/dev/null
    [ -n "$TUNNEL_PID" ] && kill $TUNNEL_PID 2>/dev/null
    exit 0
}
trap cleanup INT TERM

wait $FLASK_PID
