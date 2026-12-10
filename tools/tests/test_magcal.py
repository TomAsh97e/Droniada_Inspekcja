#!/usr/bin/env python3
"""Test kalibracji kompasu na danych syntetycznych (znane hard/soft iron).

Uruchomienie:  .venv/bin/python tools/tests/test_magcal.py
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import magcal  # noqa: E402


def main():
    rng = np.random.default_rng(1)
    R_true = 0.50                                     # pole Ziemi [Gs]
    u = rng.normal(size=(4000, 3))
    b = R_true * u / np.linalg.norm(u, axis=1, keepdims=True)
    c_true = np.array([0.12, -0.31, 0.05])            # hard iron
    S = np.array([[1.10, 0.05, 0.00],                 # soft iron (zniekształcenie)
                  [0.05, 0.92, 0.03],
                  [0.00, 0.03, 1.02]])
    m = b @ S.T + c_true + rng.normal(0, 0.002, b.shape)   # + szum 2 mGs

    c, W, R = magcal.fit_ellipsoid(m)
    cal = magcal.apply(m, c, W)
    print("środek:", np.round(c, 4), "prawdziwy:", c_true)
    print(f"R = {R:.4f} Gs, rozrzut |B| przed {magcal.spread_pct(m - m.mean(0)):.1f} %, "
          f"po {magcal.spread_pct(cal):.2f} %, brak pokrycia: {magcal.direction_coverage(cal)}")
    assert np.allclose(c, c_true, atol=0.003), "hard iron"
    assert magcal.spread_pct(cal) < 1.0, "soft iron"
    assert abs(R - R_true * np.cbrt(np.linalg.det(S))) < 0.01, "promień"
    assert magcal.direction_coverage(cal) == []

    # Za mało orientacji (tylko obrót w poziomie) -> czytelny błąd albo zła jakość
    flat = m[np.abs(b[:, 2]) < 0.05]
    try:
        c2, W2, _ = magcal.fit_ellipsoid(flat)
        missing = magcal.direction_coverage(magcal.apply(flat, c2, W2))
        print("dane płaskie: brak pokrycia", missing)
        assert "+Z" in missing and "-Z" in missing, "płaskie dane muszą zostać wykryte"
    except (ValueError, np.linalg.LinAlgError) as e:
        print("dane płaskie: odrzucone —", e)
    print("OK: kalibracja odtwarza znane przesunięcie i zniekształcenie")


if __name__ == "__main__":
    main()
