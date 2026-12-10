#!/usr/bin/env python3
"""Etap 7: kierunek dźwięku na żywo (4 mikrofony, SRP-PHAT).

  python tools/doa_view.py

Tarcza widziana z góry: 0° = PRZÓD (strzałka na kartonie), 90° = LEWO,
180° = TYŁ, 270° = PRAWO. Czerwona strzałka = ostatni kierunek, kropki = historia.
Promień kropki = cos(elewacji): źródło w płaszczyźnie płyty na brzegu,
źródło nad płytą bliżej środka. Kierunek liczony tylko, gdy dźwięk jest
≥ 10 dB nad szumem tła. Klawisze: spacja — pauza, c — wyczyść historię, q — wyjście.
"""
import argparse
import os
import sys
from collections import deque

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import array_geom as geom  # noqa: E402
import audio  # noqa: E402
import doa  # noqa: E402

NFFT = 4096          # 256 ms
HOP = 1600           # nowe oszacowanie co 100 ms
HIST = 30
SNR_DB = 10.0


class Detector:
    """Śledzenie szumu tła (wolno w górę, szybko w dół) i próg detekcji."""

    def __init__(self):
        self.floor = None

    def update(self, level_db):
        if self.floor is None:
            self.floor = level_db
        elif level_db < self.floor:
            self.floor = 0.7 * self.floor + 0.3 * level_db
        else:
            self.floor += min(level_db - self.floor, 0.05)     # +0,5 dB/s przy 10 oszacowaniach/s
        return level_db >= self.floor + SNR_DB


def band_level_db(x):
    from scipy import signal
    sos = signal.butter(4, list(doa.BAND), btype="band", fs=audio.FS_NOM, output="sos")
    y = signal.sosfilt(sos, x - x.mean(axis=0), axis=0)
    return 20 * np.log10(y[len(y) // 4:].std() + 1e-12)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-p", "--port", default=audio.default_port())
    args = ap.parse_args()

    import matplotlib
    matplotlib.use("TkAgg")
    import matplotlib.pyplot as plt
    from matplotlib.animation import FuncAnimation

    est = doa.Doa(nfft=NFFT)
    print(f"Kalibracja negatora: {est.inv:+.3f} próbki" + ("" if est.inv else "  (BRAK tools/array_cal.json!)"))
    s = audio.AudioStream(args.port)
    s.start()
    buf = np.zeros((NFFT, 4))
    since = [0]
    det = Detector()
    hist = deque(maxlen=HIST)
    paused = [False]
    state = {"txt": "czekam na dźwięk..."}

    fig = plt.figure(figsize=(7.5, 8))
    fig.canvas.manager.set_window_title("Kierunek dźwięku — widok z góry")
    ax = fig.add_subplot(projection="polar")
    ax.set_theta_zero_location("N")
    ax.set_theta_direction(1)                    # przeciwnie do wskazówek: 90° = LEWO
    ax.set_ylim(0, 1.05)
    ax.set_yticklabels([])
    ax.set_thetagrids(range(0, 360, 45), ["0° PRZÓD", "45°", "90° LEWO", "135°", "180° TYŁ",
                                         "225°", "270° PRAWO", "315°"])
    # mikrofony (powiększone ×4 dla czytelności)
    for k, p in enumerate(geom.MIC_POS):
        th, r = np.arctan2(p[1], p[0]), np.hypot(p[0], p[1]) * 4
        ax.plot(th, r, "ks", ms=7)
        ax.text(th, r + 0.08, f"M{k + 1}", ha="center", va="center", fontsize=9)
    arrow, = ax.plot([], [], "r-", lw=3)
    dots = ax.scatter([], [], s=30, c=[], cmap="Reds", vmin=0, vmax=1)
    info = fig.text(0.02, 0.02, "", family="monospace", fontsize=10)

    def on_key(ev):
        if ev.key == " ":
            paused[0] = not paused[0]
        elif ev.key == "c":
            hist.clear()
        elif ev.key == "q":
            plt.close(fig)

    fig.canvas.mpl_connect("key_press_event", on_key)

    def update(_):
        x = s.read()
        while s.ser.in_waiting:
            y = s.read()
            if len(y):
                x = np.vstack([x, y]) if len(x) else y
        if len(x) and x.shape[1] >= 4:
            x = x[:, :4].astype(np.float64) / audio.FULL_SCALE
            n = min(len(x), NFFT)
            buf[:] = np.vstack([buf[n:], x[-n:]])
            since[0] += len(x)
        if paused[0] or since[0] < HOP:
            return []
        since[0] = 0
        lvl = band_level_db(buf)
        if det.update(lvl):
            az, el, q, _ = est.estimate(buf)
            hist.append((az, el, q))
            arrow.set_data([np.radians(az)] * 2, [0, np.cos(np.radians(el))])
            state["txt"] = (f"azymut {az:5.0f}°  elewacja {el:3.0f}°  jakość {q:4.2f}  "
                            f"poziom {lvl:6.1f} dBFS (tło {det.floor:6.1f})")
            print(f"\r{state['txt']}   ", end="", flush=True)
        else:
            state["txt"] = f"cisza: poziom {lvl:6.1f} dBFS, tło {det.floor:6.1f}, próg +{SNR_DB:.0f} dB"
        if hist:
            h = np.array(hist)
            dots.set_offsets(np.column_stack([np.radians(h[:, 0]), np.cos(np.radians(h[:, 1]))]))
            dots.set_array(np.linspace(0.2, 1, len(h)))
        info.set_text(state["txt"] + f"\nbloków {s.blocks}  zgubionych próbek {s.lost_samples}"
                      "   spacja = pauza, c = wyczyść, q = wyjście")
        return []

    _anim = FuncAnimation(fig, update, interval=50, cache_frame_data=False)  # noqa: F841
    try:
        plt.show()
    finally:
        print()
        s.close()


if __name__ == "__main__":
    main()
