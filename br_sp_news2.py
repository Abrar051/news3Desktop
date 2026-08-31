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
RR_WINDOW = 60
MIN_BREATH_SEC = 1.2
NO_BREATH_TIMEOUT = 5.0

FAST_ALPHA = 0.35
SLOW_ALPHA = 0.03
THRESH_RH = 0.8   # try 0.8 first since you are seeing 60-70% RH near the nose

x_data = deque(maxlen=MAX_POINTS)
hum_data = deque(maxlen=MAX_POINTS)
pres_data = deque(maxlen=MAX_POINTS)

hist = deque(maxlen=600)
peak_times = deque()

rh_fast = None
rh_slow = None
last_peak_t = -999

start_time = time.time()

fig, axes = plt.subplots(2, 1, figsize=(11, 8), sharex=True)
fig.suptitle("BME280 Humidity and Pressure with NEWS2")

line_hum, = axes[0].plot([], [], color="blue", label="Humidity (%)")
line_pres, = axes[1].plot([], [], color="green", label="Pressure (hPa)")

axes[0].set_ylabel("Humidity (%)")
axes[1].set_ylabel("Pressure (hPa)")
axes[1].set_xlabel("Time (s)")

for ax in axes:
    ax.grid(True)
    ax.legend(loc="upper left")

rr_text = fig.text(0.12, 0.94, "RR: -- bpm", fontsize=12, fontweight="bold")
band_text = fig.text(0.12, 0.91, "NEWS2 Band: --", fontsize=12)
score_text = fig.text(0.12, 0.88, "NEWS2 RR Score: --", fontsize=12)
state_text = fig.text(0.12, 0.85, "State: waiting", fontsize=12)

def news2_rr_score(rr):
    if rr <= 8:
        return 3, "<=8"
    elif rr <= 11:
        return 1, "9-11"
    elif rr <= 20:
        return 0, "12-20"
    elif rr <= 24:
        return 2, "21-24"
    else:
        return 3, ">=25"

def process_breath(hum):
    global rh_fast, rh_slow, last_peak_t

    t = time.time()

    if rh_fast is None:
        rh_fast = hum
        rh_slow = hum
    else:
        rh_fast = FAST_ALPHA * hum + (1 - FAST_ALPHA) * rh_fast
        rh_slow = SLOW_ALPHA * hum + (1 - SLOW_ALPHA) * rh_slow

    hist.append((t, rh_fast))

    while peak_times and (t - peak_times[0] > RR_WINDOW):
        peak_times.popleft()

    breath_detected = False

    if len(hist) >= 3:
        t0, h0 = hist[-3]
        t1, h1 = hist[-2]
        t2, h2 = hist[-1]

        is_peak = (h1 > h0) and (h1 >= h2)
        above_baseline = (h1 - rh_slow) >= THRESH_RH
        outside_refractory = (t1 - last_peak_t) >= MIN_BREATH_SEC

        if is_peak and above_baseline and outside_refractory:
            peak_times.append(t1)
            last_peak_t = t1
            breath_detected = True

    rr = 0.0
    state = "no breath"

    if t - last_peak_t <= NO_BREATH_TIMEOUT:
        if len(peak_times) >= 2:
            intervals = [peak_times[i] - peak_times[i - 1] for i in range(1, len(peak_times))]
            mean_interval = sum(intervals) / len(intervals)
            rr = 60.0 / mean_interval if mean_interval > 0 else 0.0
        elif len(peak_times) == 1:
            rr = 0.0
        state = "breathing"
    else:
        rr = 0.0
        state = "timeout / no recent breath"

    return breath_detected, rr, rh_fast, rh_slow, state

def update(frame):
    t = time.time() - start_time

    hum = bme280.relative_humidity
    pres = bme280.pressure

    breath, rr, hum_filtered, hum_base, state = process_breath(hum)
    rr_rounded = round(rr)
    score, band = news2_rr_score(rr_rounded)

    x_data.append(t)
    hum_data.append(hum_filtered)
    pres_data.append(pres)

    line_hum.set_data(x_data, hum_data)
    line_pres.set_data(x_data, pres_data)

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

    rr_text.set_text(f"Respiratory Rate: {rr:.1f} breaths/min")
    band_text.set_text(f"NEWS2 Band: {band}")
    score_text.set_text(f"NEWS2 RR Score: {score}")
    state_text.set_text(f"State: {state}")

    if score == 0:
        score_text.set_color("green")
    elif score in [1, 2]:
        score_text.set_color("orange")
    else:
        score_text.set_color("red")

    if breath:
        state_text.set_color("green")
    elif "timeout" in state:
        state_text.set_color("red")
    else:
        state_text.set_color("black")

    return line_hum, line_pres, rr_text, band_text, score_text, state_text

ani = FuncAnimation(fig, update, interval=50, cache_frame_data=False)
plt.tight_layout(rect=[0, 0, 1, 0.84])
plt.show()
