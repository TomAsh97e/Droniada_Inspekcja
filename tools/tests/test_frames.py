#!/usr/bin/env python3
"""Test zgodności frame.c (C, uruchomione na PC) z parserem tools/frames.py.

Uruchomienie:  .venv/bin/python tools/tests/test_frames.py
"""
import os
import random
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from frames import FrameParser, build_frame, crc16_ccitt  # noqa: E402

APP = os.path.join(ROOT, "firmware", "App")
BUILD = os.path.join(HERE, "build")


def main():
    assert crc16_ccitt(b"123456789") == 0x29B1, "CRC w Pythonie"

    os.makedirs(BUILD, exist_ok=True)
    exe = os.path.join(BUILD, "frame_host")
    subprocess.run(["gcc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-I", APP,
                    os.path.join(HERE, "frame_host.c"), os.path.join(APP, "frame.c"),
                    "-o", exe], check=True)
    stream = subprocess.run([exe], check=True, capture_output=True).stdout

    # 1. Ramki z C, podane w losowych kawałkach, ze śmieciami na początku
    random.seed(1)
    data = b"t=123 ms rev=0x2003\r\n" + b"\xA5\x5A\x01" + stream
    p = FrameParser()
    got = []
    i = 0
    while i < len(data):
        n = random.randint(1, 3000)
        got += p.feed(data[i:i + n])
        i += n
    assert [g[2] for g in got] == list(range(100)), "numery ramek"
    for _t, _f, seq, payload in got:
        exp = bytes(((seq + k) & 0xFF) for k in range((seq * 37) % 2049))
        assert payload == exp, f"dane ramki {seq}"
    assert p.crc_errors == 0

    # 2. Uszkodzony bajt -> 1 błąd CRC, następna ramka nadal odebrana
    f1 = build_frame(1, 7, b"abc" * 10)
    f2 = build_frame(1, 8, b"xyz" * 10)
    p = FrameParser()
    p.feed(build_frame(1, 6, b"ok"))
    bad = bytearray(f1)
    bad[15] ^= 0x01
    got = p.feed(bytes(bad) + f2)
    assert [g[2] for g in got] == [8] and p.crc_errors == 1, (got, p.crc_errors)

    # 3. Ramka zbudowana w Pythonie == ramka z C (pierwsza ramka, len=0)
    assert build_frame(1, 0, b"") == stream[:12]

    print("OK: frame.c i frames.py są zgodne (100 ramek, CRC, resynchronizacja)")


if __name__ == "__main__":
    main()
