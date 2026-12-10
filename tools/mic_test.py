#!/usr/bin/env python3
"""Etapy 4–6: testy mikrofonów INMP441 na SAI1 A i B.

  python tools/mic_test.py rest -t 10                 # cisza: zegar, ciągłość, poziom szumu
  python tools/mic_test.py tone -f 1000 -t 5          # ton z telefonu: częstotliwość i SNR
  python tools/mic_test.py record -t 10               # nagranie WAV do odsłuchu (data/)
  python tools/mic_test.py --mics 2 pair -t 8         # dwa mikrofony obok siebie: opóźnienie, czułość, spójność
  python tools/mic_test.py --mics 3 pair --ch 1,3     # para mikrofonów 1 i 3 (bloki A i B)

Kanały (ramka AUDIO, od etapu 6 zawsze 4): 0 = mik. 1 (SAI A slot 0, WS wprost),
1 = mik. 2 (A slot 1, WS przez negator), 2 = mik. 3 (B slot 0, WS wprost),
3 = mik. 4 (B slot 1, WS przez negator).
--mics N: kanały 0..N-1 muszą mieć sygnał, pozostałe same zera.
"""
import argparse
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import audio  # noqa: E402

STARTUP_S = 0.5           # INMP441 po starcie zegara podaje zera przez ~2^18 cykli SCK (256 ms)
KER_HZ = 49152000
MCKDIV = (12, 6)          # 6 przy MCK oversampling (×512), oba dają dokładnie 16 kHz
BLK_PER_S = audio.FS_NOM / 256


def check(ok, text):
    print(f"  [{'OK ' if ok else 'ŹLE'}] {text}")
    return ok


MIC_DESC = ("SAI A slot 0, WS wprost", "SAI A slot 1, WS przez negator",
            "SAI B slot 0, WS wprost", "SAI B slot 1, WS przez negator")
SKEW_MAX = 2              # słowa: różnica pozycji zapisu DMA bloku B względem A


def counters(st):
    keys = ("a_ovr", "sai_err", "a_drop", "txq_drop", "b_fserr")
    return {k: int(st.get(k, "0")) for k in keys if k in st or k != "b_fserr"}


def record(port, seconds, progress=True):
    s = audio.AudioStream(port)
    st0 = s.status()
    if st0.get("sai") is None:
        s.close()
        sys.exit("Brak pola 'sai' w statusie — czy wgrany jest firmware z etapu 4?")
    s.start()
    left = [seconds]

    def prog(x):
        if progress:
            print(f"\r  zbieram... {len(x):5d} próbek/blok, bloków {s.blocks}", end="")
    x = s.collect(seconds + STARTUP_S, prog)
    print()
    st1 = s.status()
    s.close()
    del left
    return s, st0, st1, x


def check_status(st0, st1):
    ok = True
    print("Status SAI:")
    ok &= check(st1.get("sai") == "ok", f"sai={st1.get('sai')} (start DMA)")
    ker = int(st1.get("sai_ker", 0))       # HAL liczy PLL z FRACN na float: kilka Hz różnicy
    ok &= check(abs(ker - KER_HZ) <= 100, f"zegar SAI1 = {ker} Hz (oczekiwane {KER_HZ} ± 100)")
    ok &= check(int(st1.get("mckdiv", 0)) in MCKDIV, f"MCKDIV = {st1.get('mckdiv')} (oczekiwane {MCKDIV})")
    c0, c1 = counters(st0), counters(st1)
    d = {k: c1[k] - c0[k] for k in c0}
    ok &= check(all(v == 0 for v in d.values()), f"przyrost liczników błędów: {d}")
    if "ab_skew_max" in st1:                # od etapu 6: blok B
        ok &= check(st1.get("sai_start") == "0x0", f"start DMA bloków A i B: {st1.get('sai_start')} (oczekiwane 0x0)")
        sk = int(st1["ab_skew_max"])
        ok &= check(sk <= SKEW_MAX, f"synchronizacja B z A: max |B − A| = {sk} słów "
                    f"(ostatnio {st1.get('ab_skew')}), wymagane ≤ {SKEW_MAX}")
    return ok


