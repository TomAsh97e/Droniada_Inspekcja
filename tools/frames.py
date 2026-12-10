"""Parser ramek binarnych STM32 -> PC (protokół v0, opis w firmware/App/frame.h)."""
import binascii
import struct

SYNC = b"\xA5\x5A"
HDR_LEN = 10
CRC_LEN = 2
MAX_PAYLOAD = 16384          # ramki dłuższe uznajemy za śmieci

FRAME_TYPE_TEST = 0x01


def crc16_ccitt(data: bytes) -> int:
    """CRC-16/CCITT-FALSE (poly 0x1021, init 0xFFFF) — to samo co w frame.c."""
    return binascii.crc_hqx(data, 0xFFFF)


def build_frame(ftype: int, seq: int, payload: bytes, flags: int = 0) -> bytes:
    """Buduje ramkę jak firmware (do testów parsera)."""
    body = struct.pack("<BBHI", ftype, flags, len(payload), seq) + payload
    return SYNC + body + struct.pack("<H", crc16_ccitt(body))


class FrameParser:
    """Wyłuskuje poprawne ramki ze strumienia bajtów (z resynchronizacją)."""

    def __init__(self):
        self.buf = bytearray()
        self.crc_errors = 0         # błędy CRC po pierwszej poprawnej ramce
        self.skipped_bytes = 0      # bajty spoza ramek (np. tekst statusu)
        self.synced = False         # czy złapaliśmy już pierwszą poprawną ramkę

    def feed(self, data: bytes):
        """Dodaje dane; zwraca listę krotek (typ, flagi, seq, payload)."""
        self.buf += data
        out = []
        buf = self.buf
        pos = 0
        while True:
            i = buf.find(SYNC, pos)
            if i < 0:
                # zostaw ostatni bajt — może to być początek SYNC
                keep = 1 if buf.endswith(SYNC[:1]) else 0
                self.skipped_bytes += len(buf) - pos - keep
                pos = len(buf) - keep
                break
            self.skipped_bytes += i - pos
            if len(buf) - i < HDR_LEN:
                pos = i
                break
            ftype, flags, length, seq = struct.unpack_from("<BBHI", buf, i + 2)
            if length > MAX_PAYLOAD:
                self.skipped_bytes += 1
                pos = i + 1
                continue
            end = i + HDR_LEN + length + CRC_LEN
            if len(buf) < end:
                pos = i
                break
            (crc_rx,) = struct.unpack_from("<H", buf, end - CRC_LEN)
            if crc16_ccitt(bytes(buf[i + 2:end - CRC_LEN])) != crc_rx:
                if self.synced:              # przed synchronizacją to zwykle
                    self.crc_errors += 1     # urwana ramka sprzed startu testu
                self.skipped_bytes += 1
                pos = i + 1                      # szukaj następnego SYNC
                continue
            self.synced = True
            out.append((ftype, flags, seq, bytes(buf[i + HDR_LEN:end - CRC_LEN])))
            pos = end
        del buf[:pos]
        return out
