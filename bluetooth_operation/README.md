# Pi Health Monitor (News3)

Raspberry Pi health-monitoring station: reads body temperature, blood oxygen
(SpO2) and heart rate, and streams everything over Bluetooth Classic (SPP)
to a PC.

## Hardware (all on I2C bus 1)

| Sensor | Chip | I2C address |
|---|---|---|
| IR thermometer | MLX90614 | `0x5A` |
| Pulse oximeter | MAX30102 (DFRobot SEN0344) | `0x57` |

> Note: the MLX90614 does not answer `i2cdetect` probes (SMBus block reads
> only) — absence from a scan does not mean it is disconnected.

## Pi setup

```bash
sudo apt install -y libbluetooth-dev bluez-tools
python3 -m venv ~/news3 && source ~/news3/bin/activate
pip install smbus2            # smbus (for the DFRobot lib) and RPi.GPIO as needed
```

## Scripts

| Script | Purpose |
|---|---|
| `read_sensors.py` | Prime script — reads all sensors and prints a combined panel |
| `read_temp.py` | MLX90614 only (ambient + body temp, fever classification) |
| `dfrobot_hsp.py` | MAX30102 SpO2/heart rate via the DFRobot library (I2C) |
| `heart_rate.py` | MAX30102 via UART Modbus RTU (alternative wiring) |
| `bt_transmit.py` | Streams sensor readings as JSON lines over Bluetooth SPP |
| `bt_receiver/` | PC-side receiver package (Linux/Windows, with and without Python) |

`DFRobot_BloodOxygen_S.py` / `DFRobot_RTU.py` are the DFRobot libraries with
fixes applied (broken `begin()` check, board-temp read, bounded I2C retries,
read guard).

## Bluetooth streaming

**Pi side:**

```bash
source ~/news3/bin/activate
python bt_transmit.py
```

- Advertises as `Pi-Health` on RFCOMM channel 1
- Pairing is "Just Works" — no PIN — via a `bt-agent -c NoInputNoOutput` agent
  (bluetoothctl's own agent registration is broken on BlueZ 5.82)
- Sends one JSON line per second, e.g.:
  `{"time": "19:31:02", "ambient_c": 24.4, "human_c": 23.1, "status": "Low", "spo2": 98, "hr": 72}`

**PC side:** copy the `bt_receiver/` folder and follow its README —
`./run.sh` on Linux, `run.bat` on Windows, `receive.sh` if no Python at all.

**Auto-start on the Pi (optional):** the `bt-transmit.service` unit file in
this repo makes the Pi boot straight into discoverable mode like a
commercial device:

```bash
sudo cp bt-transmit.service /etc/systemd/system/
sudo sed -i 's/^#*DiscoverableTimeout.*/DiscoverableTimeout = 0/' /etc/bluetooth/main.conf
sudo systemctl enable --now bt-transmit
```

With the service running, do not launch `bt_transmit.py` manually (both would
fight over RFCOMM channel 1) — use `systemctl stop/start bt-transmit`.
