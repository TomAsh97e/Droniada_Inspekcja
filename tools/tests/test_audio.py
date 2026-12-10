#!/usr/bin/env python3
"""Test parsera ramek audio na danych syntetycznych (znak, przeplot, luki, zegar).

Uruchomienie:  .venv/bin/python tools/tests/test_audio.py
"""
import os
import struct
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import audio  # noqa: E402
from frames import build_frame  # noqa: E402


def frame(block, frames=256, slots=2):
    first = block * frames
    n = np.arange(first, first + frames)
    x = np.zeros((frames, slots), dtype=np.int32)
    x[:, 0] = (np.sin(2 * np.pi * 1000 * n / 16000) * (2 ** 23 - 1)).astype(np.int32)
    x[:, 1] = -n                                   # wartości ujemne: sprawdzenie znaku
    t_us = int(first / 16000 * 1e6) + 16000
    payload = struct.pack(audio.HDR_FMT, first, t_us & 0xFFFFFFFF, frames, slots, 24) + \
        x.astype("<i4").tobytes()
    return build_frame(audio.FRAME_TYPE_AUDIO, block, payload), x


class FakeSerial:
    def __init__(self, data):
        self.data = data
        self.in_waiting = len(data)

    def read(self, _n):
        d, self.data = self.data, b""
        self.in_waiting = 0
        return d


def main():
    blocks = [b for b in range(40) if b != 17]      # blok 17 „zgubiony”
    data, ref = b"", []
    for b in blocks:
        f, x = frame(b)
        data += f
        ref.append(x)
    s = audio.AudioStream(ser=FakeSerial(data))
    y = s.read()
    assert s.blocks == 39 and s.lost_blocks == 1 and s.lost_samples == 256, (s.blocks, s.lost_blocks)
    assert len(y) == 40 * 256, len(y)
    assert np.array_equal(y[:17 * 256], np.vstack(ref[:17])), "dane przed luką"
    assert np.all(y[17 * 256:18 * 256] == 0), "luka wypełniona zerami"
    assert np.array_equal(y[18 * 256:], np.vstack(ref[17:])), "dane po luce"
    assert y[1000, 1] == -1000, "znak"
    fs_mcu, _fs_pc, jit = s.fs_estimates()
    assert abs(fs_mcu - 16000) < 0.5 and jit < 2, (fs_mcu, jit)
    print(f"OK: {s.blocks} bloków, luka wykryta i wypełniona, Fs(MCU) = {fs_mcu:.3f} Hz")

    # etap 6: ramka 4-kanałowa (mikrofony 1..4), kolejność kanałów zachowana
    f4, x4 = frame(0, slots=4)
    x4[:, 2] = 3000 + np.arange(256)
    x4[:, 3] = -7
    payload = f4[10:-2]                             # nagłówek ramki 10 B, CRC 2 B
    hdr = payload[:audio.HDR_LEN]
    payload = hdr + x4.astype("<i4").tobytes()
    p = audio.parse_audio_payload(payload)
    assert p is not None and p[3].shape == (256, 4), "4 kanały"
    assert np.array_equal(p[3], x4), "kolejność kanałów"
    print("OK: ramka 4-kanałowa")


if __name__ == "__main__":
    main()


def test_gcc_phat():
    """GCC-PHAT odtwarza znane opóźnienie szumu (całkowite i ułamkowe)."""
    import mic_test
    rng = np.random.default_rng(3)
    n = 16000 * 4
    src = rng.normal(size=n + 64)
    for d in (0.0, 1.0, -2.0, 0.5):
        # opóźnienie ułamkowe przez przesunięcie fazy w dziedzinie częstotliwości
        S = np.fft.rfft(src)
        f = np.fft.rfftfreq(len(src))
        b = np.fft.irfft(S * np.exp(-2j * np.pi * f * d), len(src))[:n]
        a = src[:n] + rng.normal(0, 0.05, n)
        b = b + rng.normal(0, 0.05, n)
        lag, _ = mic_test.gcc_phat(a, b, active=np.arange(0, n - 4096, 2048))
        assert abs(lag - d) < 0.1, (d, lag)
    print("OK: GCC-PHAT odtwarza opóźnienia 0, +1, −2, +0,5 próbki (błąd < 0,1)")


if __name__ == "__main__":
    test_gcc_phat()
