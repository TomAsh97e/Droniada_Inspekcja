#!/usr/bin/env python3
"""Etap 1: podgląd MPU6050 na żywo.

  python tools/imu_view.py

Panele: akcelerometr [g], żyroskop [°/s], kąty z całkowania żyroskopu [°],
poziomica (przechylenie z akcelerometru).
Klawisze: b — bias żyroskopu z ostatnich 2 s (płytka nieruchomo), r — zeruj kąty,
          q — wyjście.  Po starcie przez 2 s nie ruszaj płytki (automatyczny bias).
"""
import argparse
import os
import sys
from collections import deque

import matplotlib

matplotlib.use("TkAgg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.animation import FuncAnimation  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import imu  # noqa: E402

WINDOW_S = 10.0
MAXLEN = int(WINDOW_S * 220)
COLORS = ["#d62728", "#2ca02c", "#1f77b4"]   # x czerwony, y zielony, z niebieski


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-p", "--port", default=imu.default_port())
    args = ap.parse_args()

    s = imu.ImuStream(args.port)
    st = s.status()
    print("Status:", st.get("i2c"), "who=" + st.get("who", "?"), "imu=" + st.get("imu", "?"))
    s.start()

    buf = deque(maxlen=MAXLEN)
    state = {"bias": np.zeros(3), "bias_set": False, "angle": np.zeros(3),
             "prev": None, "t0": None}

    fig = plt.figure(figsize=(13, 8))
    fig.canvas.manager.set_window_title("MPU6050 — podgląd na żywo")
    gs = fig.add_gridspec(3, 3)
    ax_a = fig.add_subplot(gs[0, :2])
    ax_g = fig.add_subplot(gs[1, :2], sharex=ax_a)
    ax_ang = fig.add_subplot(gs[2, :2], sharex=ax_a)
    ax_lvl = fig.add_subplot(gs[0:2, 2])
    ax_txt = fig.add_subplot(gs[2, 2])
    ax_txt.axis("off")

    la = [ax_a.plot([], [], c, lw=1, label=n)[0] for c, n in zip(COLORS, "xyz")]
    lg = [ax_g.plot([], [], c, lw=1, label=n)[0] for c, n in zip(COLORS, "xyz")]
    lang = [ax_ang.plot([], [], c, lw=1.5, label=n)[0] for c, n in zip(COLORS, "xyz")]
    ang_hist = deque(maxlen=MAXLEN)

    ax_a.set_ylabel("akcel. [g]")
    ax_a.set_ylim(-1.3, 1.3)
    ax_g.set_ylabel("żyro [°/s]")
    ax_g.set_ylim(-200, 200)
    ax_ang.set_ylabel("kąt z żyro [°]")
    ax_ang.set_ylim(-120, 120)
    ax_ang.set_xlabel("czas [s]")
    for a in (ax_a, ax_g, ax_ang):
        a.grid(alpha=0.3)
        a.legend(loc="upper left", ncol=3, fontsize=8)
    for y in (90, -90):
        ax_ang.axhline(y, color="gray", ls="--", lw=0.8)

    ax_lvl.set_title("poziomica (z akcelerometru)")
    ax_lvl.set_aspect("equal")
    ax_lvl.set_xlim(-90, 90)
    ax_lvl.set_ylim(-90, 90)
    for r in (10, 30, 60, 90):
        ax_lvl.add_patch(plt.Circle((0, 0), r, fill=False, color="gray", lw=0.6))
    ax_lvl.axhline(0, color="gray", lw=0.5)
    ax_lvl.axvline(0, color="gray", lw=0.5)
    ax_lvl.set_xlabel("przechylenie (roll) [°]")
    ax_lvl.set_ylabel("pochylenie (pitch) [°]")
    dot, = ax_lvl.plot([0], [0], "o", ms=14, color="#ff7f0e")
    txt = ax_txt.text(0, 1, "", va="top", family="monospace", fontsize=9)

    def on_key(ev):
        d = np.array(buf)
        if ev.key == "b" and len(d) > 50:
            last = d[d[:, imu.T] > d[-1, imu.T] - 2.0]
            state["bias"] = last[:, [imu.GX, imu.GY, imu.GZ]].mean(axis=0)
            state["angle"][:] = 0
        elif ev.key == "r":
            state["angle"][:] = 0
        elif ev.key == "q":
            plt.close(fig)

    fig.canvas.mpl_connect("key_press_event", on_key)

    def update(_):
        new = s.read()
        while s.ser.in_waiting:
            more = s.read()
            if len(more):
                new = np.vstack([new, more]) if len(new) else more
        if len(new) == 0:
            return []
        if state["t0"] is None:
            state["t0"] = new[0, imu.T]
        for row in new:
            g = row[[imu.GX, imu.GY, imu.GZ]] - state["bias"]
            if state["prev"] is not None:
                dt = row[imu.T] - state["prev"][0]
                state["angle"] += 0.5 * (g + state["prev"][1]) * dt
            state["prev"] = (row[imu.T], g)
            buf.append(row)
            ang_hist.append(state["angle"].copy())

        d = np.array(buf)
        t = d[:, imu.T] - state["t0"]
        if not state["bias_set"] and t[-1] > 2.0:     # automatyczny bias po 2 s
            first = d[t < 2.0]
            state["bias"] = first[:, [imu.GX, imu.GY, imu.GZ]].mean(axis=0)
            state["angle"][:] = 0
            state["bias_set"] = True
        ang = np.array(ang_hist)
        for i, c in enumerate((imu.AX, imu.AY, imu.AZ)):
            la[i].set_data(t, d[:, c])
        for i, c in enumerate((imu.GX, imu.GY, imu.GZ)):
            lg[i].set_data(t, d[:, c])
            lang[i].set_data(t, ang[:, i])
        ax_a.set_xlim(max(0, t[-1] - WINDOW_S), max(WINDOW_S, t[-1]))

        ax_, ay_, az_ = d[-20:, imu.AX].mean(), d[-20:, imu.AY].mean(), d[-20:, imu.AZ].mean()
        roll = np.degrees(np.arctan2(ay_, az_))
        pitch = np.degrees(np.arctan2(-ax_, np.hypot(ay_, az_)))
        dot.set_data([np.clip(roll, -90, 90)], [np.clip(pitch, -90, 90)])

        last2 = d[t > t[-1] - 2.0]
        fs = (len(last2) - 1) / (last2[-1, imu.T] - last2[0, imu.T]) if len(last2) > 2 else 0
        norm = np.linalg.norm(last2[:, [imu.AX, imu.AY, imu.AZ]], axis=1).mean()
        b = state["bias"]
        txt.set_text(
            f"częstotliwość  {fs:6.1f} Hz\n"
            f"|a|            {norm:6.3f} g\n"
            f"roll / pitch   {roll:+6.1f}° / {pitch:+6.1f}°\n"
            f"kąty żyro      {state['angle'][0]:+6.1f} {state['angle'][1]:+6.1f} "
            f"{state['angle'][2]:+6.1f}°\n"
            f"bias [°/s]     {b[0]:+.2f} {b[1]:+.2f} {b[2]:+.2f}"
            f"{'' if state['bias_set'] else '  (mierzę...)'}\n"
            f"temperatura    {last2[:, imu.TEMP].mean():6.1f} °C\n"
            f"zgubione       {s.gaps}\n"
            f"próbek         {s.count}\n\n"
            "b = bias, r = zeruj kąty, q = wyjście")
        return []

    _anim = FuncAnimation(fig, update, interval=50, cache_frame_data=False)  # noqa: F841
    fig.tight_layout()
    try:
        plt.show()
    finally:
        s.close()


if __name__ == "__main__":
    main()
