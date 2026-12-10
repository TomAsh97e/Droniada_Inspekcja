#!/usr/bin/env python3
"""Etap 6: kalibracja przesunięcia od negatora WS (mikrofony 2 i 4).

  python tools/array_cal.py -t 10 --height 60

Telefon z białym szumem trzymany nieruchomo ok. 60 cm NAD ŚRODKIEM prostokąta,
głośnikiem w dół. Dźwięk dociera wtedy do wszystkich mikrofonów (prawie)
jednocześnie, więc zmierzone opóźnienia to głównie przesunięcie od negatora.

Model czasu dotarcia do mikrofonu i [próbki]:
    t_i = c0 + INV·inv_i + kx·x_i + ky·y_i
  inv_i = 1 dla M2, M4 (WS przez negator) — leżą po przekątnej,
  kx, ky — telefon nie całkiem nad środkiem (nachylenie kierunku od pionu).
Przekątne M1–M3 i M2–M4 sprawiają, że wzór „INV” jest niezależny od
przesunięcia telefonu, więc INV mierzymy bez dokładnego celowania.
Założenie: bloki SAI A i B próbkują w tej samej chwili (wspólne SCK/WS,
firmware: ab_skew ≤ 1 słowo).

Wynik zapisywany do tools/array_cal.json (używany przy wyznaczaniu kierunku).
"""
import argparse
import json
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import array_geom as geom  # noqa: E402
import audio  # noqa: E402

CAL_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "array_cal.json")
NFFT = 4096
PAIRS = [(i, j) for i in range(4) for j in range(i + 1, 4)]


