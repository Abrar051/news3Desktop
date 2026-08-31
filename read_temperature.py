import smbus2
import time

BUS_NUM  = 1
MLX_ADDR = 0x5A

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

bus = smbus2.SMBus(BUS_NUM)
try:
    while True:
        ambient_c = read_temp_reg(bus, 0x06)
        obj_c     = read_temp_reg(bus, 0x07)

        ambient_f = celsius_to_fahrenheit(ambient_c)
        obj_f     = celsius_to_fahrenheit(obj_c)

        status = human_temp_status(obj_c)

        print(f"Ambient : {ambient_c:.2f} °C  |  {ambient_f:.2f} °F")
        print(f"Human   : {obj_c:.2f} °C  |  {obj_f:.2f} °F  |  Status: {status}")
        print("-" * 55)
        time.sleep(1)

except KeyboardInterrupt:
    print("Stopped.")
finally:
    bus.close()
