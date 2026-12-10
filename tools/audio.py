"""Etapy 4–6: odbiór ramek audio (FRAME_TYPE_AUDIO) z SAI1 A i B — mikrofony INMP441.

Ramka: u32 first_sample, u32 t_us (TIM2 przy końcu bloku), u16 frames, u8 slots,
u8 bits, potem frames × slots × int32 (przeplot kanałów).
Od etapu 6 slots = 4: kanał 0..3 = mikrofon 1..4
(A slot 0, A slot 1 przez negator WS, B slot 0, B slot 1 przez negator WS).
"""
import os
import struct
import time

import numpy as np
import serial

from frames import FrameParser
from imu import DATA_DIR, default_port, read_status

FRAME_TYPE_AUDIO = 0x30
FS_NOM = 16000.0
FULL_SCALE = float(2 ** 23)          # 24 bity ze znakiem
HDR_FMT = "<IIHBB"
HDR_LEN = struct.calcsize(HDR_FMT)   # 12


def parse_audio_payload(payload: bytes):
    """-> (first_sample, t_us, bits, tablica int32 (frames, slots)) albo None."""
    if len(payload) < HDR_LEN:
        return None
    first, t_us, frames, slots, bits = struct.unpack_from(HDR_FMT, payload)
    if slots == 0 or len(payload) != HDR_LEN + 4 * frames * slots:
        return None
    x = np.frombuffer(payload, dtype="<i4", offset=HDR_LEN).reshape(frames, slots)
    return first, t_us, bits, x


def dbfs(v):
    return 20 * np.log10(np.maximum(np.asarray(v, dtype=float), 1e-3) / FULL_SCALE)


class AudioStream:
    """read() zwraca nowe próbki (k, slots) int32; zgubione bloki wypełnia zerami."""

    def __init__(self, port=None, ser=None):
        self.ser = ser or serial.Serial(port or default_port(), timeout=0.05)
        self.parser = FrameParser()
        self.next_sample = None
        self.lost_blocks = 0
        self.lost_samples = 0
        self.blocks = 0
        self.bad_frames = 0
        self.clock = []            # (czas PC [s], numer próbki końca bloku, t_us MCU)
        self._t_last = None
        self._t_wraps = 0

    def status(self) -> dict:
        return read_status(self.ser)

    def start(self):
        self.ser.write(b"t")
        time.sleep(0.2)
        self.ser.reset_input_buffer()
        self.ser.write(b"a")

    def stop(self):
        self.ser.write(b"t")

    def close(self):
        self.stop()
        self.ser.close()

    def read(self) -> np.ndarray:
        data = self.ser.read(self.ser.in_waiting or 1)
        t_pc = time.monotonic()
        out = []
        for ftype, _flags, _seq, payload in self.parser.feed(data):
            if ftype != FRAME_TYPE_AUDIO:
                continue
            p = parse_audio_payload(payload)
            if p is None:
                self.bad_frames += 1
                continue
            first, t_us, _bits, x = p
            if self.next_sample is not None and first != self.next_sample:
                missing = (first - self.next_sample) & 0xFFFFFFFF
                if missing < 16000 * 60:            # luka: wstawiamy ciszę
                    self.lost_samples += missing
                    self.lost_blocks += max(1, missing // len(x))
                    out.append(np.zeros((missing, x.shape[1]), dtype=np.int32))
            self.next_sample = (first + len(x)) & 0xFFFFFFFF
            if self._t_last is not None and t_us < self._t_last:
                self._t_wraps += 1                  # TIM2 przekręca się co ~71,6 min
            self._t_last = t_us
            self.clock.append((t_pc, first + len(x), t_us + self._t_wraps * 2 ** 32))
            self.blocks += 1
            out.append(x)
        if not out:
            return np.empty((0, 0), dtype=np.int32)
        return np.vstack(out)

    def collect(self, seconds, on_progress=None) -> np.ndarray:
        chunks = []
        t_end = time.monotonic() + seconds
        while time.monotonic() < t_end:
            x = self.read()
            if len(x):
                chunks.append(x)
                if on_progress:
                    on_progress(x)
        return np.vstack(chunks) if chunks else np.empty((0, 2), dtype=np.int32)

    def fs_estimates(self):
        """Częstotliwość próbkowania względem zegara MCU (TIM2) i PC: (fs_mcu, fs_pc, jitter_us)."""
        if len(self.clock) < 10:
            return None
        c = np.array(self.clock, dtype=np.float64)
        n = c[:, 1] - c[0, 1]
        t_mcu = (c[:, 2] - c[0, 2]) / 1e6
        k_mcu, b_mcu = np.polyfit(t_mcu, n, 1)
        resid_us = (t_mcu - (n - b_mcu) / k_mcu) * 1e6
        t_pc = c[:, 0] - c[0, 0]
        k_pc = np.polyfit(t_pc, n, 1)[0] if t_pc[-1] > 1.0 else float("nan")
        return k_mcu, k_pc, float(np.abs(resid_us).max())


def save_wav(x: np.ndarray, name: str, fs=FS_NOM) -> str:
    import soundfile as sf
    os.makedirs(DATA_DIR, exist_ok=True)
    path = os.path.join(DATA_DIR, time.strftime(f"{name}_%Y%m%d_%H%M%S.wav"))
    sf.write(path, x.astype(np.float32) / FULL_SCALE, int(fs), subtype="PCM_24")
    return path
