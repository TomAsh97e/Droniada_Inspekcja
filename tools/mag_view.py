#!/usr/bin/env python3
"""Etap 2: podgląd kompasu na żywo.

  python tools/mag_view.py

Lewo: chmura punktów w trzech rzutach (XY, XZ, YZ) — podczas obracania modułu
we wszystkich kierunkach powinna wypełnić elipsę (przed kalibracją) albo okrąg
(po kalibracji). Prawo: tarcza kompasu (gdy jest data/mag_calib.json).
Klawisze: c — wyczyść chmurę, q — wyjście.
"""
import argparse
import os
import sys
from collections import deque

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import imu  # noqa: E402
import magcal  # noqa: E402

MAXPTS = 4000


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-p", "--port", default=imu.default_port())
    ap.add_argument("--raw", action="store_true", help="pokazuj surowe dane mimo kalibracji")
    args = ap.parse_args()

    import matplotlib
    matplotlib.use("TkAgg")
    import matplotlib.pyplot as plt
    from matplotlib.animation import FuncAnimation

    cal = None
    if not args.raw and os.path.exists(magcal.DEFAULT_PATH):
        c, W, info = magcal.load()
        cal = (c, W, info.get("heading_sign", 1.0), info.get("heading_offset_deg", 0.0),
               "heading_sign" in info)
        print("Kalibracja:", magcal.DEFAULT_PATH)

    s = imu.ImuStream(args.port)
    st = s.status()
    print("Status:", st.get("i2c"), "mag=" + st.get("mag", "?"), "init=" + st.get("mag_init", "?"))
    s.start()
    pts = deque(maxlen=MAXPTS)

    fig = plt.figure(figsize=(14, 5.5))
    fig.canvas.manager.set_window_title("QMC5883L — podgląd na żywo")
    axs = [fig.add_subplot(1, 4, i + 1) for i in range(3)]
    dial = fig.add_subplot(1, 4, 4, projection="polar")
    pairs = [(0, 1, "X", "Y"), (0, 2, "X", "Z"), (1, 2, "Y", "Z")]
    scat = []
    for ax, (_a, _b, na, nb) in zip(axs, pairs):
        scat.append(ax.scatter([], [], s=2, alpha=0.5))
        ax.set_aspect("equal")
        ax.grid(alpha=0.3)
        ax.set_xlabel(f"{na} [Gs]")
        ax.set_ylabel(f"{nb} [Gs]")
        ax.set_title(f"{na}{nb} {'(skalibrowane)' if cal else '(surowe)'}")
    cur = [ax.plot([], [], "ro", ms=6)[0] for ax in axs]
    dial.set_theta_zero_location("N")
    dial.set_theta_direction(-1)                     # kurs rośnie zgodnie z zegarem
    dial.set_yticks([])
    dial.set_title("kurs" + ("" if cal and cal[4] else "\n(bez testu 'heading': 0° = oś X)"))
    needle, = dial.plot([0, 0], [0, 1], "r-", lw=3)
    txt = fig.text(0.76, 0.03, "", family="monospace", fontsize=10)

    def on_key(ev):
        if ev.key == "c":
            pts.clear()
        elif ev.key == "q":
            plt.close(fig)

    fig.canvas.mpl_connect("key_press_event", on_key)

    def update(_):
        s.read()
        while s.ser.in_waiting:
            s.read()
        m = s.read_mag()
        if len(m) == 0:
            return []
        B = m[:, [imu.MX, imu.MY, imu.MZ]]
        if cal:
            B = magcal.apply(B, cal[0], cal[1])
        pts.extend(B)
        P = np.array(pts)
        lim = max(0.6, np.abs(P).max() * 1.1)
        for k, ((a, b, _na, _nb), ax) in enumerate(zip(pairs, axs)):
            scat[k].set_offsets(P[:, [a, b]])
            cur[k].set_data([B[-1, a]], [B[-1, b]])
            ax.set_xlim(-lim, lim)
            ax.set_ylim(-lim, lim)
        last = B[-10:].mean(axis=0)
        h_xy = np.degrees(np.arctan2(last[1], last[0]))
        if cal:
            heading = (cal[2] * (h_xy - cal[3])) % 360
        else:
            heading = h_xy % 360
        needle.set_data([np.radians(heading)] * 2, [0, 1])
        txt.set_text(f"kurs   {heading:6.1f}°\n|B|    {np.linalg.norm(last):6.3f} Gs\n"
                     f"próbek {s.mag_count}\nzgub.  {s.mag_gaps}\n\nc = wyczyść, q = wyjście")
        return []

    _anim = FuncAnimation(fig, update, interval=50, cache_frame_data=False)  # noqa: F841
    fig.tight_layout()
    try:
        plt.show()
    finally:
        s.close()


if __name__ == "__main__":
    main()
