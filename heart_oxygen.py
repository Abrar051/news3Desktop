#!/usr/bin/env python3

import serial
import time

SERIAL_PORT = "/dev/ttyAMA0"
BAUD_RATE = 9600
DEVICE_ADDR = 0x20

def crc16(data):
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

def build_read(register, count):
    frame = [
        DEVICE_ADDR,
        0x03,
        (register >> 8) & 0xFF,
        register & 0xFF,
        (count >> 8) & 0xFF,
        count & 0xFF,
    ]
    frame += crc16(frame)
    return bytes(frame)

def build_write(register, value):
    frame = [
        DEVICE_ADDR,
        0x06,
        (register >> 8) & 0xFF,
        register & 0xFF,
        (value >> 8) & 0xFF,
        value & 0xFF,
    ]
    frame += crc16(frame)
    return bytes(frame)

def sensor_start_collect(ser):
    # Start collecting: write 0x0001 to register 0x0010
    ser.reset_input_buffer()
    ser.write(build_write(0x0010, 0x0001))
    time.sleep(0.2)
    resp = ser.read(8)
    return resp

def sensor_read_hr_spo2(ser):
    # Read HR/SpO2: register 0x0006, count 0x0004
    ser.reset_input_buffer()
    ser.write(build_read(0x0006, 0x0004))
    time.sleep(0.2)
    resp = ser.read(13)

    if len(resp) != 13:
        return None, None, resp

    # Response:
    # [0] addr
    # [1] func
    # [2] valid bytes = 0x08
    # [3] SPO2 (1 byte)
    # [4] reserved
    # [5][6][7][8] Heartbeat (4 bytes)
    # [9][10] reserved
    # [11][12] CRC

    spo2 = resp[3]
    hr = (resp[5] << 24) | (resp[6] << 16) | (resp[7] << 8) | resp[8]

    if spo2 > 100:
        spo2 = 0
    if hr == 0xFFFFFFFF or hr > 300:
        hr = 0

    return hr, spo2, resp

def spo2_status(v):
    if v == 0:
        return "No reading"
    if v >= 95:
        return "Normal"
    if v >= 90:
        return "Low"
    return "Critical"

def hr_status(v):
    if v == 0:
        return "No reading"
    if v < 60:
        return "Low"
    if v <= 100:
        return "Normal"
    return "High"

def main():
    print("=" * 55)
    print("  DFRobot MAX30102 - Heart Rate & SpO2 Monitor")
    print("  Keep finger steady on the sensor")
    print("=" * 55)

    try:
        ser = serial.Serial(
            port=SERIAL_PORT,
            baudrate=BAUD_RATE,
            bytesize=serial.EIGHTBITS,
            parity=serial.PARITY_NONE,
            stopbits=serial.STOPBITS_ONE,
            timeout=2
        )

        print(f"Connected: {SERIAL_PORT} @ {BAUD_RATE} baud")
        start_resp = sensor_start_collect(ser)
        print("Start response:", [hex(b) for b in start_resp])
        print("Sensor warming up...\n")
        time.sleep(2)

        while True:
            hr, spo2, raw = sensor_read_hr_spo2(ser)

            if hr is None:
                print("No response:", [hex(b) for b in raw])
            elif hr == 0 and spo2 == 0:
                print("No valid reading yet - keep finger still")
                print("Raw:", [hex(b) for b in raw])
            else:
                print(f"Heart Rate : {hr:>4} BPM   | {hr_status(hr)}")
                print(f"SpO2       : {spo2:>4} %     | {spo2_status(spo2)}")
                print("-" * 55)

            time.sleep(4)

    except KeyboardInterrupt:
        print("\nStopped.")
    except serial.SerialException as e:
        print("Serial error:", e)
    finally:
        try:
            ser.close()
        except:
            pass

if __name__ == "__main__":
    main()
