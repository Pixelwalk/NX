"""Binary frame encoder and streaming parser for the Nothing RFCOMM protocol.

Wire format::

    [SOF:1 = 0x55][ctrl:2 LE][cmd:2 LE][len:2 LE][FSN:1][payload:len][CRC16:2 LE]

* ``ctrl`` defaults to ``0x0160`` (wire bytes ``60 01``).
* ``len`` is the byte length of ``payload`` only.
* ``FSN`` is a rolling 1-byte frame sequence number (0..255).
* ``CRC16`` is CRC-16/MODBUS (reflected polynomial ``0xA001``, init ``0xFFFF``)
  computed over the 8-byte header and payload, encoded little-endian.
  :class:`FrameParser` also accepts CRC-16/ARC (init ``0x0000``) for
  compatibility across older captures and synthetic tests.
"""

from __future__ import annotations

import struct
import threading
from dataclasses import dataclass

SOF_BYTE = 0x55
DEFAULT_CTRL = 0x0160

_HEADER_STRUCT = struct.Struct("<BHHHB")  # SOF, ctrl, cmd, len, fsn
_CRC_STRUCT = struct.Struct("<H")
HEADER_SIZE = _HEADER_STRUCT.size  # 8 bytes
CRC_SIZE = _CRC_STRUCT.size  # 2 bytes
MIN_FRAME_SIZE = HEADER_SIZE + CRC_SIZE  # 10 bytes
MAX_PAYLOAD_SIZE = 1024  # Sanity ceiling to discard corrupt length headers


def _crc16_reflected(data: bytes | bytearray | memoryview, init: int) -> int:
    crc = init & 0xFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            if crc & 0x0001:
                crc = (crc >> 1) ^ 0xA001
            else:
                crc >>= 1
    return crc & 0xFFFF


def crc16_arc(data: bytes | bytearray | memoryview) -> int:
    """Compute CRC-16/ARC (reflected poly ``0xA001``, init ``0x0000``)."""
    return _crc16_reflected(data, 0x0000)


def crc16_modbus(data: bytes | bytearray | memoryview) -> int:
    """Compute CRC-16/MODBUS (reflected poly ``0xA001``, init ``0xFFFF``)."""
    return _crc16_reflected(data, 0xFFFF)


@dataclass(frozen=True, slots=True)
class Frame:
    """A single decoded Nothing RFCOMM protocol frame."""

    ctrl: int
    cmd: int
    fsn: int
    payload: bytes = b""
    raw: bytes = b""

    @property
    def is_response(self) -> bool:
        """Return True when bit 15 is cleared (response or ACK frame)."""
        return (self.cmd & 0x8000) == 0

    @property
    def base_cmd(self) -> int:
        """Return command ID with the direction/request bit masked off."""
        return self.cmd & 0x7FFF

    def to_hex(self) -> str:
        """Format the raw frame (or encoded bytes) as uppercase spaced hex."""
        data = self.raw if self.raw else encode_frame(self.cmd, self.payload, self.fsn, self.ctrl)
        return data.hex(" ").upper()


def encode_frame(
    cmd: int,
    payload: bytes = b"",
    fsn: int = 0,
    ctrl: int = DEFAULT_CTRL,
) -> bytes:
    """Encode a single Nothing RFCOMM protocol frame."""
    if not (0 <= cmd <= 0xFFFF):
        raise ValueError(f"cmd out of range: {cmd:#x}")
    if not (0 <= ctrl <= 0xFFFF):
        raise ValueError(f"ctrl out of range: {ctrl:#x}")
    if not (0 <= fsn <= 0xFF):
        raise ValueError(f"fsn out of range: {fsn}")
    if len(payload) > 0xFFFF:
        raise ValueError(f"payload too large: {len(payload)} bytes")

    header = _HEADER_STRUCT.pack(SOF_BYTE, ctrl, cmd, len(payload), fsn & 0xFF)
    body = header + payload
    # Nothing Ear (3) B173 hardware uses CRC-16/MODBUS (init=0xFFFF, poly=0xA001, LE).
    crc = crc16_modbus(body)
    return body + _CRC_STRUCT.pack(crc)


class FrameBuilder:
    """Stateful, thread-safe frame encoder maintaining a rolling FSN counter."""

    def __init__(self, ctrl: int = DEFAULT_CTRL, start_fsn: int = 0) -> None:
        self._ctrl = ctrl
        self._fsn = start_fsn & 0xFF
        self._lock = threading.Lock()

    @property
    def current_fsn(self) -> int:
        """Return the last-issued sequence number (or initial value)."""
        with self._lock:
            return self._fsn

    def next_fsn(self) -> int:
        """Return the next rolling 1-byte FSN (0..255)."""
        with self._lock:
            fsn = self._fsn
            self._fsn = (self._fsn + 1) & 0xFF
            return fsn

    def build(self, cmd: int, payload: bytes = b"", ctrl: int | None = None) -> bytes:
        """Build an encoded frame using the next rolling FSN."""
        fsn = self.next_fsn()
        return encode_frame(cmd, payload=payload, fsn=fsn, ctrl=self._ctrl if ctrl is None else ctrl)


class FrameParser:
    """Streaming RFCOMM frame parser with reassembly and resynchronization.

    Handles partial chunks, concatenated frames, leading garbage bytes,
    corrupt length headers, and CRC mismatches. Invalid frames are silently
    skipped so stream parsing recovers cleanly.
    """

    def __init__(self, max_payload_size: int = MAX_PAYLOAD_SIZE) -> None:
        self._buffer = bytearray()
        self._max_payload_size = max_payload_size

    @property
    def buffered_bytes(self) -> int:
        """Number of incomplete bytes currently held in the buffer."""
        return len(self._buffer)

    def reset(self) -> None:
        """Discard any buffered partial data."""
        self._buffer.clear()

    def feed(self, chunk: bytes | bytearray) -> list[Frame]:
        """Append incoming bytes and return all complete, valid frames."""
        if chunk:
            self._buffer.extend(chunk)

        frames: list[Frame] = []
        buf = self._buffer

        while True:
            # 1. Resynchronize to SOF byte.
            sof_idx = buf.find(SOF_BYTE)
            if sof_idx == -1:
                buf.clear()
                break
            if sof_idx > 0:
                del buf[:sof_idx]

            # 2. Wait until we have at least the full header.
            if len(buf) < HEADER_SIZE:
                break

            _, ctrl, cmd, length, fsn = _HEADER_STRUCT.unpack_from(buf, 0)

            # 3. Reject implausible payload lengths by skipping this SOF byte.
            if length > self._max_payload_size:
                del buf[:1]
                continue

            total_len = HEADER_SIZE + length + CRC_SIZE

            # 4. Wait until the full frame + CRC has arrived.
            if len(buf) < total_len:
                break

            # 5. Validate CRC-16 over header + payload (MODBUS init=0xFFFF primary,
            #    ARC init=0x0000 accepted as fallback for compatibility).
            body_end = HEADER_SIZE + length
            body = bytes(buf[:body_end])
            (actual_crc,) = _CRC_STRUCT.unpack_from(buf, body_end)

            if actual_crc != crc16_modbus(body) and actual_crc != crc16_arc(body):
                # Corrupt frame: advance past SOF and keep searching.
                del buf[:1]
                continue

            raw = bytes(buf[:total_len])
            payload = bytes(buf[HEADER_SIZE:body_end])
            del buf[:total_len]
            frames.append(Frame(ctrl=ctrl, cmd=cmd, fsn=fsn, payload=payload, raw=raw))

        return frames
