NEWS2+ Patient Monitoring — Portable Edition
=============================================

This folder is fully self-contained: no Python or package installation is
needed on the machine that runs it.

WHAT'S INSIDE
-------------
  news2 (Linux) / news2.exe (Windows)   the application (double-clickable)
  _internal/                             bundled runtime + dependencies
  data/                                  SQLite database (news2.db)
  start / start-live                     launcher scripts (both OSes)

QUICK START
-----------
  Linux:    double-click `start`  (or run  ./start  in a terminal)
  Windows:  double-click `start.bat`

  * Simulation mode (default): mock patient data, no sensors required.
    On first launch a dialog asks you to pick a simulation scenario.
  * Live mode (`start-live`): real sensors when attached; with none
    attached the app degrades gracefully (sensors self-disable and the
    PPG agent synthesizes waveforms).
  * Bluetooth Monitor (`start-bt`): simulation mode + the Pi-Health
    Bluetooth receiver tab (opens directly on the tab).

  First launch on Windows may show a SmartScreen warning ("unknown
  publisher") — click "More info" -> "Run anyway". Antivirus tools
  sometimes flag unsigned PyInstaller builds; this is a false positive.

BLUETOOTH MONITOR (desktop builds)
----------------------------------
The Raspberry Pi can stream MLX90614 temperature + MAX30102 SpO2/heart
rate over Bluetooth Classic SPP as "Pi-Health" (bt_transmit.py, RFCOMM
channel 1, one JSON line per second). The Bluetooth Monitor tab shows
connection status, the latest values, and a rolling history.

  * Pair once before first use:
      Windows: Settings > Bluetooth & devices > Add device > "Pi-Health"
               (no PIN — the Pi auto-accepts)
      Linux:   bluetoothctl pair 98:FE:54:09:5F:90  &&  bluetoothctl trust 98:FE:54:09:5F:90
  * The tab auto-reconnects; the Pi MAC is editable in the tab.
  * Linux note: this bundle's Python has no built-in Bluetooth sockets,
    so the tab reads /dev/rfcomm0. After pairing, run once in a terminal:
        sudo rfcomm connect hci0 98:FE:54:09:5F:90 1
    then press Connect in the tab. (Source installs using the system
    Python connect directly — no command needed.)

WEB MINI APP + CLOUDFLARE TUNNEL
--------------------------------
The web dashboard (port 5000) and the Cloudflare tunnel start
automatically with the app, just like on the Raspberry Pi. The local
address appears in the status bar; the public *.trycloudflare.com link is
sent to Telegram (Clinician chats per your routing matrix).

  * The first tunnel start downloads the cloudflared utility (~64 MB) —
    internet required once.
  * Windows may prompt to allow the firewall for port 5000.
  * Each launch mints a new public URL; old links stop working.

DATA
----
  * The database lives at  data/news2.db  (created on first run).
  * To carry over an existing database: put a copy of news2.db into
    data/ before first launch, or start the app with
        news2 --db-path /path/to/news2.db
  * On the original Raspberry Pi, packaging/snapshot_db.py copies the
    live DB into this folder as a consistent snapshot.

COMMAND-LINE FLAGS
------------------
  news2                 live mode
  news2 --simulate      mock sensors
  news2 --kiosk         fullscreen (tap top-right corner 5x in 3s to exit)
  news2 --db-path PATH  custom database location
  news2 --bluetooth     open on the Bluetooth Monitor tab (always
                        available in portable builds)

SECURITY NOTE
-------------
The Telegram bot token is compiled into the application. Anyone who has
this folder can act as the bot (read chat history, send messages). Treat
the folder like a password; do not share it outside your circle, and
rotate the token via @BotFather if it ever leaks.

TROUBLESHOOTING
---------------
  * Linux: if files lost their execute permission in transfer:
        chmod +x news2 start start-live
  * Port 5000 in use: the app continues without the web server (local
    status shows the web URL only when available).
  * Built on Ubuntu 22.04 (glibc 2.35) — needs Ubuntu 22.04+/Debian 12+
    on Linux.
  * Logs: <system temp dir>/news2-flask.log
