"""MAX30102 direct I2C raw FIFO driver — photoplethysmogram sample capture.

Reads raw IR and Red LED photodiode samples from the MAX30102 FIFO at
~100 samples/sec.  Unlike the Modbus module (max30102_sensor.py) which only
returns HR + SpO₂ scalars, this driver exposes the full PPG waveform.

Hardware: requires a MAX30102 breakout connected directly to the I2C bus
(default addr 0x57).  The DFRobot Modbus module does NOT provide raw data.
"""

import time
import threading
from collections import deque

from app.sensors.base import SensorBase
from app.config.settings import (
    MAX30102_I2C_ADDR, PPG_SAMPLE_RATE,
)
from app.utils.ppg_analysis import PPGProcessor


# ---------------------------------------------------------------------------
# MAX30102 register addresses
# ---------------------------------------------------------------------------
REG_INTR_STATUS_1 = 0x00
REG_INTR_STATUS_2 = 0x01
REG_INTR_ENABLE_1  = 0x02
REG_INTR_ENABLE_2  = 0x03
REG_FIFO_WR_PTR    = 0x04
REG_OVF_COUNTER    = 0x05
REG_FIFO_RD_PTR    = 0x06
REG_FIFO_DATA      = 0x07
REG_FIFO_CONFIG    = 0x08
REG_MODE_CONFIG    = 0x09
REG_SPO2_CONFIG    = 0x0A
REG_LED1_PA        = 0x0C   # IR LED pulse amplitude
REG_LED2_PA        = 0x0D   # Red LED pulse amplitude
REG_MULTI_LED_CTRL = 0x11   # Slot mode control (optional)

# FIFO sample format: 3 bytes per channel, MSB first, 18-bit values
FIFO_BYTES_PER_SAMPLE = 6     # 3 bytes IR + 3 bytes Red
FIFO_DEPTH = 32


