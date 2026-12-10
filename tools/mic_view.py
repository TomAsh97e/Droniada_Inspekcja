#!/usr/bin/env python3
"""Etapy 4–6: podgląd mikrofonów na żywo (4 kanały = mikrofony 1..4).

  python tools/mic_view.py

Dla każdego kanału: przebieg z ostatniej 1 s, widmo (ostatnie 0,25 s) i poziom.
Klaśnij, mów, puść ton z telefonu. Klawisze: spacja — pauza, q — wyjście.
"""
import argparse
import os
import sys
from collections import deque

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import audio  # noqa: E402

WIN_S = 1.0
NFFT = 4096
NCH = 4
MIC_DESC = ("SAI A slot 0, WS wprost", "SAI A slot 1, WS przez negator",
            "SAI B slot 0, WS wprost", "SAI B slot 1, WS przez negator")


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-p", "--port", default=audio.default_port())
    args = ap.parse_args()

    import matplotlib
    matplotlib.use("TkAgg")
    import matplotlib.pyplot as plt
    from matplotlib.animation import FuncAnimation

    s = audio.AudioStream(args.port)
    st = s.status()
    print("Status:", "sai=" + st.get("sai", "?"), "sai_ker=" + st.get("sai_ker", "?"),
          "mckdiv=" + st.get("mckdiv", "?"))
    s.start()
    n_win = int(WIN_S * audio.FS_NOM)
    buf = deque(maxlen=n_win)
    paused = [False]

    fig, axs = plt.subplots(NCH, 2, figsize=(13, 9.5))
    fig.canvas.manager.set_window_title("INMP441 — podgląd na żywo")
    t = np.arange(n_win) / audio.FS_NOM - WIN_S
    f = np.fft.rfftfreq(NFFT, 1 / audio.FS_NOM)
    wave, spec, txt = [], [], []
    for k in range(NCH):
        ax = axs[k, 0]
        wave.append(ax.plot(t, np.zeros(n_win), lw=0.6)[0])
        ax.set_xlim(-WIN_S, 0)
        ax.set_ylim(-1, 1)
        ax.set_title(f"kanał {k} — mikrofon {k + 1} ({MIC_DESC[k]})", fontsize=9)
        ax.set_xlabel("czas [s]")
        ax.set_ylabel("× pełna skala (auto)")
        ax.grid(alpha=0.3)
        txt.append(ax.text(0.01, 0.95, "", transform=ax.transAxes, va="top", family="monospace"))
        ax = axs[k, 1]
        spec.append(ax.plot(f, np.full(len(f), -160.0), lw=0.8)[0])
        ax.set_xlim(0, audio.FS_NOM / 2)
        ax.set_ylim(-160, -20)
        ax.set_xlabel("częstotliwość [Hz]")
        ax.set_ylabel("dBFS")
        ax.grid(alpha=0.3)
    info = fig.text(0.01, 0.005, "", family="monospace")

    def on_key(ev):
        if ev.key == " ":
            paused[0] = not paused[0]
        elif ev.key == "q":
            plt.close(fig)

    fig.canvas.mpl_connect("key_press_event", on_key)
    win = np.hanning(NFFT)

    def update(_):
        x = s.read()
        while s.ser.in_waiting:
            y = s.read()
            if len(y):
                x = np.vstack([x, y]) if len(x) else y
        if len(x):
            buf.extend(x)
        if paused[0] or len(buf) < NFFT:
            return []
        X = np.array(buf, dtype=np.float64) / audio.FULL_SCALE
        for k in range(min(NCH, X.shape[1])):
            v = X[:, k]
            if len(v) < n_win:
                v = np.concatenate([np.zeros(n_win - len(v)), v])
            ac = v - v.mean()
            peak = np.abs(ac).max()
            scale = max(peak * 1.2, 1e-6)
            wave[k].set_ydata(ac / scale)
            P = np.abs(np.fft.rfft(ac[-NFFT:] * win)) * 2 / win.sum()
            spec[k].set_ydata(20 * np.log10(P + 1e-12))
            rms = ac[-4000:].std()
            txt[k].set_text(f"poziom {20 * np.log10(max(rms, 1e-9)):6.1f} dBFS  "
                            f"szczyt {20 * np.log10(max(peak, 1e-9)):6.1f} dBFS  "
                            f"skala ×{1 / scale:.0f}")
        info.set_text(f"bloków {s.blocks}  zgubionych próbek {s.lost_samples}  "
                      f"złych ramek {s.bad_frames}    spacja = pauza, q = wyjście")
        return []

    _anim = FuncAnimation(fig, update, interval=50, cache_frame_data=False)  # noqa: F841
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    try:
        plt.show()
    finally:
        s.close()


if __name__ == "__main__":
    main()
