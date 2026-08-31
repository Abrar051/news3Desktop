# bt_receiver — PC side of the Pi Bluetooth sensor link

Receives the JSON sensor stream (MLX90614 temperature + MAX30102 SpO2/heart
rate) from the Raspberry Pi running `bt_transmit.py` over Bluetooth Classic
SPP (RFCOMM channel 1).

## One-time setup

### Linux
1. Copy this folder to your PC (see below).
2. Pair with the Pi once — no PIN needed (the Pi auto-accepts):
   ```
   bluetoothctl pair 98:FE:54:09:5F:90
   bluetoothctl trust 98:FE:54:09:5F:90
   ```
3. Make sure `bt_transmit.py` is running on the Pi.

### Windows
1. **Get the standalone `bt_receive.exe`** — no Python, no packages, nothing
   to install:
   - Download it from the latest GitHub Actions run:
     https://github.com/Abrar051/pi-health-monitor/actions (pick the
     "build-windows-exe" run, then the `bt_receive-windows` artifact)
   - or build it yourself on any Windows machine with Python using
     `build_windows.bat` (produces `dist\bt_receive.exe`).
2. Restart `bt_transmit.py` on the Pi (so it is discoverable), then pair once:
   Settings > Bluetooth & devices > Add device > Bluetooth > "Pi-Health".
   No PIN needed — the Pi auto-accepts. (Windows will not create a COM port;
   that's fine, the exe connects directly.)
3. Make sure `bt_transmit.py` stays running on the Pi.
4. Double-click `bt_receive.exe` — SmartScreen may ask once since it is an
   unsigned build; click "More info" > "Run anyway".

## Run (every time after)

```
Linux:   ./run.sh
Windows: double-click bt_receive.exe   (or run.bat if you have Python)
```

What happens automatically:
- Linux: `run.sh` picks system python3 (direct Bluetooth socket, no sudo), or
  falls back to your current Python. If that Python lacks Bluetooth socket
  support (Anaconda does), the script starts `sudo rfcomm connect ...` itself —
  just type your sudo password once when prompted.
- Windows: `run.bat` runs the receiver, which connects with pybluez2.
- Ctrl-C stops everything.

Optional: pass a different Pi MAC as an argument: `./run.sh <mac>` /
`run.bat <mac>`

## No Python on the receiving machine?

- **Windows**: build a standalone `bt_receive.exe` once on any Windows
  machine that has Python (`build_windows.bat` does it), then copy
  `dist\bt_receive.exe` anywhere — Python is bundled inside, double-click
  to run.
- **Linux**: `./receive.sh` needs no Python at all — it uses BlueZ's
  `rfcomm` + `cat` only (raw JSON lines, one per second).

## Getting this folder onto your PC

From the PC:
```
scp -r pi@raspberrypi.local:~/Desktop/News3/bt_receiver/ .
```

## Output

One line per second:
```
19:31:02 | ambient 24.4 C | human 23.1 C (Low) | SpO2 98% | HR 72 bpm
```
`null` for SpO2/HR means no finger on the oximeter.
