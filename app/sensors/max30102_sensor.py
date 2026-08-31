"""MAX30102 heart-rate / SpO2 sensor via serial (Modbus-like protocol)."""

import time
from app.sensors.base import SensorBase
from app.config.settings import (
    SERIAL_PORT, BAUD_RATE, MAX30102_DEVICE_ADDR, POLL_INTERVALS,
)


# ----------------------------------------------------------------------
# CRC16 helpers (from heart_oxygen.py)
# ----------------------------------------------------------------------
def _crc16(data):
    """Compute CRC16 for the Modbus-like frame."""
    crc = 0xFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            if crc & 0x0001:
                crc >>= 1
                crc ^= 0xA001
            else:
                crc >>= 1
    crc = ((crc & 0x00FF) << 8) | ((crc & 0xFF00) >> 8)
    return [(crc >> 8) & 0xFF, crc & 0xFF]


def _build_read(register, count):
    """Build a Modbus read-holding-registers frame."""
    frame = [
        MAX30102_DEVICE_ADDR,
        0x03,
        (register >> 8) & 0xFF,
        register & 0xFF,
        (count >> 8) & 0xFF,
        count & 0xFF,
    ]
    frame += _crc16(frame)
    return bytes(frame)


def _build_write(register, value):
    """Build a Modbus write-single-register frame."""
    frame = [
        MAX30102_DEVICE_ADDR,
        0x06,
        (register >> 8) & 0xFF,
        register & 0xFF,
        (value >> 8) & 0xFF,
        value & 0xFF,
    ]
    frame += _crc16(frame)
    return bytes(frame)


class MAX30102Sensor(SensorBase):
    """Reads heart rate and SpO2 from the MAX30102 via serial."""

    name = "max30102"
    poll_interval_s = POLL_INTERVALS["max30102"]

    def __init__(self, registry, shutdown_event):
        super().__init__(registry, shutdown_event)
        self._ser = None
        self._init_hardware()

    def _init_hardware(self):
        try:
            import serial
            self._ser = serial.Serial(
                port=SERIAL_PORT,
                baudrate=BAUD_RATE,
                bytesize=serial.EIGHTBITS,
                parity=serial.PARITY_NONE,
                stopbits=serial.STOPBITS_ONE,
                timeout=2,
            )
            # Start data collection
            self._ser.reset_input_buffer()
            self._ser.write(_build_write(0x0010, 0x0001))
            time.sleep(0.2)
            _ = self._ser.read(8)
            self._connected = True
        except Exception as e:
            self._ser = None
            print(f"[max30102] init error: {e}")

    def poll(self):
        if self._ser is None:
            return {"error": "Sensor not initialised"}

        try:
            self._ser.reset_input_buffer()
            self._ser.write(_build_read(0x0006, 0x0004))
            time.sleep(0.2)
            resp = self._ser.read(13)

            if len(resp) != 13:
                return {"error": f"Short response: {len(resp)} bytes"}

            spo2 = resp[3]
            hr = (resp[5] << 24) | (resp[6] << 16) | (resp[7] << 8) | resp[8]

            # Sanity checks
            if spo2 > 100:
                spo2 = 0
            if hr == 0xFFFFFFFF or hr > 300:
                hr = 0

            if hr == 0 and spo2 == 0:
                return {
                    "heart_rate": None,
                    "spo2": None,
                    "error": "No valid reading — keep finger still",
                    "raw": [hex(b) for b in resp],
                }

            return {
                "heart_rate": hr,
                "spo2": spo2,
                "error": None,
            }
        except Exception as e:
            return {"error": str(e)}

    def stop(self):
        """Close the serial port."""
        if self._ser:
            try:
                self._ser.close()
            except Exception:
                pass
