# news3 Circuit Diagram & Pinout

## System Overview

The news3 monitoring system runs on a **Raspberry Pi 5** running Debian 13 "Trixie".
Four sensors are connected via I²C and UART to collect seven physiological parameters
used in NEWS2 (National Early Warning Score) computation.

```
┌─────────────────────────────────────────────────────────────────────┐
│                        Raspberry Pi 5                               │
│                                                                     │
│  ┌──────────────────────────────────────────────────────────────┐  │
│  │                      GPIO Header (40-pin)                     │  │
│  │                                                               │  │
│  │  Pin 1  (3.3V) ─────────────┬────────────┬───────────────    │  │
│  │  Pin 3  (SDA1/GPIO2) ───────╫────────────╫─── I²C Bus 1     │  │
│  │  Pin 5  (SCL1/GPIO3) ───────╫────────────╫─── (SDA/SCL)     │  │
│  │  Pin 6  (GND) ──────────────╫────────────╫─── GND           │  │
│  │  Pin 2  (5V)  ──────────────╣            ║                   │  │
│  │  Pin 8  (TX/GPIO14) ────────╣            ║                   │  │
│  │  Pin 10 (RX/GPIO15) ────────╣            ║                   │  │
│  │                              ║            ║                   │  │
│  └──────────────────────────────╫────────────╫───────────────────┘  │
│                                 ║            ║                      │
│  ┌──────────────────────────────╫────────────╫───────────────────┐  │
│  │                         I²C Bus 1                              │  │
│  │                          /dev/i2c-1                            │  │
│  │                                                                │  │
│  │  ┌─────────────────┐   ┌──────────────────┐   ┌────────────┐  │  │
│  │  │    BME280        │   │  DFRobot Gravity  │   │  MLX90614  │  │  │
│  │  │  Addr: 0x76      │   │  MAX30102 (SEN0518)│   │  Addr: 0x5A│  │  │
│  │  │  Temp/Hum/Press  │   │  Addr: 0x57        │   │  IR Temp   │  │  │
│  │  │  → Breath Rate   │   │  HR + SpO₂ (MCU)   │   │  Body Temp │  │  │
│  │  └─────────────────┘   └──────────────────┘   └────────────┘  │  │
│  └────────────────────────────────────────────────────────────────┘  │
│                                                                     │
│  ┌────────────────────────────────────────────────────────────────┐  │
│  │                      UART /dev/ttyAMA0                          │  │
│  │                                                                │  │
│  │  ┌──────────────────────────────────────────────────────┐      │  │
│  │  │        MAX30102 Modbus Module                         │      │  │
│  │  │        Device Addr: 0x20                              │      │  │
│  │  │        Baud: 9600                                     │      │  │
│  │  │        Protocol: Modbus RTU over Serial                │      │  │
│  │  │        → Heart Rate + SpO₂                             │      │  │
│  │  └──────────────────────────────────────────────────────┘      │  │
│  └────────────────────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────────────────┘
```

---

## GPIO Pinout (Raspberry Pi 5 — 40-pin Header)

```
                   3.3V □ □ 5V
           I²C SDA / GPIO 2 □ □ 5V
           I²C SCL / GPIO 3 □ □ GND
                  GPIO 4 □ □ GPIO 14 (UART TX)
                      GND □ □ GPIO 15 (UART RX)
                 GPIO 17 □ □ GPIO 18
                 GPIO 27 □ □ GND
                 GPIO 22 □ □ GPIO 23
                     3.3V □ □ GPIO 24
                 GPIO 10 □ □ GND
                  GPIO 9 □ □ GPIO 25
                 GPIO 11 □ □ GPIO 8
                      GND □ □ GPIO 7
                      ┌───┐
                 ID_SD│   │ID_SC
                      │   │
                  GPIO 5│   │GND
                  GPIO 6│   │GPIO 12
                 GPIO 13│   │GND
                 GPIO 19│   │GPIO 16
                 GPIO 26│   │GPIO 20
                      GND│   │GPIO 21
                      └───┘
```

