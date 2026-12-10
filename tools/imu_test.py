#!/usr/bin/env python3
"""Etap 1: testy MPU6050 z automatyczną oceną.

  python tools/imu_test.py scan               # skan I2C, WHO_AM_I, stan IMU
  python tools/imu_test.py rest -t 30         # spoczynek: grawitacja, bias, częstotliwość
  python tools/imu_test.py rotate -a z        # obrót o 90° wokół osi (z / x / y)
"""
import argparse
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import imu  # noqa: E402

FS_NOM = 200.0


def check(ok, text):
    print(f"  [{'OK ' if ok else 'ŹLE'}] {text}")
    return ok


def counters(st):
    return {k: int(st.get(k, "0")) for k in ("ovr", "drop", "i2c_err", "rec", "txq_drop")}


def no_data(s, n):
    """Brak próbek: pokaż status, żeby było widać dlaczego."""
    print(f"BŁĄD: za mało próbek ({n}). Status płytki:")
    try:
        st = s.status()
        print("  " + " ".join(f"{k}={v}" for k, v in st.items()))
    except TimeoutError as e:
        print("  ", e)
    s.ser.close()
    sys.exit(1)


def cmd_scan(args):
    s = imu.ImuStream(args.port)
    st = s.status()
    s.close()
    print("Status:", " ".join(f"{k}={v}" for k, v in st.items()))
    ok = True
    found = st.get("i2c", "[]").strip("[]").split(",")
    ok &= check("68" in found, f"skan I2C: {st.get('i2c')} (oczekiwane 68 na liście)")
    ok &= check(st.get("who") == "0x68", f"WHO_AM_I: {st.get('who')} (oczekiwane 0x68)")
    ok &= check(st.get("imu") == "ok", f"inicjalizacja IMU: {st.get('imu')}")
    print("WYNIK:", "ZALICZONY" if ok else "NIEZALICZONY")
    return ok


def cmd_rest(args):
    s = imu.ImuStream(args.port)
    c0 = counters(s.status())
    print(f"Płytka nieruchomo, płasko na stole. Zbieram {args.time:.0f} s...")
    s.start()
    d = s.collect(args.time)
    s.stop()
    if len(d) < 100:
        no_data(s, len(d))
    c1 = counters(s.status())
    gaps = s.gaps
    s.ser.close()
    if len(d) < 100:
        no_data(s, len(d))
    path = imu.save_csv(d, "imu_rest")

    dt = np.diff(d[:, imu.T])
    fs = 1.0 / dt.mean()
    acc = d[:, [imu.AX, imu.AY, imu.AZ]]
    gyr = d[:, [imu.GX, imu.GY, imu.GZ]]
    a_mean = acc.mean(axis=0)
    a_norm = np.linalg.norm(acc, axis=1)
    g_mean = gyr.mean(axis=0)
    g_std = gyr.std(axis=0)
    temp = d[:, imu.TEMP].mean()
    up = int(np.argmax(np.abs(a_mean)))
    delta = {k: c1[k] - c0[k] for k in c0}

    print(f"\nPróbek: {len(d)}, plik: {path}")
    print(f"Częstotliwość: {fs:.2f} Hz, odstęp {dt.mean()*1e3:.3f} ms, "
          f"rozrzut {dt.std()*1e6:.1f} us rms, max {dt.max()*1e3:.2f} ms")
    print(f"Akcelerometr [g]: x={a_mean[0]:+.4f} y={a_mean[1]:+.4f} z={a_mean[2]:+.4f}  "
          f"|a|={a_norm.mean():.4f}  szum {acc.std(axis=0).max()*1e3:.1f} mg rms")
    print(f"Żyroskop bias [°/s]: x={g_mean[0]:+.3f} y={g_mean[1]:+.3f} z={g_mean[2]:+.3f}  "
          f"szum x={g_std[0]:.3f} y={g_std[1]:.3f} z={g_std[2]:.3f}")
    print(f"Temperatura: {temp:.1f} °C")
    print(f"Liczniki błędów w czasie testu: {delta}\n")

    ok = True
    ok &= check(abs(fs - FS_NOM) <= 8, f"częstotliwość {fs:.1f} Hz w 192–208 Hz")
    ok &= check(dt.std() < 50e-6, f"rozrzut odstępów {dt.std()*1e6:.1f} us < 50 us")
    ok &= check(gaps == 0, f"zgubione próbki: {gaps}")
    ok &= check(all(v == 0 for v in delta.values()), "ovr/drop/i2c_err/rec/txq_drop = 0")
    ok &= check(abs(a_norm.mean() - 1.0) <= 0.05, f"|a| = {a_norm.mean():.3f} g (1,00 ± 0,05)")
    ok &= check(abs(a_mean[up]) >= 0.95,
                f"oś pionowa {'xyz'[up]}: {a_mean[up]:+.3f} g (|·| ≥ 0,95)")
    ok &= check(np.all(np.abs(g_mean) < 20), "bias żyroskopu < 20 °/s na każdej osi")
    ok &= check(np.all(g_std < 0.15), "szum żyroskopu < 0,15 °/s rms")
    ok &= check(15 <= temp <= 50, f"temperatura {temp:.1f} °C w 15–50 °C")
    print("WYNIK:", "ZALICZONY" if ok else "NIEZALICZONY")
    return ok