def check_stream(s, x):
    ok = True
    print("Strumień:")
    ok &= check(s.blocks > 0, f"odebrane bloki: {s.blocks}, złe ramki: {s.bad_frames}")
    ok &= check(s.lost_samples == 0, f"zgubione próbki: {s.lost_samples} ({s.lost_blocks} bloków)")
    est = s.fs_estimates()
    if est is None:
        return check(False, "za mało bloków do pomiaru zegara")
    fs_mcu, fs_pc, jit = est
    e_mcu = (fs_mcu / audio.FS_NOM - 1) * 1e6
    e_pc = (fs_pc / audio.FS_NOM - 1) * 1e6
    ok &= check(abs(e_mcu) <= 10, f"Fs wg zegara MCU (TIM2): {fs_mcu:.3f} Hz ({e_mcu:+.1f} ppm, wymagane ±10)")
    ok &= check(abs(e_pc) <= 500, f"Fs wg zegara PC: {fs_pc:.2f} Hz ({e_pc:+.0f} ppm, wymagane ±500)")
    ok &= check(jit < 200, f"opóźnienie przerwania DMA: max {jit:.0f} us (wymagane < 200)")
    return ok


def slot_stats(v):
    v = v.astype(np.float64)
    dc = v.mean()
    ac = v - dc
    return {"dc": dc, "rms": np.sqrt(np.mean(ac ** 2)), "peak": np.abs(v).max(),
            "zeros": np.mean(v == 0), "std": ac.std(),
            "lsb_zero": np.mean((v.astype(np.int64) & 0xFF) == 0)}


def check_slots(x, mics, live_range=(-95.0, -40.0)):
    ok = True
    print("Kanały:")
    for k in range(x.shape[1]):
        st = slot_stats(x[:, k])
        name = f"kanał {k} (mikrofon {k + 1}, {MIC_DESC[k] if k < len(MIC_DESC) else '?'})"
        info = (f"DC {st['dc'] / audio.FULL_SCALE * 100:+.3f} % FS, szum {audio.dbfs(st['rms']):6.1f} dBFS, "
                f"szczyt {audio.dbfs(st['peak']):6.1f} dBFS, zer {st['zeros'] * 100:.1f} %")
        if k < mics:
            ok &= check(st["std"] > 0 and st["zeros"] < 0.05, f"{name}: sygnał żywy — {info}")
            ok &= check(live_range[0] <= audio.dbfs(st["rms"]) <= live_range[1],
                        f"{name}: poziom szumu w [{live_range[0]:.0f}, {live_range[1]:.0f}] dBFS")
            ok &= check(st["peak"] < audio.FULL_SCALE - 1, f"{name}: brak przesterowania")
            if st["lsb_zero"] > 0.5:
                print(f"    uwaga: {st['lsb_zero'] * 100:.0f} % próbek ma młodszy bajt = 0 "
                      "(dane przesunięte o 8 bitów?)")
        else:
            ok &= check(st["peak"] == 0, f"{name}: brak mikrofonu -> same zera — {info}")
    return ok


def cmd_rest(args):
    print(f"Cisza przez {args.time} s — nie mów, nie stukaj w stół.")
    s, st0, st1, x = record(args.port, args.time)
    ok = check_status(st0, st1)
    ok &= check_stream(s, x)
    x = x[int(STARTUP_S * audio.FS_NOM):]
    if len(x) < audio.FS_NOM:
        print("Za mało próbek.")
        ok = False
    else:
        ok &= check_slots(x, args.mics)
        print("Nagranie:", audio.save_wav(x, "mic_rest"))
    print("WYNIK:", "ZALICZONY" if ok else "NIEZALICZONY")