### Used Pins

| Pin | Name | Connected To | Purpose |
|-----|------|-------------|---------|
| 1   | 3.3V | All I²C sensors VCC | Power (3.3V) |
| 2   | 5V   | MAX30102 Modbus VCC | Power (5V) |
| 3   | GPIO 2 (SDA1) | I²C Bus 1 Data | BME280, MLX90614, DFRobot MAX30102 |
| 5   | GPIO 3 (SCL1) | I²C Bus 1 Clock | BME280, MLX90614, DFRobot MAX30102 |
| 6   | GND | All sensors GND | Common ground |
| 8   | GPIO 14 (TXD) | MAX30102 Modbus RX | UART Transmit |
| 10  | GPIO 15 (RXD) | MAX30102 Modbus TX | UART Receive |

---

## Sensor 1: BME280 — Environmental + Breath Detection

| Attribute | Value |
|-----------|-------|
| **Interface** | I²C (Bus 1, `/dev/i2c-1`) |
| **Address** | `0x76` |
| **Driver** | `app/sensors/bme280_sensor.py` |
| **Poll Rate** | 50 ms (20 Hz) |
| **Library** | `adafruit-circuitpython-bme280` |

### Pin Connections

```
BME280          Raspberry Pi 5
───────         ──────────────
VCC      ────   Pin 1  (3.3V)
GND      ────   Pin 6  (GND)
SDA      ────   Pin 3  (GPIO 2 / SDA1)
SCL      ────   Pin 5  (GPIO 3 / SCL1)
```

### Measurements

| Parameter | Units | Range | Used For |
|-----------|-------|-------|----------|
| Temperature | °C | -40 to +85 | NEWS2 parameter 3 (with MLX90614 fallback) |
| Humidity | % RH | 0–100 | Breath detection → Respiratory Rate |
| Pressure | hPa | 300–1100 | Environmental monitoring |

### Breath Detection Algorithm (from humidity signal)

```
Humidity %RH ──→ Fast EMA (α=0.35) ──→ Peak Detection ──→ Breaths/min
              ──→ Slow EMA (α=0.03)         ↑
                                       Threshold: 0.8% RH
                                       Refractory: 1.2 s
                                       Timeout: 5.0 s
                                       Window: 60 s rolling

State machine:  breathing ↔ timeout / no recent breath
```

The dual exponential moving average creates a smoothed baseline (slow EMA) and a
responsive signal (fast EMA).  When the fast EMA exceeds the slow EMA by ≥ 0.8% RH,
a breath peak is detected.  A 1.2 s refractory period prevents double-counting a
single breath.  If no peak is detected for 5 s, the respiratory rate resets to zero.

---

## Sensor 2: MLX90614 — Infrared Temperature

| Attribute | Value |
|-----------|-------|
| **Interface** | I²C (Bus 1, `/dev/i2c-1`) |
| **Address** | `0x5A` |
| **Driver** | `app/sensors/mlx90614_sensor.py` |
| **Poll Rate** | 1 second |
| **Library** | `adafruit-circuitpython-mlx90614` |

### Pin Connections

```
MLX90614        Raspberry Pi 5
────────        ──────────────
VCC      ────   Pin 1  (3.3V)
GND      ────   Pin 6  (GND)
SDA      ────   Pin 3  (GPIO 2 / SDA1)
SCL      ────   Pin 5  (GPIO 3 / SCL1)
```

### Measurements

| Parameter | Units | Range | Used For |
|-----------|-------|-------|----------|
| Object Temperature | °C | -70 to +380 | NEWS2 parameter 3 (body temp) |
| Ambient Temperature | °C | -40 to +125 | Environmental monitoring |

### Temperature Integration

The system prefers MLX90614 body temperature for NEWS2 scoring.  When the
MLX90614 is unavailable, BME280 temperature is used as fallback.  Both sensors
must report valid readings for dual-source verification.

---

## Sensor 3: MAX30102 Modbus (UART) — Primary HR/SpO₂

