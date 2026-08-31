#!/bin/bash
# ============================================================
#  NEWS2+ Web Dashboard — All-in-One Launcher
#  Starts Flask server + Cloudflare Tunnel + Telegram notify
# ============================================================
#  Usage:  ./startup.sh              # Full stack
#          ./startup.sh --no-tunnel  # Flask only
# ============================================================

set -e
cd "$(dirname "$0")"

# Load .env
if [ -f ".env" ]; then
    set -a; source .env; set +a
fi

PORT="${FLASK_PORT:-5000}"
NO_TUNNEL=false
[[ "$1" == "--no-tunnel" ]] && NO_TUNNEL=true

GREEN='\033[0;32m'; CYAN='\033[0;36m'; YELLOW='\033[1;33m'; NC='\033[0m'

echo "============================================"
echo "  NEWS2+ Web Dashboard"
echo "============================================"
echo ""

# 1. Clear port
echo -e "${YELLOW}[1/4] Clearing port $PORT...${NC}"
fuser -k ${PORT}/tcp 2>/dev/null && echo "  Port freed" || true
sleep 1

# 2. Flask
echo -e "${YELLOW}[2/4] Starting Flask...${NC}"
VENV="../venv"
[ -f "$VENV/bin/activate" ] && source "$VENV/bin/activate"
python3 server.py --port "$PORT" --host 0.0.0.0 &
FLASK_PID=$!
for i in $(seq 1 10); do
    curl -s "http://localhost:$PORT/api/v1/dashboard" > /dev/null 2>&1 && break
    sleep 1
done
echo -e "  ${GREEN}Flask ready${NC}"

# 3. Tunnel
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
TUNNEL_LOG="/tmp/news2-tunnel.log"
PUBLIC_URL="http://localhost:$PORT"

if [ "$NO_TUNNEL" = false ] && [ -f "$CF" ]; then
    echo -e "${YELLOW}[3/4] Tunnel...${NC}"
    > "$TUNNEL_LOG"
    "$CF" tunnel --url "http://localhost:$PORT" > "$TUNNEL_LOG" 2>&1 &
    for i in $(seq 1 30); do
        PUBLIC_URL=$(grep -oP 'https://[a-zA-Z0-9.-]+\.trycloudflare\.com' "$TUNNEL_LOG" 2>/dev/null | head -1 || true)
        [ -n "$PUBLIC_URL" ] && break
        sleep 0.5
    done
    [ -n "$PUBLIC_URL" ] && echo -e "  ${GREEN}🌐 $PUBLIC_URL${NC}" || echo "  ⚠ Still starting"
else
    echo -e "${YELLOW}[3/4] Tunnel skipped${NC}"
fi

# 4. Telegram
echo -e "${YELLOW}[4/4] Telegram...${NC}"
python3 - "$PUBLIC_URL" "$PORT" << 'PYEOF'
import sys, json, sqlite3, os
url = sys.argv[1]
token = os.environ.get("TELEGRAM_BOT_TOKEN")
if not token:
    try:
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
        from app.config.settings import TELEGRAM_BOT_TOKEN
        token = TELEGRAM_BOT_TOKEN
    except: pass
if not token: sys.exit(0)

db_path = os.environ.get("NEWS2_DB_PATH", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app", "data", "news2.db"))
chat_ids = []
try:
    conn = sqlite3.connect(os.path.abspath(db_path))
    row = conn.execute("SELECT value FROM settings WHERE key='telegram_registered_chats'").fetchone()
    if row: chat_ids = json.loads(row[0])
    conn.close()
except: pass
if not chat_ids: sys.exit(0)

# Dashboard links are "Announcement" — respect the role-routing matrix
# so the Patient (medicine/food/lifestyle only) doesn't receive them.
# Any error falls back to the unfiltered list.
try:
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
    from app.config.settings import normalize_message_routes, filter_chat_ids_by_category
    conn = sqlite3.connect(os.path.abspath(db_path))
    roles = {}
    row = conn.execute("SELECT value FROM settings WHERE key='telegram_device_roles'").fetchone()
    if row and row[0]: roles = json.loads(row[0])
    routes_raw = None
    row = conn.execute("SELECT value FROM settings WHERE key='telegram_message_routes'").fetchone()
    if row and row[0]: routes_raw = json.loads(row[0])
    conn.close()
    if isinstance(roles, dict):
        chat_ids = filter_chat_ids_by_category(chat_ids, roles, normalize_message_routes(routes_raw), "Announcement")
except: pass
if not chat_ids: sys.exit(0)

msg = f"🟢 *NEWS2+ Dashboard Online*\n\n🌐 {url}\n🕐 {__import__('datetime').datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"

import urllib.request
api = f"https://api.telegram.org/bot{token}/sendMessage"
for cid in chat_ids:
    try:
        p = json.dumps({"chat_id": cid, "text": msg, "parse_mode": "Markdown"}).encode()
        urllib.request.Request(api, data=p, headers={"Content-Type": "application/json"})
        urllib.request.urlopen(urllib.request.Request(api, data=p, headers={"Content-Type": "application/json"}), timeout=5)
    except: pass
PYEOF
echo "  Done"

echo ""
echo -e "${GREEN}Running — ${CYAN}${PUBLIC_URL}${NC}"
cleanup() { [ -n "$FLASK_PID" ] && kill $FLASK_PID 2>/dev/null; exit 0; }
trap cleanup INT TERM
wait $FLASK_PID
