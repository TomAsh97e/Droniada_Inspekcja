#!/usr/bin/env python3
"""Test kalibracji negatora (array_cal.py) na danych syntetycznych.

Biały szum z punktu nad płytą (przesuniętego o kilka cm od środka) + przesunięcie
od negatora 0,5 próbki w M2 i M4 + niezależny szum w każdym mikrofonie.
Sprawdza, czy INV i nachylenie wracają z błędem < 0,05 próbki / < 1°.

Uruchomienie:  .venv/bin/python tools/tests/test_array_cal.py
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import array_cal  # noqa: E402
import array_geom as geom  # noqa: E402


def frac_delay(x, d):
    """Opóźnienie sygnału o d próbek (ułamkowe, przez fazę FFT)."""
    n = len(x)
    X = np.fft.rfft(x)
    f = np.fft.rfftfreq(n)
    return np.fft.irfft(X * np.exp(-2j * np.pi * f * d), n)


def simulate(src, inv, seconds=8, snr_db=20, seed=0):
    rng = np.random.default_rng(seed)
    n = int(seconds * geom.FS)
    s = rng.standard_normal(n)
    dist = np.linalg.norm(geom.MIC_POS - src, axis=1)
    t = (dist - dist.min()) / geom.C_SOUND * geom.FS + inv * geom.INVERTED
    x = np.column_stack([frac_delay(s, ti) for ti in t])
    x += 10 ** (-snr_db / 20) * rng.standard_normal(x.shape)
    return x * 1e-2, t


def main():
    for src, inv in [((0.03, -0.02, 0.60), 0.5), ((0.0, 0.0, 0.6), -0.5), ((-0.05, 0.04, 0.5), 0.47)]:
        src = np.array(src)
        x, t_true = simulate(src, inv)
        lags, n_act, _ = array_cal.pair_lags(x)
        r = array_cal.solve(lags)
        tx = np.degrees(np.arctan(src[0] / src[2]))
        ty = np.degrees(np.arctan(src[1] / src[2]))
        # przybliżenie dalekiego pola: nachylenie z modelu liniowego ≈ kąt do źródła
        assert abs(r["inv"] - inv) < 0.05, (src, inv, r)
        assert abs(r["tilt_x_deg"] - tx) < 1.0 and abs(r["tilt_y_deg"] - ty) < 1.0, (src, r, tx, ty)
        assert r["resid_rms"] < 0.05, r
        print(f"OK: źródło {src * 100} cm, INV {inv:+.2f} -> {r['inv']:+.3f}, "
              f"nachylenie ({tx:+.1f}°, {ty:+.1f}°) -> ({r['tilt_x_deg']:+.1f}°, {r['tilt_y_deg']:+.1f}°), "
              f"reszta {r['resid_rms']:.3f}")


if __name__ == "__main__":
    main()
