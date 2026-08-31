#!/usr/bin/env python3
# -*- coding: utf-8 -*-
'''
  @file  read_sensors.py
  @brief Prime script to read all health sensor data:
           - MLX90614 IR thermometer (I2C addr 0x5A)   -> from read_temp.py
           - MAX30102 heart rate & SpO2 (I2C addr 0x57) -> from dfrobot_hsp.py
  @run   cd ~/Desktop/News3 && source ~/news3/bin/activate && python read_sensors.py
'''

import time
import smbus2
from DFRobot_BloodOxygen_S import DFRobot_BloodOxygen_S_i2c

BUS_NUM       = 1
MLX_ADDR      = 0x5A
MAX30102_ADDR = 0x57

MAX30102_INIT_TRIES  = 5     # init attempts at startup
MAX30102_RETRY_EVERY = 10    # seconds between re-init attempts if offline

def read_temp_reg(bus, reg):
    data = bus.read_i2c_block_data(MLX_ADDR, reg, 3)
    raw_val = (data[1] << 8) | data[0]
    if raw_val & 0x8000:
        raise ValueError(f"Error flag set: {data}")
    return raw_val * 0.02 - 273.15

def celsius_to_fahrenheit(c):
    return (c * 9/5) + 32

def human_temp_status(temp_c):
    if temp_c < 35.0:
        return "Low"
    elif temp_c <= 37.5:
        return "Normal"
    elif temp_c <= 38.5:
        return "Mild Fever"
    else:
        return "High Fever"

def setup_max30102():
    '''Start the MAX30102; return the sensor object or None if unavailable.'''
    max30102 = DFRobot_BloodOxygen_S_i2c(BUS_NUM, MAX30102_ADDR)
    for attempt in range(1, MAX30102_INIT_TRIES + 1):
        if max30102.begin():
            max30102.sensor_start_collect()
            time.sleep(1)
            print("MAX30102 ready (SpO2 + heart rate)")
            return max30102
        print(f"MAX30102 init fail ({attempt}/{MAX30102_INIT_TRIES}) - retrying...")
        time.sleep(1)
    print("MAX30102 unavailable - continuing with temperature only")
    return None

def main():
    print("=" * 55)
    print("  Health sensors - MLX90614 + MAX30102")
    print("=" * 55)

    bus = smbus2.SMBus(BUS_NUM)
    max30102 = setup_max30102()
    next_retry = time.monotonic() + MAX30102_RETRY_EVERY

    try:
        while True:
            # --- MLX90614 temperature ---
            try:
                ambient_c = read_temp_reg(bus, 0x06)
                obj_c     = read_temp_reg(bus, 0x07)
            except Exception:
                ambient_c = obj_c = None

            if ambient_c is None:
                print("Ambient : --")
                print("Human   : --")
            else:
                ambient_f = celsius_to_fahrenheit(ambient_c)
                obj_f     = celsius_to_fahrenheit(obj_c)
                status    = human_temp_status(obj_c)
                print(f"Ambient : {ambient_c:.2f} °C  |  {ambient_f:.2f} °F")
                print(f"Human   : {obj_c:.2f} °C  |  {obj_f:.2f} °F  |  Status: {status}")

            # --- MAX30102 SpO2 + heart rate ---
            if max30102 is not None:
                try:
                    max30102.get_heartbeat_SPO2()
                    spo2 = max30102.SPO2
                    hr   = max30102.heartbeat
                except Exception:
                    print("MAX30102 lost - will retry")
                    max30102 = None

            if max30102 is not None:
                if spo2 == -1 and hr == -1:
                    print("SpO2 / HR : no reading yet - keep finger steady on sensor")
                else:
                    print(f"SPO2      : {spo2}%")
                    print(f"Heart rate: {hr} Times/min")
            else:
                print("SpO2 / HR : sensor offline")

            print("-" * 55)

            # --- periodic re-init if MAX30102 is down ---
            if max30102 is None and time.monotonic() >= next_retry:
                max30102 = setup_max30102()
                next_retry = time.monotonic() + MAX30102_RETRY_EVERY

            time.sleep(1)

    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        bus.close()

if __name__ == "__main__":
    main()