| Attribute | Value |
|-----------|-------|
| **Interface** | UART (`/dev/ttyAMA0`) |
| **Protocol** | Modbus RTU |
| **Device Address** | `0x20` |
| **Baud Rate** | 9600 bps |
| **Driver** | `app/sensors/max30102_sensor.py` |
| **Poll Rate** | 4 seconds |

### Pin Connections

```
MAX30102 Modbus     Raspberry Pi 5
────────────────    ──────────────
VCC          ────   Pin 2  (5V)
GND          ────   Pin 6  (GND)
TX           ────   Pin 10 (GPIO 15 / RXD)
RX           ────   Pin 8  (GPIO 14 / TXD)
```

### Modbus Protocol

```
=== START COMMAND ===
  Write single register:  0x06
  Register:               0x0010
  Value:                  0x0001
  → Enables data collection on the MAX30102 module

=== READ COMMAND ===
  Read holding registers:  0x03
  Start register:          0x0006
  Count:                   4 registers
  → Returns 13-byte response

=== RESPONSE FORMAT (13 bytes) ===
  Byte 0-2:    Header / device address
  Byte 3:      SpO₂ (%) — 1 byte
  Byte 4:      Reserved
  Byte 5-8:    Heart Rate (BPM) — 4 bytes, big-endian
  Byte 9-12:   Reserved / CRC

=== CRC-16 ===
  All frames use CRC-16-IBM (polynomial 0x8005) for error detection.
  Frames with invalid CRC are discarded.

=== VALIDATION ===
  SpO₂ capped at 100%, values ≤ 0 treated as invalid
  HR capped at 300 BPM, zero values → "keep finger still" hint
```

### Measurements

| Parameter | Units | Range | Used For |
|-----------|-------|-------|----------|
| Heart Rate | BPM | 0–300 | NEWS2 parameter 4 |
| SpO₂ | % | 0–100 | NEWS2 parameter 2 |

### Status
✅ **Working** — no finger on sensor returns zeros (handled gracefully)

---

## Sensor 4: MAX30102 DFRobot Gravity I²C — Secondary HR/SpO₂

| Attribute | Value |
|-----------|-------|
| **Interface** | I²C (Bus 1, `/dev/i2c-1`) |
| **Address** | `0x57` |
| **Driver** | `app/sensors/max30102_raw.py` |
| **Module** | DFRobot Gravity SEN0518 |

> ⚠️ **CRITICAL**: This module has an **onboard MCU** that abstracts the MAX30102.
> You **cannot** read raw MAX30102 registers or FIFO data from this device.
> You **cannot** get raw PPG (photoplethysmogram) waveform from this device.
> The MCU controls the LED internally — there is no way to force the LED on.

### Pin Connections

```
DFRobot MAX30102     Raspberry Pi 5
────────────────     ──────────────
VCC           ────   Pin 1  (3.3V)
GND           ────   Pin 6  (GND)
SDA           ────   Pin 3  (GPIO 2 / SDA1)
SCL           ────   Pin 5  (GPIO 3 / SCL1)
```

### Proprietary I²C Register Map (MCU abstraction)

| Register | R/W | Size | Purpose |
|----------|-----|------|---------|
| `0x04` | Read | 2 bytes | Device ID (should be `0x0020`; returns `0x0000` on some units) |
| `0x0C` | Read | 8 bytes | HR + SpO₂ data packet |
| `0x14` | Read | 2 bytes | Board temperature |
| `0x1C` | Read/Write | 2 bytes | Baud rate configuration |
| `0x20` | Write | 2 bytes | Command register |

### I²C Communication (synchronous — no Modbus CRC)