def cmd_rotate(args):
    ax_i = {"x": imu.GX, "y": imu.GY, "z": imu.GZ}[args.axis]
    s = imu.ImuStream(args.port)
    s.start()
    print("1) NIE RUSZAJ płytki — 3 s pomiaru biasu...")
    rest = s.collect(3.0)
    if len(rest) < 100:
        s.stop()
        no_data(s, len(rest))
    bias = rest[:, ax_i].mean()
    a0 = rest[:, [imu.AX, imu.AY, imu.AZ]].mean(axis=0)
    print(f"   bias osi {args.axis}: {bias:+.3f} °/s")
    print(f"2) TERAZ obróć płytkę o 90° wokół osi {args.axis.upper()} "
          f"i trzymaj nieruchomo (masz {args.time:.0f} s)...")

    angle = [0.0]
    last_print = [0.0]

    def prog(d):
        # całkowanie metodą trapezów, jak w podglądzie
        if not hasattr(prog, "prev"):
            prog.prev = d[0]
        prev = prog.prev
        for row in d:
            dt = row[imu.T] - prev[imu.T]
            angle[0] += 0.5 * ((row[ax_i] - bias) + (prev[ax_i] - bias)) * dt
            prev = row
        prog.prev = prev
        if row[imu.T] - last_print[0] > 0.5:
            last_print[0] = row[imu.T]
            print(f"   kąt: {angle[0]:+7.1f}°", end="\r")

    d = s.collect(args.time, prog)
    s.stop()
    if len(d) < 100:
        no_data(s, len(d))
    s.ser.close()
    print()
    tail = d[d[:, imu.T] > d[-1, imu.T] - 1.0]
    moving = np.abs(tail[:, ax_i] - bias).max()
    a1 = tail[:, [imu.AX, imu.AY, imu.AZ]].mean(axis=0)
    path = imu.save_csv(np.vstack([rest, d]), f"imu_rotate_{args.axis}")
    print(f"Plik: {path}")
    print(f"Akcelerometr przed [g]: {np.round(a0, 3)}  po: {np.round(a1, 3)}")
    print(f"Kąt z żyroskopu: {angle[0]:+.1f}°")
    ok = True
    ok &= check(moving < 2.0, f"na końcu nieruchomo (max {moving:.2f} °/s < 2)")
    ok &= check(87 <= abs(angle[0]) <= 93, f"|kąt| = {abs(angle[0]):.1f}° w 87–93°")
    print("WYNIK:", "ZALICZONY" if ok else "NIEZALICZONY")
    return ok


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-p", "--port", default=imu.default_port())
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("scan").set_defaults(func=cmd_scan)
    a = sub.add_parser("rest")
    a.add_argument("-t", "--time", type=float, default=30.0)
    a.set_defaults(func=cmd_rest)
    a = sub.add_parser("rotate")
    a.add_argument("-a", "--axis", choices=["x", "y", "z"], default="z")
    a.add_argument("-t", "--time", type=float, default=10.0)
    a.set_defaults(func=cmd_rotate)
    args = ap.parse_args()
    sys.exit(0 if args.func(args) else 2)


if __name__ == "__main__":
    main()
