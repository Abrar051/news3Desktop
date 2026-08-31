"""MLX90614 infrared temperature sensor via I2C / smbus2."""

import time
from app.sensors.base import SensorBase
from app.config.settings import MLX90614_ADDR, POLL_INTERVALS


class MLX90614Sensor(SensorBase):
    """Reads object (body) and ambient temperature from the MLX90614."""

    name = "mlx90614"
    poll_interval_s = POLL_INTERVALS["mlx90614"]

    def __init__(self, registry, shutdown_event):
        super().__init__(registry, shutdown_event)
        self._bus = None
        self._init_hardware()

    def _init_hardware(self):
        try:
            import smbus2
            self._bus = smbus2.SMBus(1)
            # Quick test read to verify the sensor is present
            self._bus.read_i2c_block_data(MLX90614_ADDR, 0x06, 3)
            self._connected = True
        except Exception as e:
            self._bus = None
            print(f"[mlx90614] init error: {e}")

    @staticmethod
    def _read_temp(bus, reg):
        """Read a temperature register and convert to Celsius."""
        data = bus.read_i2c_block_data(MLX90614_ADDR, reg, 3)
        raw_val = (data[1] << 8) | data[0]
        if raw_val & 0x8000:
            raise ValueError(f"MLX90614 error flag set on reg 0x{reg:02X}: {data}")
        return raw_val * 0.02 - 273.15

    def poll(self):
        if self._bus is None:
            return {"error": "Sensor not initialised"}

        try:
            ambient_c = self._read_temp(self._bus, 0x06)
            obj_c = self._read_temp(self._bus, 0x07)
        except Exception as e:
            return {"error": str(e)}

        return {
            "temperature_c": round(obj_c, 2),
            "ambient_temp_c": round(ambient_c, 2),
            "error": None,
        }
