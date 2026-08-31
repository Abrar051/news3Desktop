#!/usr/bin/env python3
# -*- coding: utf-8 -*-
'''
  @file  bt_receive.py
  @brief PC side: receive the sensor stream from the Pi (bt_transmit.py) over
         Bluetooth Classic SPP and print it.
         No third-party packages needed - standard library only.

  Modes, picked automatically:
   - Windows: RFCOMM via pybluez2 (pip install pybluez2 - prebuilt wheel)
   - Linux:  direct RFCOMM socket - needs a Python built with Bluetooth
     support (system python3 has it; some Anaconda builds do not)
   - Linux fallback: starts `rfcomm connect` itself (one sudo password)
     and reads /dev/rfcomm0. Works with any Python.

  @usage
         Linux:   ./run.sh           # picks the best Python for you
         Windows: run.bat            # or: python bt_receive.py [pi_mac]
'''

import json
import os
import subprocess
import sys
import time

PI_MAC          = "98:FE:54:09:5F:90"   # default target (the Pi)
RFCOMM_CHAN     = 1                     # fixed channel - see bt_transmit.py
RFCOMM_DEV      = "/dev/rfcomm0"
CONNECT_RETRIES = 10
RETRY_DELAY     = 3                     # seconds

def parse_and_print(line):
    try:
        p = json.loads(line.decode())
    except Exception:
        return
    print(f"{p.get('time')} | ambient {p.get('ambient_c')} C | "
          f"human {p.get('human_c')} C ({p.get('status')}) | "
          f"SpO2 {p.get('spo2')}% | HR {p.get('hr')} bpm")

def stream_from_socket(mac):
    import socket
    print(f"Connecting to {mac} channel {RFCOMM_CHAN}...")
    for attempt in range(1, CONNECT_RETRIES + 1):
        sock = None
        try:
            sock = socket.socket(socket.AF_BLUETOOTH, socket.SOCK_STREAM,
                                 socket.BTPROTO_RFCOMM)
            sock.settimeout(5)          # only for the connect step
            sock.connect((mac, RFCOMM_CHAN))
            sock.settimeout(None)
            print("Connected! Streaming sensor data:\n")

            buffer = b""
            while True:
                data = sock.recv(1024)
                if not data:
                    raise ConnectionError("link closed by the Pi")
                buffer += data
                while b"\n" in buffer:
                    line, buffer = buffer.split(b"\n", 1)
                    parse_and_print(line)

        except Exception as e:
            print(f"Connection error ({attempt}/{CONNECT_RETRIES}): {e} - "
                  f"retrying in {RETRY_DELAY}s")
            time.sleep(RETRY_DELAY)
        finally:
            if sock is not None:
                try:
                    sock.close()
                except Exception:
                    pass

    print("Giving up. Is the Pi paired and bt_transmit.py running?")

def start_rfcomm(mac):
    '''Launch `rfcomm connect` (asks for the sudo password once) and wait for
    /dev/rfcomm0 to appear. Returns the rfcomm process, or None if the port
    already exists.'''
    if os.path.exists(RFCOMM_DEV):
        print(f"{RFCOMM_DEV} already present - using it.")
        return None

    print(f"Starting: sudo rfcomm connect hci0 {mac} {RFCOMM_CHAN}")
    print("(type your sudo password if asked)\n")
    proc = subprocess.Popen(
        ["sudo", "rfcomm", "connect", "hci0", mac, str(RFCOMM_CHAN)],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    while not os.path.exists(RFCOMM_DEV):
        if proc.poll() is not None:
            print("rfcomm exited before creating the port - run it manually "
                  "to see the error:")
            print(f"  sudo rfcomm connect hci0 {mac} {RFCOMM_CHAN}")
            while not os.path.exists(RFCOMM_DEV):
                time.sleep(3)
            return None
        time.sleep(1)
    print(f"{RFCOMM_DEV} is up.")
    return proc

def stream_from_rfcomm_dev(mac):
    proc = start_rfcomm(mac)
    if not os.path.exists(RFCOMM_DEV):
        print(f"{RFCOMM_DEV} never appeared - giving up.")
        if proc is not None:
            proc.terminate()
        return
    try:
        print(f"Reading {RFCOMM_DEV} ...\n")
        with open(RFCOMM_DEV, "rb", buffering=0) as f:
            buffer = b""
            while True:
                chunk = f.read(256)
                if not chunk:
                    print("rfcomm link closed.")
                    return
                buffer += chunk
                while b"\n" in buffer:
                    line, buffer = buffer.split(b"\n", 1)
                    parse_and_print(line)
    finally:
        if proc is not None:
            proc.terminate()

def stream_windows(mac):
    '''Windows path: RFCOMM via the pybluez2 package (prebuilt wheel).'''
    try:
        import bluetooth
    except ImportError:
        print("Windows needs the pybluez2 package. Run:")
        print("  pip install pybluez2")
        print("then try again. Also pair 'Pi-Health' once in Windows")
        print("Settings > Bluetooth & devices > Add device.")
        return

    print(f"Connecting to {mac} channel {RFCOMM_CHAN}...")
    for attempt in range(1, CONNECT_RETRIES + 1):
        sock = None
        try:
            sock = bluetooth.BluetoothSocket(bluetooth.RFCOMM)
            sock.connect((mac, RFCOMM_CHAN))
            print("Connected! Streaming sensor data:\n")

            buffer = b""
            while True:
                data = sock.recv(1024)
                if not data:
                    raise ConnectionError("link closed by the Pi")
                buffer += data
                while b"\n" in buffer:
                    line, buffer = buffer.split(b"\n", 1)
                    parse_and_print(line)

        except Exception as e:
            print(f"Connection error ({attempt}/{CONNECT_RETRIES}): {e} - "
                  f"retrying in {RETRY_DELAY}s")
            time.sleep(RETRY_DELAY)
        finally:
            if sock is not None:
                try:
                    sock.close()
                except Exception:
                    pass

    print("Giving up. Is the Pi paired and bt_transmit.py running?")

def main():
    mac = sys.argv[1] if len(sys.argv) > 1 else PI_MAC
    print(f"Target: {mac} channel {RFCOMM_CHAN}")

    try:
        if sys.platform.startswith("win"):
            stream_windows(mac)
            return

        import socket
        socket.AF_BLUETOOTH
        has_bt = True
    except AttributeError:
        has_bt = False

    try:
        if has_bt:
            stream_from_socket(mac)
        else:
            print("This Python has no Bluetooth socket support (common in "
                  "Anaconda).")
            print("Using the rfcomm serial port...\n")
            stream_from_rfcomm_dev(mac)
    except KeyboardInterrupt:
        print("\nStopped.")

    # Keep the console open when double-clicking the standalone exe
    if getattr(sys, "frozen", False):
        try:
            input("Press Enter to exit...")
        except Exception:
            pass

if __name__ == "__main__":
    main()
