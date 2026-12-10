#!/usr/bin/env python3
"""Test wyznaczania kierunku (doa.py) na danych syntetycznych.

Fala płaska (biały szum) z zadanego azymutu i elewacji, przesunięcie od negatora
w M2/M4, szum niezależny w każdym mikrofonie. Sprawdza błąd azymutu.

Uruchomienie:  .venv/bin/python tools/tests/test_doa.py
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import array_geom as geom  # noqa: E402
import doa  # noqa: E402
from test_array_cal import frac_delay  # noqa: E402


def plane_wave(az, el, inv, n=4096, snr_db=10, seed=0):
    rng = np.random.default_rng(seed)
    s = rng.standard_normal(n + 512)
    u = doa.az_el_to_u(az, el)
    t = -(geom.MIC_POS @ u) / geom.C_SOUND * geom.FS + inv * geom.INVERTED
    x = np.column_stack([frac_delay(s, ti) for ti in t])[256:256 + n]
    return x + 10 ** (-snr_db / 20) * rng.standard_normal(x.shape)


def main():
    inv = -0.508
    d = doa.Doa(inv=inv)
    errs = []
    qs = []
    for az0 in range(0, 360, 15):
        az = az0 + 0.37                                # poza węzłami siatki
        for el in (0, 20):
            x = plane_wave(az, el, inv, seed=az0 + el)
            a, e, q, _ = d.estimate(x)
            err = doa.ang_diff(a, az)
            errs.append(abs(err))
            qs.append(q)
            assert abs(err) <= 3, (az, el, a, e)
    print(f"OK: 48 kierunków, błąd azymutu max {max(errs):.1f}°, średnio {np.mean(errs):.2f}°")

    # bez kalibracji negatora (inv = 0) wzór „po przekątnej” nie pasuje do żadnej
    # fali płaskiej: kierunek zostaje, ale spada jakość dopasowania (ważne przy hałasie)
    d0 = doa.Doa(inv=0.0)
    r0 = [d0.estimate(plane_wave(az + 0.37, 0, inv, seed=az)) for az in range(0, 360, 15)]
    e0 = [abs(doa.ang_diff(r[0], az + 0.37)) for r, az in zip(r0, range(0, 360, 15))]
    q0 = [r[2] for r in r0]
    print(f"   jakość z kalibracją {np.mean(qs):.2f}, bez {np.mean(q0):.2f}; błąd bez kalibracji max {max(e0):.1f}°")
    assert np.mean(q0) < np.mean(qs)


if __name__ == "__main__":
    main()
