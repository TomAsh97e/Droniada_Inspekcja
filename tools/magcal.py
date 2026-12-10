"""Kalibracja kompasu: dopasowanie elipsoidy (hard iron + soft iron).

Model: surowy pomiar m = W⁻¹·b + c, gdzie b — pole Ziemi (sfera o promieniu R),
c — przesunięcie (hard iron), W — macierz zniekształceń (soft iron).
Korekcja:  b = W · (m − c).
"""
import json
import os

import numpy as np


def fit_ellipsoid(m: np.ndarray):
    """Dopasowanie ogólnej kwadryki x'Ax + 2b'x = 1 metodą najmniejszych kwadratów.

    Zwraca (c, W, R): środek, macierz korekcji, promień pola [Gs].
    """
    x, y, z = m[:, 0], m[:, 1], m[:, 2]
    D = np.column_stack([x*x, y*y, z*z, 2*x*y, 2*x*z, 2*y*z, 2*x, 2*y, 2*z])
    v, *_ = np.linalg.lstsq(D, np.ones(len(m)), rcond=None)
    A = np.array([[v[0], v[3], v[4]],
                  [v[3], v[1], v[5]],
                  [v[4], v[5], v[2]]])
    bvec = v[6:9]
    c = -np.linalg.solve(A, bvec)
    k = 1.0 + c @ A @ c
    M = A / k                                    # (m−c)' M (m−c) = 1
    evals, evecs = np.linalg.eigh(M)
    if np.any(evals <= 0):
        raise ValueError("dopasowanie nie jest elipsoidą — za mało różnych orientacji")
    R = float(np.prod(evals) ** (-1.0 / 6.0))    # średni geometryczny promień
    W = R * (evecs @ np.diag(np.sqrt(evals)) @ evecs.T)
    return c, W, R


def apply(m: np.ndarray, c, W) -> np.ndarray:
    return (m - c) @ np.asarray(W).T


DIRS = np.array([[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1]], float)
DIR_NAMES = ["+X", "-X", "+Y", "-Y", "+Z", "-Z"]


def direction_coverage(m_cal: np.ndarray, min_frac=0.01, cos_lim=np.cos(np.radians(45))):
    """Dla każdego z 6 kierunków (±X, ±Y, ±Z): czy co najmniej min_frac próbek
    leży w stożku 45° wokół niego. Zwraca listę nazw kierunków BEZ pokrycia."""
    u = m_cal / np.linalg.norm(m_cal, axis=1, keepdims=True)
    missing = []
    for d, name in zip(DIRS, DIR_NAMES):
        if np.mean(u @ d > cos_lim) < min_frac:
            missing.append(name)
    return missing


def spread_pct(v: np.ndarray) -> float:
    """Rozrzut długości wektorów: std/mean w %."""
    r = np.linalg.norm(v, axis=1)
    return float(100 * r.std() / r.mean())


DEFAULT_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "data",
                                            "mag_calib.json"))


def save(path, c, W, R, **extra):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    data = {"offset_gs": list(map(float, c)), "W": np.asarray(W).tolist(), "field_gs": R}
    data.update(extra)
    with open(path, "w") as f:
        json.dump(data, f, indent=2)


def load(path=DEFAULT_PATH):
    with open(path) as f:
        d = json.load(f)
    return np.array(d["offset_gs"]), np.array(d["W"]), d
