"""BME280 temperature / humidity / pressure sensor via I2C."""

import time
from app.sensors.base import SensorBase
from app.sensors.breath_detector import BreathDetector
from app.config.settings import BME280_ADDR, POLL_INTERVALS


class BME280Sensor(SensorBase):
    """Reads BME280 over I2C and runs breath detection on the humidity signal."""

    name = "bme280"
    poll_interval_s = POLL_INTERVALS["bme280"]

    def __init__(self, registry, shutdown_event):
        super().__init__(registry, shutdown_event)
        self._bme = None
        self._breath = BreathDetector()
        self._init_hardware()

    def _init_hardware(self):
        try:
            import board
            import busio
            from adafruit_bme280 import basic as adafruit_bme280
            i2c = busio.I2C(board.SCL, board.SDA)
            self._bme = adafruit_bme280.Adafruit_BME280_I2C(i2c, address=BME280_ADDR)
            self._connected = True
        except Exception as e:
            self._bme = None
            print(f"[bme280] init error: {e}")

    def poll(self):
        if self._bme is None:
            return {"error": "Sensor not initialised"}

        try:
            temp_c = self._bme.temperature
            humidity = self._bme.relative_humidity
            pressure = self._bme.pressure
        except Exception as e:
            return {"error": str(e)}

        # Breath detection from humidity signal
        breath_detected, rr, _, _, state = self._breath.feed(humidity)

        return {
            "temperature_c": round(temp_c, 2) if temp_c is not None else None,
            "humidity_rh": round(humidity, 2) if humidity is not None else None,
            "pressure_hpa": round(pressure, 2) if pressure is not None else None,
            "respiratory_rate": round(rr, 1) if rr else None,
            "breath_detected": breath_detected,
            "breath_state": state,
            "error": None,
        }
