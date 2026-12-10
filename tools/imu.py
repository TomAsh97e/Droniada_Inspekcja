"""Odbiór danych MPU6050 (FRAME_TYPE_IMU) i kompasu QMC5883L (FRAME_TYPE_MAG) z STM32."""
import os
import re
import struct
import sys
import time

import numpy as np
import serial

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from frames import FrameParser  # noqa: E402

FRAME_TYPE_IMU = 0x10
FRAME_TYPE_MAG = 0x20
MAG_LSB_PER_GS = 3000.0         # QMC5883L, zakres ±8 Gs
MAG_FMT = "<I3hBB"              # t_us, mx, my, mz, status, rezerwa
MAG_OVL = 0x02
ACC_LSB_PER_G = 8192.0          # ±4 g
GYR_LSB_PER_DPS = 65.5          # ±500 °/s
IMU_FMT = "<I7h"                # t_us, ax, ay, az, temp, gx, gy, gz

# kolumny tablicy zwracanej przez ImuStream.read()
COLS = ["n", "t_s", "ax_g", "ay_g", "az_g", "temp_c", "gx_dps", "gy_dps", "gz_dps"]
N, T, AX, AY, AZ, TEMP, GX, GY, GZ = range(9)

# kolumny tablicy zwracanej przez ImuStream.read_mag()
MAG_COLS = ["n", "t_s", "mx_gs", "my_gs", "mz_gs", "status"]
MN, MT, MX, MY, MZ, MSTAT = range(6)


def default_port():
    if os.path.exists("/dev/mikrofony"):
        return "/dev/mikrofony"
    return "/dev/ttyACM0"


def parse_status(line: str) -> dict:
    """'t=1 ms who=0x68 i2c=[68] ...' -> słownik."""
    return dict(re.findall(r"(\w+)=(\[[^\]]*\]|\S+)", line))


def read_status(ser, timeout=3.0) -> dict:
    """Przełącza w tryb tekstowy i zwraca pierwszą pełną linię statusu."""
    ser.write(b"t")
    time.sleep(0.1)
    ser.reset_input_buffer()
    t_end = time.monotonic() + timeout
    buf = b""
    while time.monotonic() < t_end:
        buf += ser.read(ser.in_waiting or 1)
        while b"\n" in buf:
            line, buf = buf.split(b"\n", 1)
            text = line.decode(errors="replace").strip()
            if "who=" in text and text.startswith("t="):
                return parse_status(text)
    raise TimeoutError("brak linii statusu — czy wgrany jest firmware z etapu 1?")


class ImuStream:
    """Strumień próbek IMU; read() zwraca nowe próbki jako tablicę (k, 9)."""

    def __init__(self, port=None):
        self.ser = serial.Serial(port or default_port(), timeout=0.05)
        self.parser = FrameParser()
        self.last_n = None
        self.gaps = 0               # liczba zgubionych próbek (luki w numeracji)
        self.count = 0
        self._t_last_raw = None
        self._t_wraps = 0
        self.mag_rows = []
        self.mag_last_n = None
        self.mag_gaps = 0
        self.mag_count = 0
        self._mt_last_raw = None
        self._mt_wraps = 0

    def status(self) -> dict:
        return read_status(self.ser)

    def start(self):
        self.ser.write(b"t")
        time.sleep(0.2)
        self.ser.reset_input_buffer()
        self.ser.write(b"i")

    def stop(self):
        self.ser.write(b"t")

    def close(self):
        self.stop()
        self.ser.close()

    def read(self) -> np.ndarray:
        data = self.ser.read(self.ser.in_waiting or 1)
        rows = []
        for ftype, _flags, seq, payload in self.parser.feed(data):
            if ftype == FRAME_TYPE_MAG and len(payload) == 12:
                self._add_mag(seq, payload)
                continue
            if ftype != FRAME_TYPE_IMU or len(payload) != 18:
                continue
            t_us, ax, ay, az, tr, gx, gy, gz = struct.unpack(IMU_FMT, payload)
            # TIM2 32 bity przekręca się co ~71,6 min
            if self._t_last_raw is not None and t_us < self._t_last_raw:
                self._t_wraps += 1
            self._t_last_raw = t_us
            t_s = (t_us + self._t_wraps * 2**32) / 1e6
            if self.last_n is not None:
                self.gaps += (seq - self.last_n - 1) & 0xFFFFFFFF
            self.last_n = seq
            self.count += 1
            rows.append((seq, t_s,
                         ax / ACC_LSB_PER_G, ay / ACC_LSB_PER_G, az / ACC_LSB_PER_G,
                         tr / 340.0 + 36.53,
                         gx / GYR_LSB_PER_DPS, gy / GYR_LSB_PER_DPS, gz / GYR_LSB_PER_DPS))
        if not rows:
            return np.empty((0, 9))
        return np.array(rows, dtype=np.float64)

    def _add_mag(self, seq, payload):
        t_us, mx, my, mz, stat, _ = struct.unpack(MAG_FMT, payload)
        if self._mt_last_raw is not None and t_us < self._mt_last_raw:
            self._mt_wraps += 1
        self._mt_last_raw = t_us
        if self.mag_last_n is not None:
            self.mag_gaps += (seq - self.mag_last_n - 1) & 0xFFFFFFFF
        self.mag_last_n = seq
        self.mag_count += 1
        self.mag_rows.append((seq, (t_us + self._mt_wraps * 2**32) / 1e6,
                              mx / MAG_LSB_PER_GS, my / MAG_LSB_PER_GS, mz / MAG_LSB_PER_GS,
                              stat))

    def read_mag(self) -> np.ndarray:
        """Próbki kompasu zebrane przez read() od ostatniego wywołania, tablica (k, 6)."""
        rows, self.mag_rows = self.mag_rows, []
        if not rows:
            return np.empty((0, 6))
        return np.array(rows, dtype=np.float64)

    def collect(self, seconds, on_progress=None) -> np.ndarray:
        """Zbiera próbki przez zadany czas."""
        chunks = []
        t_end = time.monotonic() + seconds
        while time.monotonic() < t_end:
            d = self.read()
            if len(d):
                chunks.append(d)
                if on_progress:
                    on_progress(d)
        return np.vstack(chunks) if chunks else np.empty((0, 9))


DATA_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "data"))


def save_csv(arr: np.ndarray, name: str, cols=None) -> str:
    cols = cols or COLS
    os.makedirs(DATA_DIR, exist_ok=True)
    path = os.path.join(DATA_DIR, time.strftime(f"{name}_%Y%m%d_%H%M%S.csv"))
    np.savetxt(path, arr, delimiter=",", header=",".join(cols), comments="",
               fmt=["%d", "%.6f"] + ["%.5f"] * (len(cols) - 2))
    return path