```python
import smbus2
bus = smbus2.SMBus(1)
ADDR = 0x57

# Start measurement
bus.write_i2c_block_data(ADDR, 0x20, [0x00, 0x01])

# Read HR + SpO₂ (8 bytes from register 0x0C)
rbuf = bus.read_i2c_block_data(ADDR, 0x0C, 8)
spo2 = rbuf[0]                                    # SpO₂ (%)
spo2_valid = rbuf[1]                              # validity flag
hr = (rbuf[2] << 24) | (rbuf[3] << 16) | \
     (rbuf[4] << 8)  | rbuf[5]                    # Heart Rate (BPM, big-endian)
hr_valid = rbuf[7]                                # heartbeat valid flag

# Stop measurement
bus.write_i2c_block_data(ADDR, 0x20, [0x00, 0x02])
```

### Measurements

| Parameter | Units | Used For |
|-----------|-------|----------|
| Heart Rate | BPM | Redundant HR (cross-check with Modbus) |
| SpO₂ | % | Redundant SpO₂ (cross-check with Modbus) |

### Auto-Disable Behavior

The driver attempts to read raw FIFO data from this address.  When the onboard MCU
never fills the FIFO (as expected for this module), the driver **auto-disables**
after 50 consecutive empty polls (~3 seconds) and the PPG Agent takes over with
synthetic waveform generation.

---

## I²C Bus Map

```
I²C Bus 1 (/dev/i2c-1) — GPIO 2 (SDA), GPIO 3 (SCL)
│
├── 0x42 — Unknown device (possibly OLED display or RTC)
├── 0x57 — DFRobot Gravity MAX30102 (SEN0518) — MCU-based HR/SpO₂
├── 0x5A — MLX90614 — Infrared body temperature
└── 0x76 — BME280 — Temperature, humidity, pressure → breath detection
```

Verify with:
```bash
sudo i2cdetect -y 1
```

---

## Complete Wiring Diagram

```
                        ┌─────────────────────────────┐
                        │      Raspberry Pi 5          │
                        │      GPIO Header             │
                        │                              │
   3.3V ────────────────┤ Pin 1                  Pin 2 ├──────── 5V
                        │                              │
   BME280 SDA ──────────┤ Pin 3  (SDA1)        Pin 4  │
   MLX90614 SDA ────────┤                              │
   DFRobot SDA ─────────┤                              │
                        │                              │
   BME280 SCL ──────────┤ Pin 5  (SCL1)        Pin 6  ├──────── GND ──┬─ BME280 GND
   MLX90614 SCL ────────┤                              │              ├─ MLX90614 GND
   DFRobot SCL ─────────┤                              │              ├─ DFRobot GND
                        │                              │              └─ Modbus GND
                        │ Pin 7                  Pin 8 ├──────── UART TX ──→ Modbus RX
                        │                              │
                        │ Pin 9                  Pin 10├──────── UART RX ←── Modbus TX
                        │                              │
                        │     ... remaining pins ...    │
                        └─────────────────────────────┘

   ┌──────────────────┐        ┌──────────────────┐
   │     BME280       │        │    MLX90614       │
   │   (0x76 I²C)     │        │   (0x5A I²C)      │
   │                  │        │                   │
   │  VCC ← 3.3V      │        │  VCC ← 3.3V       │
   │  GND → GND       │        │  GND → GND        │
   │  SDA ↔ SDA1      │        │  SDA ↔ SDA1       │
   │  SCL ↔ SCL1      │        │  SCL ↔ SCL1       │
   │                  │        │                   │
   │  → Temperature   │        │  → Body Temp      │
   │  → Humidity      │        │  → Ambient Temp   │
   │  → Pressure      │        │                   │
   │  → Breath Rate   │        │                   │
   └──────────────────┘        └──────────────────┘

   ┌──────────────────┐        ┌──────────────────┐
   │ DFRobot MAX30102 │        │ MAX30102 Modbus   │
   │  (0x57 I²C)      │        │ (0x20 UART)       │
   │  SEN0518         │        │                   │
   │                  │        │  VCC ← 5V         │
   │  VCC ← 3.3V      │        │  GND → GND        │
   │  GND → GND       │        │  RX  ← UART TX    │
   │  SDA ↔ SDA1      │        │  TX  → UART RX    │
   │  SCL ↔ SCL1      │        │                   │
   │                  │        │  → Heart Rate     │
   │  → HR (MCU)      │        │  → SpO₂           │
   │  → SpO₂ (MCU)    │        │                   │
   │  ⚠ NO raw PPG!   │        │  ✅ Primary HR    │
   └──────────────────┘        └──────────────────┘
```

