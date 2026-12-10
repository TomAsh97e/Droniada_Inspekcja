"""Geometria układu 4 mikrofonów (karton, prostokąt 107,5 × 93 mm, pomiar 2026-12-04).

Widok z góry na otwory akustyczne, strzałka PRZÓD do góry:

        M4 ──── 107,5 mm ──── M3          M1, M3: WS wprost z PE4
        │                      │          M2, M4: WS przez negator 74HC04
     93 mm                  93 mm         (M2 i M4 leżą po przekątnej)
        │                      │
        M1 ──── 107,5 mm ──── M2

Układ współrzędnych płyty: początek w środku prostokąta, x — do PRZODU,
y — w LEWO, z — w górę (w stronę otworów). Pozycje w metrach, kolejność = kanały 0..3.
"""
import numpy as np

C_SOUND = 343.0                         # m/s (ok. 20 °C)
FS = 16000.0

LONG_M = 0.1075                          # odległość M1–M2 i M4–M3
SHORT_M = 0.093                          # odległość M1–M4 i M2–M3

_hx, _hy = SHORT_M / 2, LONG_M / 2
MIC_POS = np.array([
    [-_hx, +_hy, 0.0],                   # M1: lewy dolny (tył, lewo)
    [-_hx, -_hy, 0.0],                   # M2: prawy dolny (tył, prawo)
    [+_hx, -_hy, 0.0],                   # M3: prawy górny (przód, prawo)
    [+_hx, +_hy, 0.0],                   # M4: lewy górny (przód, lewo)
])
INVERTED = np.array([0, 1, 0, 1])        # 1 = WS przez negator (M2, M4)
MIC_NAMES = ("M1 tył-lewo", "M2 tył-prawo", "M3 przód-prawo", "M4 przód-lewo")


def max_lag_samples():
    """Największe możliwe opóźnienie między dwoma mikrofonami [próbki]."""
    d = np.linalg.norm(MIC_POS[:, None, :] - MIC_POS[None, :, :], axis=2).max()
    return d / C_SOUND * FS