class MAX30102RawSensor(SensorBase):
    """Direct I2C MAX30102 driver — reads raw photodiode samples from FIFO.

    Coexists with the Modbus MAX30102Sensor: this one connects via I2C at
    0x57 for raw waveform data; the Modbus one continues to provide HR/SpO₂
    via UART.

    If no device is at I2C 0x57, the sensor fails gracefully (logs error,
    sets _connected=False, and stops polling).
    """

    name = "max30102_raw"
    poll_interval_s = 0.060   # 60 ms → ~16 Hz (FIFO fills in ~320 ms at 100 sps)

    def __init__(self, registry, shutdown_event):
        super().__init__(registry, shutdown_event)
        self._bus = None
        self._hardware_absent = False  # True when no I2C device found — skip writes
        self._empty_polls = 0          # consecutive empty-FIFO polls (auto-disable)
        self._ir_buffer = deque(maxlen=PPG_SAMPLE_RATE * 16)   # 16 s ring buffer
        self._red_buffer = deque(maxlen=PPG_SAMPLE_RATE * 16)
        self._peak_times = deque(maxlen=200)
        self._last_analysis_t = 0.0
        self._processor = PPGProcessor(sample_rate=PPG_SAMPLE_RATE)
        self._init_hardware()

    # ------------------------------------------------------------------
    # Hardware initialisation
    # ------------------------------------------------------------------
    def _init_hardware(self):
        """Probe I2C bus for MAX30102 and configure registers for FIFO mode.

        Uses a gentle init sequence (no software reset) that is safe for
        clone/variant breakouts.  The software reset (0x40) can lock up
        some MAX30102 modules — we avoid it entirely.

        Pattern follows the reference DFRobot MAX30102 driver:
          1. Open the bus
          2. Wake the device (clear shutdown bit if set)
          3. Configure registers (sample rate, LED current, FIFO)
          4. Start sampling by writing MODE_CONFIG last
          5. Flush stale FIFO data
        """
        try:
            import smbus2
            self._bus = smbus2.SMBus(1)
            # Quick probe — does the device ACK its address?
            self._bus.read_i2c_block_data(MAX30102_I2C_ADDR, REG_MODE_CONFIG, 1)
        except Exception as e:
            self._bus = None
            self._connected = False
            self._hardware_absent = True
            print(f"[max30102_raw] No device at I2C 0x{MAX30102_I2C_ADDR:02X}: {e}")
            print("[max30102_raw] Raw PPG will use synthetic fallback. "
                  "Connect a direct-I2C MAX30102 breakout for real data.")
            return

        try:
            # --- Step 1: Wake from shutdown ---
            # If the device was stopped (MODE=0x80), clear the shutdown bit.
            # We write 0x00 (heart-rate mode, not shutdown) as a safe base
            # before configuring — this ensures the part is awake without
            # triggering a full reset that can lock up clone modules.
            mode = self._read_reg(REG_MODE_CONFIG, 1)
            if mode and mode[0] & 0x80:
                self._write_reg(REG_MODE_CONFIG, 0x00)
                time.sleep(0.02)

            # --- Step 2: Configure sample timing ---
            # SPO2 mode, 100 samples/sec, 411 μs pulse width, 18-bit ADC range.
            # SPO2_SR[4:2] = 001 = 100 sps
            # SPO2_PW[1:0] = 11  = 411 μs pulse, 18-bit ADC
            self._write_reg(REG_SPO2_CONFIG, 0x27)   # 0b00100111

            # --- Step 3: Configure FIFO ---
            # No sample averaging, FIFO rollover enabled, A_FULL = 0.
            self._write_reg(REG_FIFO_CONFIG, 0x10)   # 0b00010000

            # --- Step 4: Set LED currents ---
            # ~25 mA each (0x3F).  The Red LED pulses at ~4 % duty cycle
            # (411 μs × 100 Hz) so the average glow is subtle — look closely
            # at the LED window in normal indoor light, or dim the room.
            self._write_reg(REG_LED1_PA, 0x3F)   # IR  LED
            self._write_reg(REG_LED2_PA, 0x3F)   # Red LED

            # --- Step 5: Enable interrupts ---
            # A_FULL (bit 7) + PPG_RDY (bit 6).
            self._write_reg(REG_INTR_ENABLE_1, 0xC0)

            # --- Step 6: START sampling ---
            # MODE[2:0] = 0b011 = SpO2 mode — both IR and Red LEDs fire.
            # This is the I²C equivalent of the Modbus "start collect" command
            # (write 0x0001 to register 0x0010).  Must be written LAST.
            self._write_reg(REG_MODE_CONFIG, 0x03)
            time.sleep(0.01)

            # --- Step 7: Flush stale POR data from FIFO ---
            self._flush_fifo()

            self._connected = True
            print(f"[max30102_raw] Initialised at I2C 0x{MAX30102_I2C_ADDR:02X}, "
                  f"{PPG_SAMPLE_RATE} sps, FIFO depth {FIFO_DEPTH}")

        except Exception as e:
            self._bus = None
            self._connected = False
            self._hardware_absent = True
            print(f"[max30102_raw] Init error: {e}")
            print("[max30102_raw] Raw PPG will use synthetic fallback.")

    def _write_reg(self, reg, value):
        """Write a single byte to a register."""
        if self._bus:
            self._bus.write_byte_data(MAX30102_I2C_ADDR, reg, value)

    def _read_reg(self, reg, length=1):
        """Read bytes from a register (I2C repeated-start block read)."""
        if self._bus:
            return self._bus.read_i2c_block_data(MAX30102_I2C_ADDR, reg, length)
        return []

    def _flush_fifo(self):
        """Read and discard all FIFO contents."""
        wr_ptr = self._read_reg(REG_FIFO_WR_PTR, 1)[0] & 0x1F
        rd_ptr = self._read_reg(REG_FIFO_RD_PTR, 1)[0] & 0x1F
        available = (wr_ptr - rd_ptr) % (FIFO_DEPTH + 1)
        if available > 0:
            self._read_reg(REG_FIFO_DATA, available * FIFO_BYTES_PER_SAMPLE)

    # ------------------------------------------------------------------
    # Poll — called at ~16 Hz by SensorBase.run()
    # ------------------------------------------------------------------
    def poll(self):
        """Read available FIFO samples, unpack, and return raw data + analysis.

        Returns a dict with:
            ir_samples, red_samples: lists of recent raw 18-bit ADC values
            sample_timestamps: parallel list of time.time() values
            error: None on success, str on error
        """
        if self._bus is None:
            return {"error": "Sensor not initialised — no I2C device at 0x57"}

        try:
            # Read FIFO pointers
            wr_ptr = self._read_reg(REG_FIFO_WR_PTR, 1)[0] & 0x1F
            rd_ptr = self._read_reg(REG_FIFO_RD_PTR, 1)[0] & 0x1F
        except Exception as e:
            return {"error": f"I2C read error: {e}"}

        available = (wr_ptr - rd_ptr) % (FIFO_DEPTH + 1)
        if available == 0:
            # No new samples — FIFO is empty.
            # Track consecutive empty polls so run() can auto-disable this
            # sensor if the FIFO never fills (e.g. DFRobot Gravity module
            # at 0x57, which has an MCU that doesn't expose raw FIFO).
            self._empty_polls += 1
            # Return empty ir_buffer so we don't overwrite mock fallback
            # data in the registry.  The mock checks for non-empty ir_buffer
            # to detect real HW activity — empty buffers won't block it.
            return {"error": None, "ir_samples": [], "red_samples": [],
                    "sample_count": 0,
                    "ir_buffer": [],
                    "red_buffer": [],
                    "buffer_size": 0,
                    "analysis": self._processor.feed([]),
                    "source": "live",
                    "timestamp": time.time()}

        try:
            raw_bytes = self._read_reg(REG_FIFO_DATA,
                                       available * FIFO_BYTES_PER_SAMPLE)
        except Exception as e:
            return {"error": f"FIFO read error: {e}"}

        expected = available * FIFO_BYTES_PER_SAMPLE
        if len(raw_bytes) < expected:
            return {"error": f"Short FIFO read: {len(raw_bytes)}/{expected} bytes"}

        # Unpack 18-bit samples from 3-byte triplets
        now = time.time()
        ir_new, red_new = [], []
        for i in range(0, expected, FIFO_BYTES_PER_SAMPLE):
            b = raw_bytes[i:i + FIFO_BYTES_PER_SAMPLE]
            # IR: 3 bytes, MSB first, mask to 18 bits
            ir_val = ((b[0] << 16) | (b[1] << 8) | b[2]) & 0x3FFFF
            # Red: 3 bytes, MSB first, mask to 18 bits
            red_val = ((b[3] << 16) | (b[4] << 8) | b[5]) & 0x3FFFF
            ir_new.append(ir_val)
            red_new.append(red_val)

        # Append to ring buffers
        self._ir_buffer.extend(ir_new)
        self._red_buffer.extend(red_new)

        # Reset empty-poll counter — we got real data
        self._empty_polls = 0

        # Run PPG signal analysis
        analysis = self._processor.feed(ir_new, timestamps=None, red_samples=red_new)

        return {
            "ir_samples": list(ir_new),
            "red_samples": list(red_new),
            "sample_count": len(ir_new),
            "ir_buffer": list(self._ir_buffer),
            "red_buffer": list(self._red_buffer),
            "buffer_size": len(self._ir_buffer),
            "analysis": analysis,
            "error": None,
            "source": "live",
            "timestamp": now,
        }

    # ------------------------------------------------------------------
    # Override run() — skip registry updates when hardware is absent
    # ------------------------------------------------------------------
    def run(self):
        """Polling loop.  Does NOT write to registry when hardware is absent
        OR when consecutive empty-FIFO polls exceed threshold, so a mock
        fallback can provide data instead.

        Auto-disables itself after 50 consecutive empty FIFO polls (~3 s at
        60 ms interval) — this handles the DFRobot Gravity module at 0x57
        whose MCU responds to I2C but never populates the raw MAX30102 FIFO.
        """
        EMPTY_DISABLE_THRESHOLD = 50  # ~3 seconds of empty polls

        while not self.shutdown_event.is_set():
            try:
                data = self.poll()
                data.setdefault("timestamp", time.time())
                self._connected = (data.get("error") is None)
            except Exception as e:
                data = {
                    "error": str(e),
                    "timestamp": time.time(),
                    "ir_samples": [], "red_samples": [],
                    "sample_count": 0,
                    "ir_buffer": [],
                    "red_buffer": [],
                    "buffer_size": 0,
                    "analysis": self._processor.feed([]),
                }
                self._connected = False

            # Auto-disable: if the FIFO has been empty for too long, this
            # is probably a DFRobot Gravity module (or similar MCU-based
            # device) that can't provide raw PPG.  Stop writing so the mock
            # fallback takes over.
            if not self._hardware_absent and self._empty_polls >= EMPTY_DISABLE_THRESHOLD:
                self._hardware_absent = True
                print("[max30102_raw] FIFO empty for {:.0f}s — disabling raw I2C. "
                      "Using synthetic fallback for PPG waveform."
                      .format(self._empty_polls * self.poll_interval_s))

            # Only write to registry when we have actual samples to share.
            # Empty polls must never overwrite mock fallback data.
            if not self._hardware_absent and data.get("sample_count", 0) > 0:
                self.registry.update(self.name, data)

            self.shutdown_event.wait(self.poll_interval_s)

    # ------------------------------------------------------------------
    # Clean shutdown
    # ------------------------------------------------------------------
    def stop(self):
        """Put MAX30102 into low-power shutdown mode.

        Sets the SHDN bit (bit 7) to power down LEDs and ADC.
        The I²C interface stays alive so the device can be woken
        by clearing this bit on the next init.
        """
        if self._bus:
            try:
                self._write_reg(REG_MODE_CONFIG, 0x80)
            except Exception:
                pass
        self._connected = False
