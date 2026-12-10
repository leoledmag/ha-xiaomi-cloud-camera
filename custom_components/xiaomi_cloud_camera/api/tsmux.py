"""Muxer MPEG-TS mínimo, solo vídeo (H.264 o H.265 en Annex B), para el vídeo integrado.

Empieza en el primer fotograma clave que lleva sus parámetros (VPS/SPS/PPS) y repite PAT/PMT
antes de cada fotograma clave, para que Home Assistant (FFmpeg/PyAV) o go2rtc lo abran sin más.
"""

from __future__ import annotations

from .miss import CODEC_H264, CODEC_H265

_PID_PMT = 0x1000
_PID_VIDEO = 0x100
_STREAM_TYPES = {CODEC_H264: 0x1B, CODEC_H265: 0x24}
_PTS_OFFSET = 9000  # 100 ms entre PCR y PTS


def _crc_table() -> list[int]:
    table = []
    for i in range(256):
        c = i << 24
        for _ in range(8):
            c = ((c << 1) ^ 0x04C11DB7) if c & 0x80000000 else (c << 1)
        table.append(c & 0xFFFFFFFF)
    return table


_CRC = _crc_table()


def crc32_mpeg2(data: bytes) -> int:
    crc = 0xFFFFFFFF
    for b in data:
        crc = ((crc << 8) & 0xFFFFFFFF) ^ _CRC[((crc >> 24) ^ b) & 0xFF]
    return crc


def nal_types(codec: int, data: bytes) -> list[int]:
    """Tipos de las NAL de un fotograma Annex B."""
    out = []
    i = 0
    n = len(data)
    while True:
        i = data.find(b"\x00\x00\x01", i)
        if i < 0 or i + 3 >= n:
            return out
        h = data[i + 3]
        out.append((h >> 1) & 0x3F if codec == CODEC_H265 else h & 0x1F)
        i += 3


def is_keyframe(codec: int, data: bytes) -> bool:
    types = nal_types(codec, data)
    if codec == CODEC_H265:
        return any(16 <= t <= 21 for t in types)
    return 5 in types


def has_parameter_sets(codec: int, data: bytes) -> bool:
    types = set(nal_types(codec, data))
    if codec == CODEC_H265:
        return {32, 33, 34} <= types
    return {7, 8} <= types


def _pts_bytes(pts: int) -> bytes:
    pts &= (1 << 33) - 1
    return bytes(
        (
            0x21 | ((pts >> 29) & 0x0E),
            (pts >> 22) & 0xFF,
            0x01 | ((pts >> 14) & 0xFE),
            (pts >> 7) & 0xFF,
            0x01 | ((pts << 1) & 0xFE),
        )
    )


def _pcr_bytes(pcr: int) -> bytes:
    base = pcr & ((1 << 33) - 1)
    return bytes(
        (
            (base >> 25) & 0xFF,
            (base >> 17) & 0xFF,
            (base >> 9) & 0xFF,
            (base >> 1) & 0xFF,
            ((base & 1) << 7) | 0x7E,
            0,
        )
    )


class TsMuxer:
    """Convierte fotogramas de vídeo (Annex B + marca de tiempo en ms) en paquetes TS."""

    def __init__(self) -> None:
        self.codec: int | None = None
        self._cc: dict[int, int] = {}
        self._t0: int | None = None

    @property
    def started(self) -> bool:
        return self.codec is not None

    def _packet(self, pid: int, payload: bytes, start: bool, adaptation: bytes | None) -> bytes:
        cc = self._cc.get(pid, 0)
        self._cc[pid] = (cc + 1) & 0x0F
        head = bytes(
            (
                0x47,
                (0x40 if start else 0) | (pid >> 8),
                pid & 0xFF,
                (0x30 if adaptation else 0x10) | cc,
            )
        )
        if adaptation is not None:
            head += bytes((len(adaptation),)) + adaptation
        return head + payload

    def _section(self, pid: int, table: bytes) -> bytes:
        body = table + crc32_mpeg2(table).to_bytes(4, "big")
        payload = b"\x00" + body
        return self._packet(pid, payload + b"\xff" * (184 - len(payload)), True, None)

    def _tables(self) -> bytes:
        assert self.codec is not None
        pat = bytes((0x00, 0xB0, 13, 0x00, 0x01, 0xC1, 0x00, 0x00, 0x00, 0x01))
        pat += bytes((0xE0 | (_PID_PMT >> 8), _PID_PMT & 0xFF))
        stream = bytes(
            (_STREAM_TYPES[self.codec], 0xE0 | (_PID_VIDEO >> 8), _PID_VIDEO & 0xFF, 0xF0, 0)
        )
        pmt_body = (
            bytes((0x00, 0x01, 0xC1, 0x00, 0x00))
            + bytes((0xE0 | (_PID_VIDEO >> 8), _PID_VIDEO & 0xFF, 0xF0, 0x00))
            + stream
        )
        pmt = bytes((0x02, 0xB0, len(pmt_body) + 4)) + pmt_body
        return self._section(0, pat) + self._section(_PID_PMT, pmt)

    def write(self, codec: int, timestamp_ms: int, frame: bytes) -> bytes:
        """Devuelve los paquetes TS del fotograma (vacío mientras espera un fotograma clave)."""
        if codec not in _STREAM_TYPES:
            return b""
        key = is_keyframe(codec, frame)
        if self.codec is None:
            if not key or not has_parameter_sets(codec, frame):
                return b""
            self.codec = codec
            self._t0 = timestamp_ms
        elif codec != self.codec:
            return b""
        assert self._t0 is not None
        t = ((timestamp_ms - self._t0) * 90) & ((1 << 33) - 1)
        pts = t + _PTS_OFFSET

        out = bytearray(self._tables() if key else b"")
        pes = b"\x00\x00\x01\xe0\x00\x00\x80\x80\x05" + _pts_bytes(pts) + frame
        first = True
        pos = 0
        while pos < len(pes):
            adaptation: bytes | None = None
            if first:
                adaptation = bytes((0x50 if key else 0x10,)) + _pcr_bytes(t)
            room = 184 - (len(adaptation) + 1 if adaptation is not None else 0)
            chunk = pes[pos : pos + room]
            if len(chunk) < room:
                fill = room - len(chunk)
                if adaptation is None:
                    # Campo de adaptación de relleno: longitud 0 si sobra 1 byte.
                    adaptation = b"\x00" + b"\xff" * (fill - 2) if fill >= 2 else b""
                else:
                    adaptation += b"\xff" * fill
            out += self._packet(_PID_VIDEO, chunk, first, adaptation)
            pos += len(chunk)
            first = False
        return bytes(out)
