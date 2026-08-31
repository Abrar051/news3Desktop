import time
from collections import deque
import board
import busio
from adafruit_bme280 import basic as adafruit_bme280
import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation

i2c = busio.I2C(board.SCL, board.SDA)
bme280 = adafruit_bme280.Adafruit_BME280_I2C(i2c, address=0x76)

MAX_POINTS = 500
WINDOW_SECONDS = 10

x_data = deque(maxlen=MAX_POINTS)
hum_data = deque(maxlen=MAX_POINTS)
pres_data = deque(maxlen=MAX_POINTS)

start_time = time.time()

fig, axes = plt.subplots(2, 1, figsize=(10, 7), sharex=True)
fig.suptitle("BME280 Humidity and Pressure")

line_hum, = axes[0].plot([], [], color="blue", label="Humidity (%)")
line_pres, = axes[1].plot([], [], color="green", label="Pressure (hPa)")

axes[0].set_ylabel("Humidity (%)")
axes[1].set_ylabel("Pressure (hPa)")
axes[1].set_xlabel("Time (s)")

for ax in axes:
    ax.grid(True)
    ax.legend(loc="upper left")

def update(frame):
    t = time.time() - start_time

    hum = bme280.relative_humidity
    pres = bme280.pressure

    x_data.append(t)
    hum_data.append(hum)
    pres_data.append(pres)

    line_hum.set_data(x_data, hum_data)
    line_pres.set_data(x_data, pres_data)

    # Fixed scrolling time window
    if t < WINDOW_SECONDS:
        xmin = 0
        xmax = WINDOW_SECONDS
    else:
        xmin = t - WINDOW_SECONDS
        xmax = t

    for ax, y in zip(axes, [hum_data, pres_data]):
        ax.set_xlim(xmin, xmax)
        if len(y) > 1:
            ymin = min(y)
            ymax = max(y)
            pad = (ymax - ymin) * 0.1 if ymax != ymin else 1
            ax.set_ylim(ymin - pad, ymax + pad)

    return line_hum, line_pres

ani = FuncAnimation(fig, update, interval=50, cache_frame_data=False)
plt.tight_layout()
plt.show()