def pair_lags(x, fs=audio.FS_NOM, nfft=NFFT):
    """Opóźnienia GCC-PHAT dla 6 par: lags[(i, j)] = t_j − t_i [próbki], plus liczba segmentów."""
    from scipy import signal
    from mic_test import gcc_phat
    x = x - x.mean(axis=0)
    sos = signal.butter(4, [300, 6000], btype="band", fs=fs, output="sos")
    xf = signal.sosfiltfilt(sos, x, axis=0)
    starts = np.arange(0, len(xf) - nfft, nfft // 4)
    if len(starts) == 0:
        return {}, 0, {}
    e = np.array([xf[i:i + nfft].std() for i in starts])
    active = starts[e > 3 * np.percentile(e, 10)] if e.max() > 3 * np.percentile(e, 10) else starts
    lags, peaks = {}, {}
    for i, j in PAIRS:
        lags[(i, j)], peaks[(i, j)] = gcc_phat(xf[:, i], xf[:, j], nfft, max_lag=16, up=32, active=active)
    return lags, len(active), peaks


def solve(lags):
    """Z 6 opóźnień par: czasy t (t_M1 = 0), reszta dopasowania i parametry modelu."""
    A, b = [], []
    for (i, j), v in lags.items():
        row = np.zeros(4)
        row[j], row[i] = 1.0, -1.0
        A.append(row[1:])            # t_0 = 0
        b.append(v)
    A, b = np.array(A), np.array(b)
    t_rest, *_ = np.linalg.lstsq(A, b, rcond=None)
    t = np.concatenate([[0.0], t_rest])
    resid = b - A @ t_rest
    M = np.column_stack([np.ones(4), geom.INVERTED, geom.MIC_POS[:, 0], geom.MIC_POS[:, 1]])
    c0, inv, kx, ky = np.linalg.solve(M, t)
    # kx = −fs·ex/(h·c): nachylenie kierunku do telefonu od pionu
    tilt_x = np.degrees(np.arctan(-kx * geom.C_SOUND / geom.FS))
    tilt_y = np.degrees(np.arctan(-ky * geom.C_SOUND / geom.FS))
    return {"t": t, "resid_rms": float(np.sqrt(np.mean(resid ** 2))), "inv": float(inv),
            "tilt_x_deg": float(tilt_x), "tilt_y_deg": float(tilt_y)}


def check(ok, text):
    print(f"  [{'OK ' if ok else 'ŹLE'}] {text}")
    return ok


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-p", "--port", default=audio.default_port())
    ap.add_argument("-t", "--time", type=float, default=10)
    ap.add_argument("--height", type=float, default=60, help="wysokość telefonu nad płytą [cm]")
    ap.add_argument("--no-save", action="store_true")
    args = ap.parse_args()

    from mic_test import STARTUP_S, check_status, check_stream, record
    print("Telefon z białym szumem ok. %.0f cm nad środkiem prostokąta, głośnikiem w dół." % args.height)
    print("Trzymaj nieruchomo przez cały pomiar. W pokoju cicho.")
    input("Enter = start... ")
    s, st0, st1, x = record(args.port, args.time)
    ok = check_status(st0, st1) & check_stream(s, x)
    x = x[int(STARTUP_S * audio.FS_NOM):].astype(np.float64) / audio.FULL_SCALE
    if x.shape[1] < 4:
        sys.exit("Ramka ma mniej niż 4 kanały — czy wgrany jest firmware z etapu 6?")

    lvl = 20 * np.log10(x.std(axis=0) + 1e-12)
    print("Poziomy:", "  ".join(f"{n.split()[0]} {v:6.1f} dBFS" for n, v in zip(geom.MIC_NAMES, lvl)))
    ok &= check(lvl.max() - lvl.min() <= 3, f"podobny poziom we wszystkich mikrofonach: rozrzut "
                f"{lvl.max() - lvl.min():.1f} dB (wymagane ≤ 3)")
    ok &= check(lvl.min() >= -50, f"dźwięk wyraźnie nad szumem: najsłabszy {lvl.min():.1f} dBFS (wymagane ≥ −50)")

    lags, n_act, peaks = pair_lags(x)
    ok &= check(n_act >= 10, f"segmentów z dźwiękiem: {n_act} (wymagane ≥ 10)")
    print("Opóźnienia par (t_j − t_i, próbki):")
    for (i, j), v in lags.items():
        print(f"    M{i + 1}–M{j + 1}: {v:+.3f}   (szczyt GCC {peaks[(i, j)]:.2f})")
    r = solve(lags)
    print("Czasy względem M1 [próbki]:", "  ".join(f"M{k + 1} {v:+.3f}" for k, v in enumerate(r["t"])))
    ok &= check(r["resid_rms"] <= 0.1, f"spójność 6 par: reszta {r['resid_rms']:.3f} próbki (wymagane ≤ 0,1)")
    tilt = np.hypot(r["tilt_x_deg"], r["tilt_y_deg"])
    off_cm = np.tan(np.radians(tilt)) * args.height
    ok &= check(tilt <= 10, f"telefon nad środkiem: odchylenie {tilt:.1f}° od pionu "
                f"(≈ {off_cm:.1f} cm przy {args.height:.0f} cm), wymagane ≤ 10°")
    inv = r["inv"]
    ok &= check(0.3 <= abs(inv) <= 0.7,
                f"przesunięcie od negatora (M2, M4): {inv:+.3f} próbki ({inv / audio.FS_NOM * 1e6:+.1f} us), "
                "oczekiwane ok. ±0,5")
    if ok and not args.no_save:
        cal = {"date": time.strftime("%Y-%m-%d %H:%M"), "inv_samples": inv,
               "t_samples": [float(v) for v in r["t"]], "resid_rms": r["resid_rms"],
               "tilt_deg": [r["tilt_x_deg"], r["tilt_y_deg"]],
               "mic_pos_m": geom.MIC_POS.tolist()}
        with open(CAL_PATH, "w") as f:
            json.dump(cal, f, indent=2)
        print("Kalibracja zapisana:", CAL_PATH)
    print("Nagranie:", audio.save_wav(x * audio.FULL_SCALE, "array_cal"))
    print("WYNIK:", "ZALICZONY" if ok else "NIEZALICZONY")


if __name__ == "__main__":
    main()
