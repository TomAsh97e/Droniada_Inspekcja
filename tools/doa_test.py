#!/usr/bin/env python3
"""Etap 7: test kierunku — źródło dźwięku kolejno z 8 kierunków.

  python tools/doa_test.py                    # 0, 45, ..., 315°, 3 s na kierunek
  python tools/doa_test.py --dirs 0,90,180,270 -t 4

Najpierw 2 s ciszy (pomiar tła). Potem dla każdego kierunku: postaw telefon
z białym szumem (albo mów/klaszcz) ok. 1–1,5 m od środka płyty, na wysokości
płyty, w zadanym kierunku: 0° = PRZÓD (strzałka), 90° = LEWO, 180° = TYŁ,
270° = PRAWO. Enter = pomiar. Kierunek = średnia kołowa z bloków 256 ms,
w których dźwięk jest ≥ 10 dB nad tłem.

Kryterium: |błąd| ≤ 15° dla każdego kierunku, średni |błąd| ≤ 10°.
"""
import argparse
import json
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import audio  # noqa: E402
import doa  # noqa: E402
from doa_view import band_level_db  # noqa: E402

NFFT = 4096
HOP = 2048
SNR_DB = 10.0
MAX_ERR = 15.0
MEAN_ERR = 10.0


def check(ok, text):
    print(f"  [{'OK ' if ok else 'ŹLE'}] {text}")
    return ok


def collect(s, seconds):
    s.read()                                     # wyrzuć zaległe dane
    while s.ser.in_waiting:
        s.read()
    lost0 = s.lost_samples
    x = s.collect(seconds)
    return x[:, :4].astype(np.float64) / audio.FULL_SCALE, s.lost_samples - lost0


def blocks(x):
    return [x[i:i + NFFT] for i in range(0, len(x) - NFFT + 1, HOP)]


def circ_mean(deg):
    r = np.radians(deg)
    return float(np.degrees(np.arctan2(np.sin(r).mean(), np.cos(r).mean())) % 360)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-p", "--port", default=audio.default_port())
    ap.add_argument("-t", "--time", type=float, default=3)
    ap.add_argument("--dirs", default="0,45,90,135,180,225,270,315")
    args = ap.parse_args()
    dirs = [float(v) for v in args.dirs.split(",")]

    est = doa.Doa(nfft=NFFT)
    ok = check(est.inv != 0.0, f"kalibracja negatora z tools/array_cal.json: {est.inv:+.3f} próbki")
    s = audio.AudioStream(args.port)
    s.start()
    s.collect(0.6)                               # rozruch mikrofonów (~256 ms zer)
    input("Cisza w pokoju, źródło wyłączone. Enter = pomiar tła (2 s)... ")
    xq, lost = collect(s, 2.0)
    floor = float(np.median([band_level_db(b) for b in blocks(xq)]))
    print(f"  tło: {floor:.1f} dBFS (pasmo {doa.BAND[0]:.0f}–{doa.BAND[1]:.0f} Hz), próg detekcji {floor + SNR_DB:.1f}")

    results = []
    for target in dirs:
        input(f"\nŹródło na {target:.0f}° ({doa_name(target)}), 1–1,5 m, na wysokości płyty. Enter = pomiar... ")
        x, lost = collect(s, args.time)
        est_az, used = [], 0
        for b in blocks(x):
            if band_level_db(b) >= floor + SNR_DB:
                az, el, q, _ = est.estimate(b)
                est_az.append((az, el, q))
                used += 1
        if used < 3:
            print(f"  za mało głośnych bloków ({used}, wymagane ≥ 3) — głośniej albo bliżej")
            results.append({"target": target, "az": None, "err": None, "blocks": used})
            ok = False
            continue
        a = np.array(est_az)
        az = circ_mean(a[:, 0])
        err = float(doa.ang_diff(az, target))
        spread = float(np.abs(doa.ang_diff(a[:, 0], az)).mean())
        print(f"  zmierzono {az:5.1f}°  błąd {err:+5.1f}°  (bloków {used}, rozrzut ±{spread:.1f}°, "
              f"elewacja {np.median(a[:, 1]):.0f}°, jakość {a[:, 2].mean():.2f}, zgubionych próbek {lost})")
        results.append({"target": target, "az": az, "err": err, "blocks": used, "spread": spread,
                        "el": float(np.median(a[:, 1])), "q": float(a[:, 2].mean()), "lost": int(lost)})
    s.close()

    print("\nPodsumowanie:")
    print("   cel    zmierzono   błąd")
    for r in results:
        if r["az"] is None:
            print(f"  {r['target']:4.0f}°   —          brak pomiaru")
        else:
            print(f"  {r['target']:4.0f}°   {r['az']:6.1f}°    {r['err']:+5.1f}°")
    errs = [abs(r["err"]) for r in results if r["err"] is not None]
    if errs:
        ok &= check(max(errs) <= MAX_ERR, f"największy |błąd| {max(errs):.1f}° (wymagane ≤ {MAX_ERR:.0f}°)")
        ok &= check(np.mean(errs) <= MEAN_ERR, f"średni |błąd| {np.mean(errs):.1f}° (wymagane ≤ {MEAN_ERR:.0f}°)")
    ok &= check(all(r.get("lost", 0) == 0 for r in results if r["az"] is not None), "bez zgubionych próbek")
    os.makedirs(audio.DATA_DIR, exist_ok=True)
    path = os.path.join(audio.DATA_DIR, time.strftime("doa_test_%Y%m%d_%H%M%S.json"))
    with open(path, "w") as f:
        json.dump({"inv": est.inv, "floor_db": floor, "results": results}, f, indent=2)
    print("Wyniki:", path)
    print("WYNIK:", "ZALICZONY" if ok else "NIEZALICZONY")


def doa_name(az):
    names = {0: "PRZÓD", 45: "przód-lewo", 90: "LEWO", 135: "tył-lewo", 180: "TYŁ",
             225: "tył-prawo", 270: "PRAWO", 315: "przód-prawo"}
    return names.get(int(round(az)) % 360, "")


if __name__ == "__main__":
    main()
