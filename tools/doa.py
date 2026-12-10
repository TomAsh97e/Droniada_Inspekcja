"""Etap 7: kierunek dźwięku z 4 mikrofonów — SRP-PHAT na siatce kierunków.

Dla bloku próbek (n, 4):
  1. GCC-PHAT dla 6 par (pasmo 300–6000 Hz), korelacja z interpolacją ×UP,
  2. dla każdego kierunku z siatki (azymut 0..359°, elewacja 0..ELEV_MAX°)
     suma korelacji par w oczekiwanych opóźnieniach (SRP-PHAT),
  3. najlepszy kierunek = maksimum sumy.

Kierunek u = wektor jednostkowy od środka płyty do źródła (fala płaska).
Czas dotarcia do mikrofonu i: t_i = −(p_i · u)/c  (+ przesunięcie od negatora
dla M2, M4 z tools/array_cal.json). Opóźnienie pary (i, j) = t_j − t_i.

Azymut: 0° = PRZÓD (oś x), 90° = LEWO (oś y), rośnie przeciwnie do ruchu
wskazówek zegara patrząc z góry. Elewacja: kąt nad płaszczyzną płyty.
Płaski układ nie odróżnia źródła nad płytą od źródła pod nią (lustro) —
elewacja jest podawana jako wartość bezwzględna.
"""
import json
import os

import numpy as np

import array_geom as geom

CAL_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "array_cal.json")
PAIRS = [(i, j) for i in range(4) for j in range(i + 1, 4)]
BAND = (300.0, 6000.0)
UP = 16
AZ_STEP = 1.0
EL_STEP = 5.0
ELEV_MAX = 80.0


def load_inv(path=CAL_PATH):
    """Przesunięcie od negatora [próbki] z kalibracji (0, gdy brak pliku)."""
    try:
        with open(path) as f:
            return float(json.load(f)["inv_samples"])
    except (OSError, KeyError, ValueError):
        return 0.0


def az_el_to_u(az_deg, el_deg):
    az, el = np.radians(az_deg), np.radians(el_deg)
    return np.stack([np.cos(el) * np.cos(az), np.cos(el) * np.sin(az), np.sin(el)], axis=-1)


class Doa:
    def __init__(self, nfft=4096, inv=None, fs=geom.FS, mic_pos=geom.MIC_POS):
        self.nfft, self.fs = nfft, fs
        self.inv = load_inv() if inv is None else inv
        self.pos = mic_pos
        self.max_lag = int(np.ceil(geom.max_lag_samples())) + 2
        self.win = np.hanning(nfft)
        f = np.fft.rfftfreq(nfft, 1 / fs)
        self.band = (f >= BAND[0]) & (f <= BAND[1])
        az = np.arange(0, 360, AZ_STEP)
        el = np.arange(0, ELEV_MAX + 1e-9, EL_STEP)
        self.az, self.el = np.meshgrid(az, el)                  # (n_el, n_az)
        u = az_el_to_u(self.az, self.el)                        # (n_el, n_az, 3)
        # oczekiwane opóźnienia par [próbki] -> indeksy w tablicy korelacji
        self.idx = []
        for i, j in PAIRS:
            lag = (u @ (self.pos[i] - self.pos[j])) / geom.C_SOUND * fs
            lag = lag + self.inv * (geom.INVERTED[j] - geom.INVERTED[i])
            self.idx.append(np.rint((lag + self.max_lag) * UP).astype(int))

    def pair_cc(self, x):
        """Korelacje GCC-PHAT par: tablica (6, 2·max_lag·UP + 1), opóźnienia −max_lag..+max_lag."""
        X = np.fft.rfft((x - x.mean(axis=0)) * self.win[:, None], axis=0)
        L = self.max_lag * UP
        out = np.empty((len(PAIRS), 2 * L + 1))
        for k, (i, j) in enumerate(PAIRS):
            G = X[:, j] * np.conj(X[:, i])
            G = np.where(self.band, G / (np.abs(G) + 1e-20), 0)
            cc = np.fft.irfft(G, self.nfft * UP)
            out[k] = np.concatenate([cc[-L:], cc[:L + 1]])
        return out

    def estimate(self, x):
        """x: (nfft, 4) -> (azymut°, elewacja°, jakość 0..1, mapa SRP (n_el, n_az))."""
        cc = self.pair_cc(x[-self.nfft:])
        srp = sum(cc[k][self.idx[k]] for k in range(len(PAIRS)))
        e, a = np.unravel_index(np.argmax(srp), srp.shape)
        peak = cc.max(axis=1).mean()                            # średni szczyt korelacji par
        return float(self.az[e, a]), float(self.el[e, a]), float(srp[e, a] / len(PAIRS) / max(peak, 1e-12)), srp


def ang_diff(a, b):
    """Różnica kątów a − b w zakresie (−180, 180]."""
    d = (np.asarray(a) - np.asarray(b) + 180.0) % 360.0 - 180.0
    return d
