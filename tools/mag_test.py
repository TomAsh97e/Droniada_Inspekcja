#!/usr/bin/env python3
"""Etap 2: testy kompasu QMC5883L z modułu MicoAir M10 Ultra.

  python tools/mag_test.py scan              # skan I2C i rozpoznanie układu
  python tools/mag_test.py rest -t 20        # spoczynek: częstotliwość, szum, przepełnienia
  python tools/mag_test.py calib -t 90       # kalibracja hard/soft iron (obracaj we wszystkie strony)
  python tools/mag_test.py heading           # 4 kierunki świata vs kompas w telefonie
"""
import argparse
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import imu  # noqa: E402
import magcal  # noqa: E402

KNOWN = {"0D": "QMC5883L", "2C": "QMC5883P", "0E": "IST8310", "0C": "IST8308/IST8310",
         "1E": "HMC5883L", "68": "MPU6050"}
MAG_FS_NOM = 100.0


def check(ok, text):
    print(f"  [{'OK ' if ok else 'ŹLE'}] {text}")
    return ok


def counters(st):
    keys = ("ovr", "drop", "i2c_err", "rec", "txq_drop", "mag_ovl", "mag_dor", "mag_drop")
    return {k: int(st.get(k, "0")) for k in keys}


def cmd_scan(args):
    s = imu.ImuStream(args.port)
    st = s.status()
    s.close()
    found = [a for a in st.get("i2c", "[]").strip("[]").split(",") if a]
    print("Urządzenia na I2C1:")
    for a in found:
        print(f"  0x{a}  {KNOWN.get(a, '(nieznane)')}")
    print(f"Kompas: typ={st.get('mag')} adres={st.get('mag_addr')} ID={st.get('mag_id')} "
          f"init={st.get('mag_init')}")
    ok = True
    ok &= check("68" in found and st.get("imu") == "ok", "MPU6050 nadal działa (0x68, imu=ok)")
    ok &= check(len(found) == 2, f"dokładnie 2 urządzenia na magistrali (jest {len(found)})")
    ok &= check(st.get("mag") not in (None, "none", "unknown"),
                f"kompas rozpoznany po ID: {st.get('mag')}")
    if "mag_init" in st:
        ok &= check(st.get("mag_init") == "ok", f"inicjalizacja kompasu: {st.get('mag_init')}")
    print("WYNIK:", "ZALICZONY" if ok else "NIEZALICZONY")
    return ok


def collect_mag(s, seconds, progress=None):
    """Zbiera IMU i MAG; zwraca (imu, mag)."""
    imu_chunks, mag_chunks = [], []
    t_end = time.monotonic() + seconds
    t_prog = time.monotonic() + 2
    while time.monotonic() < t_end:
        d = s.read()
        if len(d):
            imu_chunks.append(d)
        m = s.read_mag()
        if len(m):
            mag_chunks.append(m)
        if progress and time.monotonic() >= t_prog and mag_chunks:
            t_prog += 2
            progress(np.vstack(mag_chunks), t_end - time.monotonic())
    i = np.vstack(imu_chunks) if imu_chunks else np.empty((0, 9))
    m = np.vstack(mag_chunks) if mag_chunks else np.empty((0, 6))
    return i, m


def cmd_rest(args):
    s = imu.ImuStream(args.port)
    c0 = counters(s.status())
    print(f"Moduł kompasu i GY-521 nieruchomo. Zbieram {args.time:.0f} s...")
    s.start()
    d, m = collect_mag(s, args.time)
    s.stop()
    c1 = counters(s.status())
    s.ser.close()
    if len(m) < 50 or len(d) < 100:
        print(f"BŁĄD: za mało próbek (IMU {len(d)}, kompas {len(m)}). Status: {c1}")
        sys.exit(1)
    path = imu.save_csv(m, "mag_rest", imu.MAG_COLS)
    delta = {k: c1[k] - c0[k] for k in c0}

    fs_imu = 1.0 / np.diff(d[:, imu.T]).mean()
    dt = np.diff(m[:, imu.MT])
    fs = 1.0 / dt.mean()
    B = m[:, [imu.MX, imu.MY, imu.MZ]]
    noise = B.std(axis=0) * 1000
    norm = np.linalg.norm(B, axis=1).mean()
    ovl = int(np.sum(m[:, imu.MSTAT].astype(int) & imu.MAG_OVL))

    print(f"\nPróbek kompasu: {len(m)}, plik: {path}")
    print(f"Częstotliwość kompasu: {fs:.2f} Hz (odstęp {dt.mean()*1e3:.2f} ms, "
          f"max {dt.max()*1e3:.1f} ms); IMU: {fs_imu:.2f} Hz")
    print(f"Pole [Gs]: x={B[:, 0].mean():+.4f} y={B[:, 1].mean():+.4f} z={B[:, 2].mean():+.4f}"
          f"  |B|={norm:.4f} (surowe, bez kalibracji)")
    print(f"Szum [mGs rms]: x={noise[0]:.2f} y={noise[1]:.2f} z={noise[2]:.2f}")
    print(f"Liczniki w czasie testu: {delta}\n")

    ok = True
    ok &= check(abs(fs - MAG_FS_NOM) <= 10, f"częstotliwość kompasu {fs:.1f} Hz w 90–110 Hz")
    ok &= check(s.mag_gaps == 0, f"zgubione próbki kompasu: {s.mag_gaps}")
    ok &= check(ovl == 0 and delta["mag_ovl"] == 0, "brak przepełnienia zakresu (OVL)")
    ok &= check(np.all(noise < 6), "szum < 6 mGs rms na każdej osi")
    ok &= check(abs(fs_imu - 200) <= 8 and s.gaps == 0,
                f"IMU bez zmian: {fs_imu:.1f} Hz, zgubione {s.gaps}")
    ok &= check(all(delta[k] == 0 for k in delta), "liczniki błędów bez przyrostu")
    print("WYNIK:", "ZALICZONY" if ok else "NIEZALICZONY")
    return ok