---

## Power Requirements

| Sensor | Voltage | Typical Current | Source |
|--------|---------|----------------|--------|
| BME280 | 3.3V | 0.5 mA | Pi 3.3V rail (Pin 1) |
| MLX90614 | 3.3V | 1.5 mA | Pi 3.3V rail (Pin 1) |
| DFRobot MAX30102 | 3.3V | ~10 mA (LED active) | Pi 3.3V rail (Pin 1) |
| MAX30102 Modbus | 5V | ~15 mA (LED active) | Pi 5V rail (Pin 2) |
| **Total** | — | ~27 mA | — |

All sensors can be safely powered from the Raspberry Pi 5 GPIO header.
No external power supply is required.

---

## Data Flow

```
┌──────────┐   ┌──────────┐   ┌──────────────┐   ┌──────────────┐
│  BME280  │   │ MLX90614 │   │MAX30102 Modbus│   │MAX30102 I²C  │
│  0x76    │   │  0x5A    │   │  0x20 UART    │   │  0x57        │
└────┬─────┘   └────┬─────┘   └──────┬───────┘   └──────┬───────┘
     │               │               │                   │
     │ Temp, Hum,     │ Object Temp,  │ HR, SpO₂          │ HR, SpO₂
     │ Pressure       │ Ambient Temp  │ (Modbus RTU)      │ (MCU processed)
     │                │               │                   │
     ▼                ▼               ▼                   ▼
┌────────────────────────────────────────────────────────────────┐
│                     SensorRegistry (thread-safe)               │
│              threading.Lock · root.after() callbacks           │
└────────────────────────────┬───────────────────────────────────┘
                             │
        ┌────────────────────┼────────────────────┐
        ▼                    ▼                    ▼
┌──────────────┐   ┌──────────────┐   ┌──────────────────┐
│ BreathDetector│   │ NEWS2 Scoring│   │  PPG Agent       │
│ Humidity → RR │   │ 7 params →   │   │  Synthetic PPG   │
│ (Dual EMA)   │   │ 0-15 total   │   │  from HR + SpO₂   │
└──────┬───────┘   └──────┬───────┘   └────────┬─────────┘
       │                  │                    │
       ▼                  ▼                    ▼
┌────────────────────────────────────────────────────────────────┐
│                    Dashboard UI (13 tabs)                       │
│          Tkinter · Matplotlib · SQLite (WAL mode)              │
└────────────────────────────────────────────────────────────────┘
```

---

## Enabling I²C and Serial on Raspberry Pi

```bash
# Enable I²C
sudo raspi-config  →  Interface Options  →  I2C  →  Enable

# Enable Serial (for MAX30102 Modbus)
sudo raspi-config  →  Interface Options  →  Serial Port
  →  "Would you like a login shell over serial?"  →  NO
  →  "Would you like the serial port hardware enabled?"  →  YES

# Verify
ls /dev/i2c-1       # Should exist
ls /dev/ttyAMA0     # Should exist
sudo i2cdetect -y 1 # Should show 0x57, 0x5A, 0x76
```

---

## Troubleshooting

| Symptom | Likely Cause | Fix |
|---------|-------------|-----|
| No I²C devices detected | I²C not enabled | `sudo raspi-config` → enable I²C |
| MAX30102 Modbus no data | Serial not enabled | `sudo raspi-config` → enable Serial (no login shell) |
| "keep finger still" | No finger on sensor | Place finger on MAX30102, hold still for 4+ sec |
| 0x57 not responding | DFRobot module unplugged | Check wiring, verify 3.3V/GND |
| Breath rate stuck at 0 | BME280 humidity not changing | Ensure sensor is near patient's airway |
| "Waiting for: BP, ACVPU" | Manual inputs missing | Set BP and ACVPU via Dashboard tab |