def cmd_tone(args):
    print(f"Puść ton {args.freq:.0f} Hz z telefonu ok. 20–30 cm od mikrofonu.")
    input("Enter, gdy ton gra... ")
    s, st0, st1, x = record(args.port, args.time)
    ok = check_status(st0, st1) & check_stream(s, x)
    x = x[int(STARTUP_S * audio.FS_NOM):].astype(np.float64)
    nfft = 16384
    win = np.hanning(nfft)
    print(f"Widmo (FFT {nfft}, rozdzielczość {audio.FS_NOM / nfft:.2f} Hz):")
    for k in range(min(args.mics, x.shape[1])):
        v = x[:, k] - x[:, k].mean()
        segs = [v[i:i + nfft] * win for i in range(0, len(v) - nfft, nfft // 2)]
        if not segs:
            ok &= check(False, "za krótkie nagranie")
            continue
        P = np.mean([np.abs(np.fft.rfft(sg)) ** 2 for sg in segs], axis=0)
        f = np.fft.rfftfreq(nfft, 1 / audio.FS_NOM)
        band = (f > 100) & (f < 7500)
        i = np.argmax(np.where(band, P, 0))
        # interpolacja paraboliczna szczytu
        a, b, c = np.log(P[i - 1:i + 2] + 1e-30)
        fpk = f[i] + 0.5 * (a - c) / (a - 2 * b + c) * (f[1] - f[0])
        noise = np.median(P[band])
        snr = 10 * np.log10(P[i] / noise)
        lvl = audio.dbfs(np.sqrt(2) * v.std())
        name = f"mikrofon {k + 1}"
        ok &= check(abs(fpk - args.freq) <= 5, f"{name}: szczyt {fpk:.1f} Hz (oczekiwane {args.freq:.0f} ± 5)")
        ok &= check(snr >= 30, f"{name}: ton {snr:.1f} dB nad medianą widma (wymagane ≥ 30)")
        ok &= check(-50 <= lvl and np.abs(x[:, k]).max() < audio.FULL_SCALE - 1,
                    f"{name}: poziom {lvl:.1f} dBFS (wymagane ≥ −50), bez przesterowania")
    print("Nagranie:", audio.save_wav(x, "mic_tone"))
    print("WYNIK:", "ZALICZONY" if ok else "NIEZALICZONY")


def gcc_phat(a, b, nfft=4096, max_lag=16, up=16, active=None):
    """Opóźnienie b względem a [próbki] metodą GCC-PHAT (suma po aktywnych segmentach)."""
    win = np.hanning(nfft)
    acc = np.zeros(nfft // 2 + 1, dtype=complex)
    for i in active:
        A = np.fft.rfft(a[i:i + nfft] * win)
        B = np.fft.rfft(b[i:i + nfft] * win)
        X = B * np.conj(A)
        acc += X / (np.abs(X) + 1e-20)
    cc = np.fft.irfft(acc, nfft * up)                    # interpolacja przez dopełnienie zerami
    cc = np.concatenate([cc[-max_lag * up:], cc[:max_lag * up + 1]])
    k = np.argmax(cc)
    return (k - max_lag * up) / up, cc[k] / len(active)


def cmd_pair(args):
    from scipy import signal
    try:
        m1, m2 = (int(v) for v in args.ch.split(","))
    except ValueError:
        sys.exit("--ch: dwa numery mikrofonów, np. 1,3")
    if not (1 <= m1 <= args.mics and 1 <= m2 <= args.mics and m1 != m2):
        sys.exit(f"--ch {args.ch}: oba mikrofony muszą być w zakresie 1..--mics ({args.mics})")
    print(f"Para: mikrofon {m1} ({MIC_DESC[m1 - 1]}) i mikrofon {m2} ({MIC_DESC[m2 - 1]}).")
    print("Mikrofony obok siebie (≤ 2 cm), oba otworem w tę samą stronę.")
    print(f"Przez {args.time:.0f} s mów, syk 'sss', klaskaj albo puść szum z telefonu ok. 30 cm przed nimi.")
    input("Enter = start... ")
    s, st0, st1, x = record(args.port, args.time)
    ok = check_status(st0, st1) & check_stream(s, x)
    x = x[int(STARTUP_S * audio.FS_NOM):].astype(np.float64)
    a, b = x[:, m1 - 1] - x[:, m1 - 1].mean(), x[:, m2 - 1] - x[:, m2 - 1].mean()
    sos = signal.butter(4, [200, 6000], btype="band", fs=audio.FS_NOM, output="sos")
    af, bf = signal.sosfiltfilt(sos, a), signal.sosfiltfilt(sos, b)
    nfft = 4096
    starts = np.arange(0, len(a) - nfft, nfft // 2)
    if len(starts) == 0:
        sys.exit("Za krótkie nagranie.")
    e = np.array([af[i:i + nfft].std() + bf[i:i + nfft].std() for i in starts])
    active = starts[e > 3 * np.percentile(e, 10)]        # segmenty ≥ ~10 dB nad ciszą
    print(f"Para mikrofonów ({len(active)} aktywnych segmentów po {nfft / audio.FS_NOM * 1000:.0f} ms):")
    ok &= check(len(active) >= 5, f"wystarczająco dźwięku: {len(active)} segmentów (wymagane ≥ 5)")
    if len(active) < 5:
        print("WYNIK: NIEZALICZONY")
        return
    lag, peak = gcc_phat(af, bf, nfft, active=active)
    idx = np.concatenate([np.arange(i, i + nfft) for i in active])
    lvl = 20 * np.log10(bf[idx].std() / af[idx].std())
    f, C = signal.coherence(a[idx], b[idx], fs=audio.FS_NOM, nperseg=1024)
    coh = C[(f >= 300) & (f <= 4000)].mean()
    pol = np.dot(af[idx], bf[idx]) / (np.linalg.norm(af[idx]) * np.linalg.norm(bf[idx]))
    ok &= check(abs(lag) <= 1.0, f"opóźnienie mik. {m2} względem mik. {m1}: {lag:+.2f} próbki "
                f"({lag / audio.FS_NOM * 1e6:+.0f} us), wymagane ±1 (2 cm = 58 us)")
    ok &= check(abs(lvl) <= 3.0, f"różnica czułości: {lvl:+.2f} dB (wymagane ±3)")
    ok &= check(coh >= 0.9, f"spójność 300–4000 Hz: {coh:.3f} (wymagane ≥ 0,9)")
    ok &= check(pol > 0.5, f"zgodna polaryzacja: korelacja {pol:+.3f} (wymagane > 0,5)")
    print(f"  (szczyt GCC-PHAT {peak:.2f})")
    print("Nagranie:", audio.save_wav(x, "mic_pair"))
    print("WYNIK:", "ZALICZONY" if ok else "NIEZALICZONY")


def cmd_record(args):
    s, _st0, _st1, x = record(args.port, args.time)
    x = x[int(STARTUP_S * audio.FS_NOM):]
    print(f"Bloków {s.blocks}, zgubionych próbek {s.lost_samples}")
    print("Nagranie:", audio.save_wav(x, "mic_rec"))
    print("Odsłuch: aplay <plik>  (albo dowolny odtwarzacz)")


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-p", "--port", default=audio.default_port())
    ap.add_argument("--mics", type=int, default=1, choices=(1, 2, 3, 4),
                    help="ile mikrofonów podłączonych (kanały 0..N-1)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("rest")
    a.add_argument("-t", "--time", type=float, default=10)
    a.set_defaults(func=cmd_rest)
    a = sub.add_parser("tone")
    a.add_argument("-f", "--freq", type=float, default=1000)
    a.add_argument("-t", "--time", type=float, default=5)
    a.set_defaults(func=cmd_tone)
    a = sub.add_parser("pair")
    a.add_argument("-t", "--time", type=float, default=8)
    a.add_argument("--ch", default="1,2", help="numery dwóch mikrofonów, np. 1,3")
    a.set_defaults(func=cmd_pair)
    a = sub.add_parser("record")
    a.add_argument("-t", "--time", type=float, default=10)
    a.set_defaults(func=cmd_record)
    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
