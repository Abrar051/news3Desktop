#!/usr/bin/env python3
# -*- coding: utf-8 -*-
'''
  @file  bt_transmit.py
  @brief Pi side: stream sensor data (MLX90614 temp + MAX30102 SpO2/HR)
         over Bluetooth Classic SPP (RFCOMM) as JSON lines.
         Standard library only - plain sockets + bluetoothctl + bt-agent.
         The Pi shows up as "Pi-Health". Pair/connect from the PC,
         then run bt_receive.py on the PC to read the stream.
  @run   ~/news3/bin/python bt_transmit.py
'''

import json
import shutil
import socket
import subprocess
import time

import smbus2

from read_sensors import (BUS_NUM, MAX30102_RETRY_EVERY,
                          read_temp_reg, celsius_to_fahrenheit,
                          human_temp_status, setup_max30102)

BT_ALIAS    = "Pi-Health"
RFCOMM_CHAN = 1   # fixed channel - bt_receive.py connects to this

def enable_adapter():
    '''Power on the adapter, set its name, make it discoverable/pairable and
    register a NoInputNoOutput pairing agent (bt-agent from bluez-tools -
    bluetoothctl's own agent registration is broken on this BlueZ build).
    Returns the bt-agent process - it must stay alive for pairing to work.'''
    for args in (["power", "on"],
                 ["system-alias", BT_ALIAS],
                 ["discoverable", "on"],
                 ["pairable", "on"]):
        subprocess.run(["bluetoothctl"] + args, capture_output=True)
        time.sleep(0.3)
    if shutil.which("bt-agent"):
        agent = subprocess.Popen(["bt-agent", "-c", "NoInputNoOutput"],
                                 stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL)
    else:
        # No bluez-tools installed — pairing must already exist on the
        # client (paired devices connect fine without an agent).
        print("bt-agent not found — new pairings may be rejected. "
              "Install bluez-tools for PIN-free pairing.")
        agent = None
    return agent

def read_sensors(bus, max30102):
    '''Read all sensors, return (payload_dict, max30102).'''
    payload = {"time": time.strftime("%H:%M:%S")}

    try:
        ambient_c = read_temp_reg(bus, 0x06)
        obj_c     = read_temp_reg(bus, 0x07)
        payload["ambient_c"] = round(ambient_c, 2)
        payload["human_c"]   = round(obj_c, 2)
        payload["human_f"]   = round(celsius_to_fahrenheit(obj_c), 2)
        payload["status"]    = human_temp_status(obj_c)
    except Exception:
        payload["ambient_c"] = None
        payload["human_c"]   = None
        payload["human_f"]   = None
        payload["status"]    = None

    spo2 = hr = None
    if max30102 is not None:
        try:
            max30102.get_heartbeat_SPO2()
            spo2 = max30102.SPO2
            hr   = max30102.heartbeat
        except Exception:
            max30102 = None   # dropped; re-init handled by caller

    payload["spo2"] = spo2 if spo2 not in (None, -1) else None
    payload["hr"]   = hr if hr not in (None, -1) else None
    return payload, max30102

def main():
    print("Bluetooth health sensor transmitter")
    print(f"Adapter alias: {BT_ALIAS}")
    agent = enable_adapter()

    # RFCOMM server on a fixed channel, plain stdlib socket (no Bluetooth
    # library needed - Linux sockets speak RFCOMM natively).
    server = socket.socket(socket.AF_BLUETOOTH, socket.SOCK_STREAM,
                           socket.BTPROTO_RFCOMM)
    server.bind(("00:00:00:00:00:00", RFCOMM_CHAN))
    server.listen(1)
    print(f"Waiting for a Bluetooth connection (RFCOMM channel {RFCOMM_CHAN})...")
    print("Pair with 'Pi-Health' from the PC, then run bt_receive.py")

    bus = smbus2.SMBus(BUS_NUM)
    max30102 = setup_max30102()
    next_retry = time.monotonic() + MAX30102_RETRY_EVERY

    client = None
    try:
        while True:
            try:
                client, addr = server.accept()
                print(f"Connected: {addr[0]}")
                while True:
                    if max30102 is None and time.monotonic() >= next_retry:
                        max30102 = setup_max30102()
                        next_retry = time.monotonic() + MAX30102_RETRY_EVERY
                    payload, max30102 = read_sensors(bus, max30102)
                    client.send((json.dumps(payload) + "\n").encode())
                    time.sleep(1)
            except OSError:
                print("Connection lost - waiting for a new connection...")
                try:
                    client.close()
                except Exception:
                    pass
                time.sleep(1)
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        try:
            client.close()
        except Exception:
            pass
        if agent is not None:
            agent.terminate()
        bus.close()

if __name__ == "__main__":
    main()