def plot_calib(raw, cal, c, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, axs = plt.subplots(2, 3, figsize=(13, 8.5))
    pairs = [(0, 1, "X", "Y"), (0, 2, "X", "Z"), (1, 2, "Y", "Z")]
    R = np.linalg.norm(cal, axis=1).mean()
    for j, (a, b, na, nb) in enumerate(pairs):
        ax = axs[0, j]
        ax.scatter(raw[:, a], raw[:, b], s=2, alpha=0.4)
        ax.plot(c[a], c[b], "r+", ms=14, mew=2)
        ax.set_title(f"surowe {na}{nb} (+ = środek)")
        ax = axs[1, j]
        ax.scatter(cal[:, a], cal[:, b], s=2, alpha=0.4, color="#2ca02c")
        ax.add_patch(plt.Circle((0, 0), R, fill=False, color="r", ls="--"))
        ax.set_title(f"po kalibracji {na}{nb} (okrąg = |B|)")
        for row in (0, 1):
            axs[row, j].set_aspect("equal")
            axs[row, j].grid(alpha=0.3)
            axs[row, j].set_xlabel(f"{na} [Gs]")
            axs[row, j].set_ylabel(f"{nb} [Gs]")
    fig.tight_layout()
    fig.savefig(path, dpi=110)


def cmd_calib(args):
    s = imu.ImuStream(args.port)
    s.start()
    print(f"Obracaj MODUŁ KOMPASU powoli we wszystkich kierunkach przez {args.time:.0f} s:")
    print("  ósemki w powietrzu, każda ściana do góry i w dół, obroty wokół każdej osi.")
    print("  Trzymaj go z dala od metalu, magnesów, laptopa i telefonu.\n")

    def progress(m, left):
        B = m[:, [imu.MX, imu.MY, imu.MZ]]
        u = B - (B.max(0) + B.min(0)) / 2       # przybliżony środek
        missing = magcal.direction_coverage(u)
        print(f"  zostało {left:4.0f} s, próbek {len(m):5d}, "
              f"brakuje kierunków: {' '.join(missing) if missing else 'żadnych'}     ",
              end="\r")

    _d, m = collect_mag(s, args.time, progress)
    s.close()
    print()
    if len(m) < 500:
        print(f"BŁĄD: za mało próbek kompasu: {len(m)}")
        sys.exit(1)
    raw = m[:, [imu.MX, imu.MY, imu.MZ]]
    path_csv = imu.save_csv(m, "mag_calib_raw", imu.MAG_COLS)
    try:
        c, W, R = magcal.fit_ellipsoid(raw)
    except (ValueError, np.linalg.LinAlgError) as e:
        print("BŁĄD dopasowania:", e)
        sys.exit(2)
    cal = magcal.apply(raw, c, W)
    missing = magcal.direction_coverage(cal)
    before = magcal.spread_pct(raw - c)
    after = magcal.spread_pct(cal)
    png = os.path.join(imu.DATA_DIR, time.strftime("mag_calib_%Y%m%d_%H%M%S.png"))
    plot_calib(raw, cal, c, png)

    print(f"Dane: {path_csv}\nWykres: {png}")
    print(f"Hard iron (środek) [Gs]: {np.round(c, 4)}")
    print("Soft iron W:\n", np.round(W, 4))
    print(f"|B| po kalibracji: {R:.4f} Gs")
    print(f"Rozrzut |B|: przed (tylko przesunięcie) {before:.1f} %, po {after:.2f} %")
    print(f"Pokrycie kierunków: {'pełne' if not missing else 'brak ' + ' '.join(missing)}\n")

    ok = True
    ok &= check(not missing, "pokryte wszystkie kierunki ±X ±Y ±Z")
    ok &= check(after <= 3.0, f"rozrzut |B| po kalibracji {after:.2f} % ≤ 3 %")
    ok &= check(0.25 <= R <= 0.70, f"|B| = {R:.3f} Gs w 0,25–0,70 Gs (pole Ziemi ~0,5 Gs)")
    if ok:
        magcal.save(magcal.DEFAULT_PATH, c, W, R, spread_pct=after,
                    created=time.strftime("%Y-%m-%d %H:%M:%S"), raw_csv=path_csv)
        print(f"Zapisano kalibrację: {magcal.DEFAULT_PATH}")
    print("WYNIK:", "ZALICZONY" if ok else "NIEZALICZONY")
    return ok


def mean_angle_deg(a):
    r = np.radians(a)
    return np.degrees(np.arctan2(np.sin(r).mean(), np.cos(r).mean())) % 360


def cmd_heading(args):
    try:
        c, W, calinfo = magcal.load()
    except FileNotFoundError:
        print("Brak kalibracji — najpierw: python tools/mag_test.py calib")
        sys.exit(1)
    s = imu.ImuStream(args.port)
    s.start()
    print("Test kierunków. Moduł kompasu PŁASKO (poziomo), z dala od metalu i telefonu.")
    print("Wybierz jedną krawędź modułu jako 'przód' i trzymaj się jej przez cały test.")
    print("Telefon ustaw na północ magnetyczną (w Polsce geograficzna różni się o ok. 6–7°).\n")
    raw_h = []
    for name in ("PÓŁNOC", "WSCHÓD", "POŁUDNIE", "ZACHÓD"):
        input(f"Ustaw przód modułu na {name} według telefonu, odsuń telefon i naciśnij Enter...")
        s.read()
        s.read_mag()
        _d, m = collect_mag(s, 2.0)
        b = magcal.apply(m[:, [imu.MX, imu.MY, imu.MZ]], c, W)
        h = mean_angle_deg(np.degrees(np.arctan2(b[:, 1], b[:, 0])))
        raw_h.append(h)
        print(f"   surowy kąt w płaszczyźnie XY: {h:6.1f}°  (pionowa składowa {b[:, 2].mean():+.3f} Gs)")
    s.close()

    raw_h = np.array(raw_h)
    steps = (np.diff(raw_h) + 180) % 360 - 180          # N->E, E->S, S->W
    sign = 1.0 if np.sum(steps) > 0 else -1.0           # obrót zgodnie z ruchem wskazówek zegara
    heading = (sign * (raw_h - raw_h[0])) % 360
    steps_ok = sign * steps
    print(f"\nZnak: {'+' if sign > 0 else '−'} (kąt w XY {'rośnie' if sign > 0 else 'maleje'} "
          f"przy obrocie w prawo)")
    print("Kurs względem północy z telefonu: "
          + "  ".join(f"{n}={h:5.1f}°" for n, h in zip("NESW", heading)))
    print("Kroki co 90°: " + "  ".join(f"{x:5.1f}°" for x in steps_ok))

    err = [abs(((h - e) + 180) % 360 - 180) for h, e in zip(heading, (0, 90, 180, 270))]
    ok = True
    ok &= check(all(abs(x - 90) <= 10 for x in steps_ok), "każdy krok 90 ± 10°")
    ok &= check(max(err) <= 10, f"maks. różnica względem telefonu {max(err):.1f}° ≤ 10°")
    if ok:
        calinfo.update({"heading_sign": sign, "heading_offset_deg": float(raw_h[0])})
        magcal.save(magcal.DEFAULT_PATH, c, W, calinfo["field_gs"],
                    **{k: v for k, v in calinfo.items()
                       if k not in ("offset_gs", "W", "field_gs")})
        print(f"Zapisano znak i przesunięcie kursu w {magcal.DEFAULT_PATH}")
    print("WYNIK:", "ZALICZONY" if ok else "NIEZALICZONY")
    return ok


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-p", "--port", default=imu.default_port())
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("scan").set_defaults(func=cmd_scan)
    a = sub.add_parser("rest")
    a.add_argument("-t", "--time", type=float, default=20.0)
    a.set_defaults(func=cmd_rest)
    a = sub.add_parser("calib")
    a.add_argument("-t", "--time", type=float, default=90.0)
    a.set_defaults(func=cmd_calib)
    sub.add_parser("heading").set_defaults(func=cmd_heading)
    args = ap.parse_args()
    sys.exit(0 if args.func(args) else 2)


if __name__ == "__main__":
    main()
