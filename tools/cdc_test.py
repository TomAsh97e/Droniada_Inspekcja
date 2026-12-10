#!/usr/bin/env python3
"""Etap 0: test USB CDC z STM32H743.

  python tools/cdc_test.py status              # linie statusu (tryb tekstowy)
  python tools/cdc_test.py throughput -t 60    # test przepustowości (tryb binarny)
"""
import argparse
import glob
import os
import sys
import time

import numpy as np
import serial

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from frames import FRAME_TYPE_TEST, FrameParser  # noqa: E402

TEST_WORDS = 512                 # musi się zgadzać z app.c
MIN_KBPS = 400.0                 # kryterium zaliczenia (1,5 × docelowe 256 kB/s)
MAX_DRIFT_PPM = 500.0            # zegar MCU vs PC


def default_port():
    if os.path.exists("/dev/mikrofony"):
        return "/dev/mikrofony"
    ports = sorted(glob.glob("/dev/ttyACM*"))
    return ports[0] if ports else "/dev/ttyACM0"


def open_port(port):
    s = serial.Serial(port, timeout=0.1)     # prędkość nie ma znaczenia dla CDC
    s.reset_input_buffer()
    return s


def cmd_status(args):
    s = open_port(args.port)
    s.write(b"t")
    t_end = time.monotonic() + args.time
    while time.monotonic() < t_end:
        line = s.readline()
        if line:
            print(line.decode(errors="replace").rstrip())
    s.close()


def cmd_throughput(args):
    s = open_port(args.port)
    s.write(b"t")                 # zatrzymaj ewentualny stary strumień
    time.sleep(0.2)
    s.reset_input_buffer()
    s.write(b"b")                 # start strumienia ramek testowych

    parser = FrameParser()
    frames = 0
    payload_bytes = 0
    seq_gaps = 0
    counter_errors = 0
    wrong_len = 0
    last_seq = None
    next_counter = None
    first = None                  # (czas PC, czas MCU) pierwszej ramki
    last = None
    clock_pts = []                # (czas PC odbioru porcji, czas MCU ostatniej ramki w porcji)

    t0 = time.monotonic()
    t_report = t0 + 5
    t_end = t0 + args.time
    try:
        while True:
            now = time.monotonic()
            if now >= t_end:
                break
            # małe porcje (tyle, ile już czeka), żeby czas odbioru był bliski
            # czasowi wysłania ostatniej ramki z porcji
            data = s.read(s.in_waiting or 1)
            if not data:
                continue
            t_rx = time.monotonic()
            mcu_last = None
            for ftype, _flags, seq, payload in parser.feed(data):
                if ftype != FRAME_TYPE_TEST:
                    continue
                if len(payload) != TEST_WORDS * 4:
                    wrong_len += 1
                    continue
                w = np.frombuffer(payload, dtype="<u4")
                mcu_ms = int(w[0])
                cnt = w[1:]
                if last_seq is not None and seq != (last_seq + 1) & 0xFFFFFFFF:
                    seq_gaps += 1
                last_seq = seq
                if next_counter is not None and int(cnt[0]) != next_counter:
                    counter_errors += 1
                if np.any(np.diff(cnt.astype(np.int64)) != 1):
                    counter_errors += 1
                next_counter = (int(cnt[-1]) + 1) & 0xFFFFFFFF
                if first is None:
                    first = (t_rx, mcu_ms)
                    t_first = t_rx
                    payload_bytes = 0
                    frames = 0
                last = (t_rx, mcu_ms)
                mcu_last = mcu_ms
                frames += 1
                payload_bytes += len(payload) + 12
            if mcu_last is not None:
                clock_pts.append((t_rx, mcu_last))
            if now >= t_report and first is not None:
                el = last[0] - first[0]
                kbps = payload_bytes / el / 1000 if el > 0 else 0
                print(f"  {now - t0:5.1f} s  ramek {frames:7d}  {kbps:7.1f} kB/s  "
                      f"luki {seq_gaps}  CRC {parser.crc_errors}  licznik {counter_errors}")
                t_report += 5
    finally:
        s.write(b"t")             # wróć do trybu tekstowego
        s.close()

    if first is None or frames < 2:
        print("BŁĄD: nie odebrano żadnej poprawnej ramki. Czy firmware działa? "
              "Spróbuj: python tools/cdc_test.py status")
        sys.exit(1)

    el_pc = last[0] - t_first
    kbps = payload_bytes / el_pc / 1000

    # Dryf zegara: nachylenie prostej czas_MCU(czas_PC), dopasowanej do
    # wszystkich porcji (pojedyncze opóźnienia USB/systemu się uśredniają)
    pts = np.array(clock_pts, dtype=np.float64)
    pc_s = pts[:, 0] - pts[0, 0]
    mcu_s = (pts[:, 1] - pts[0, 1]) / 1000.0
    (slope, _off), cov = np.polyfit(pc_s, mcu_s, 1, cov=True)
    drift_ppm = (slope - 1.0) * 1e6
    drift_err_ppm = 3 * np.sqrt(cov[0, 0]) * 1e6       # ±3 sigma
    resid_ms = (mcu_s - np.polyval([slope, _off], pc_s)) * 1000

    print()
    print(f"Czas pomiaru:          {el_pc:.1f} s")
    print(f"Ramek:                 {frames}")
    print(f"Przepustowość:         {kbps:.1f} kB/s ({kbps * 8 / 1000:.2f} Mbit/s)")
    print(f"Luki w numeracji:      {seq_gaps}")
    print(f"Błędy CRC:             {parser.crc_errors}")
    print(f"Nieciągłości licznika: {counter_errors}")
    print(f"Zła długość ramki:     {wrong_len}")
    print(f"Zegar MCU vs PC:       {drift_ppm:+.1f} ± {drift_err_ppm:.1f} ppm "
          f"({len(pts)} punktów, rozrzut opóźnień {resid_ms.std():.2f} ms rms)")
    need_16k = 4 * 16000 * 4 / 1000
    need_48k = 4 * 48000 * 4 / 1000
    print(f"Zapas dla 4 kan. × 16 kHz × 32 bit ({need_16k:.0f} kB/s): {kbps / need_16k:.2f}×")
    print(f"Zapas dla 4 kan. × 48 kHz × 32 bit ({need_48k:.0f} kB/s): {kbps / need_48k:.2f}×")

    ok = (kbps >= MIN_KBPS and seq_gaps == 0 and parser.crc_errors == 0
          and counter_errors == 0 and wrong_len == 0 and abs(drift_ppm) <= MAX_DRIFT_PPM
          and el_pc >= 0.9 * args.time - 1)
    print("WYNIK:", "ZALICZONY" if ok else "NIEZALICZONY")
    sys.exit(0 if ok else 2)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-p", "--port", default=default_port())
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("status", help="wyświetl linie statusu")
    a.add_argument("-t", "--time", type=float, default=5.0)
    a.set_defaults(func=cmd_status)
    a = sub.add_parser("throughput", help="test przepustowości")
    a.add_argument("-t", "--time", type=float, default=60.0)
    a.set_defaults(func=cmd_throughput)
    args = ap.parse_args()
    print(f"Port: {args.port}")
    args.func(args)


if __name__ == "__main__":
    main()
