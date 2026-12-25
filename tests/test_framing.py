"""Unit tests for Nothing RFCOMM framing, CRC-16/ARC, and stream reassembly."""

from __future__ import annotations

import struct
import sys
import unittest
from pathlib import Path

# Allow running directly without installing the package first.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from nx.protocol.commands import (
    ComponentBattery,
    parse_ascii_payload,
    parse_battery_payload,
    parse_serial_info_payload,
)
from nx.protocol.framing import (
    DEFAULT_CTRL,
    HEADER_SIZE,
    SOF_BYTE,
    FrameBuilder,
    FrameParser,
    crc16_arc,
    crc16_modbus,
    encode_frame,
)


class TestCrc16Arc(unittest.TestCase):
    def test_standard_check_vector(self) -> None:
        self.assertEqual(crc16_arc(b"123456789"), 0xBB3D)

    def test_modbus_check_vector(self) -> None:
        self.assertEqual(crc16_modbus(b"123456789"), 0x4B37)

    def test_empty_input(self) -> None:
        self.assertEqual(crc16_arc(b""), 0x0000)

    def test_known_frame_header_crc_is_16bit(self) -> None:
        header = struct.pack("<BHHHB", SOF_BYTE, DEFAULT_CTRL, 0xC007, 0, 0)
        crc = crc16_arc(header)
        self.assertGreaterEqual(crc, 0)
        self.assertLessEqual(crc, 0xFFFF)


class TestFrameRoundTrip(unittest.TestCase):
    def test_empty_payload_round_trip(self) -> None:
        raw = encode_frame(cmd=0xC007, payload=b"", fsn=42)
        self.assertEqual(raw[0], SOF_BYTE)
        self.assertEqual(raw[1:3], b"\x60\x01")  # 0x0160 LE
        self.assertEqual(len(raw), HEADER_SIZE + 2)

        parser = FrameParser()
        frames = parser.feed(raw)
        self.assertEqual(len(frames), 1)
        frame = frames[0]
        self.assertEqual(frame.ctrl, DEFAULT_CTRL)
        self.assertEqual(frame.cmd, 0xC007)
        self.assertEqual(frame.fsn, 42)
        self.assertEqual(frame.payload, b"")
        self.assertEqual(frame.raw, raw)
        self.assertFalse(frame.is_response)
        self.assertEqual(frame.base_cmd, 0x4007)

    def test_payload_round_trip(self) -> None:
        payload = bytes((0x01, 0x04, 0x00))
        raw = encode_frame(cmd=0xF00F, payload=payload, fsn=7)
        parser = FrameParser()
        frames = parser.feed(raw)
        self.assertEqual(len(frames), 1)
        self.assertEqual(frames[0].cmd, 0xF00F)
        self.assertEqual(frames[0].fsn, 7)
        self.assertEqual(frames[0].payload, payload)

    def test_rolling_fsn_wraps_at_255(self) -> None:
        builder = FrameBuilder(start_fsn=254)
        parser = FrameParser()
        raw = b"".join(builder.build(0xC042) for _ in range(4))
        frames = parser.feed(raw)
        self.assertEqual([f.fsn for f in frames], [254, 255, 0, 1])

    def test_response_flag_and_base_cmd(self) -> None:
        raw = encode_frame(cmd=0x4007, payload=b"\x02\x02\x50\x03\xD0", fsn=1)
        frame = FrameParser().feed(raw)[0]
        self.assertTrue(frame.is_response)
        self.assertEqual(frame.base_cmd, 0x4007)


class TestStreamReassembly(unittest.TestCase):
    def test_byte_by_byte_fragmentation(self) -> None:
        raw = encode_frame(cmd=0x4042, payload=b"1.0.1.74", fsn=9)
        parser = FrameParser()
        collected = []
        for b in raw:
            collected.extend(parser.feed(bytes((b,))))
        self.assertEqual(len(collected), 1)
        self.assertEqual(collected[0].cmd, 0x4042)
        self.assertEqual(collected[0].payload, b"1.0.1.74")
        self.assertEqual(parser.buffered_bytes, 0)

    def test_concatenated_multiple_frames(self) -> None:
        f1 = encode_frame(cmd=0x4007, payload=b"\x02\x02\x50\x03\x64", fsn=1)
        f2 = encode_frame(cmd=0x4042, payload=b"1.0.2.10", fsn=2)
        f3 = encode_frame(cmd=0x700F, payload=b"\x01", fsn=3)
        frames = FrameParser().feed(f1 + f2 + f3)
        self.assertEqual([f.cmd for f in frames], [0x4007, 0x4042, 0x700F])
        self.assertEqual([f.fsn for f in frames], [1, 2, 3])

    def test_skips_leading_garbage_and_corrupt_crc(self) -> None:
        garbage = b"\x00\xFF\x12\x34"
        bad_crc = bytearray(encode_frame(cmd=0xC007, payload=b"\x01\x02", fsn=5))
        bad_crc[-1] ^= 0xFF  # Corrupt CRC
        good = encode_frame(cmd=0x4007, payload=b"\x01\x02\x64", fsn=6)

        frames = FrameParser().feed(garbage + bytes(bad_crc) + good)
        self.assertEqual(len(frames), 1)
        self.assertEqual(frames[0].cmd, 0x4007)
        self.assertEqual(frames[0].fsn, 6)
        self.assertEqual(frames[0].payload, b"\x01\x02\x64")

    def test_skips_corrupt_oversized_length_and_recovers(self) -> None:
        fake_header = struct.pack("<BHHHB", SOF_BYTE, DEFAULT_CTRL, 0xC007, 50000, 0)
        good = encode_frame(cmd=0x4007, payload=b"\x01\x03\x55", fsn=10)
        frames = FrameParser().feed(fake_header + good)
        self.assertEqual(len(frames), 1)
        self.assertEqual(frames[0].cmd, 0x4007)
        self.assertEqual(frames[0].fsn, 10)

    def test_embedded_sof_byte_in_payload(self) -> None:
        payload = bytes((SOF_BYTE, SOF_BYTE, 0x01, SOF_BYTE))
        raw = encode_frame(cmd=0x4010, payload=payload, fsn=11)
        frames = FrameParser().feed(raw)
        self.assertEqual(len(frames), 1)
        self.assertEqual(frames[0].payload, payload)


class TestCapturedEar3Frames(unittest.TestCase):
    """Regression tests using live RFCOMM captures from Nothing Ear (3) B173."""

    def test_captured_battery_rx(self) -> None:
        raw = bytes.fromhex("55 60 01 07 40 05 00 00 02 02 5F 03 5F 03 46")
        frames = FrameParser().feed(raw)
        self.assertEqual(len(frames), 1)
        frame = frames[0]
        self.assertEqual(frame.cmd, 0x4007)
        self.assertEqual(frame.fsn, 0)
        status = parse_battery_payload(frame.payload)
        self.assertEqual(status.left, ComponentBattery(level=95, charging=False))
        self.assertEqual(status.right, ComponentBattery(level=95, charging=False))
        self.assertIsNone(status.case)

    def test_captured_firmware_rx(self) -> None:
        raw = bytes.fromhex("55 60 01 42 40 08 00 00 31 2E 30 2E 31 2E 36 39 AB C0")
        frames = FrameParser().feed(raw)
        self.assertEqual(len(frames), 1)
        self.assertEqual(frames[0].cmd, 0x4042)
        self.assertEqual(parse_ascii_payload(frames[0].payload), "1.0.1.69")

    def test_captured_model_hw_rx(self) -> None:
        raw = bytes.fromhex("55 60 01 01 40 06 00 01 31 2E 30 2E 30 0A A8 56")
        frames = FrameParser().feed(raw)
        self.assertEqual(len(frames), 1)
        self.assertEqual(frames[0].cmd, 0x4001)
        self.assertEqual(frames[0].fsn, 1)
        self.assertEqual(parse_ascii_payload(frames[0].payload), "1.0.0")

    def test_captured_tx_arc_crc_still_accepted(self) -> None:
        raw = bytes.fromhex("55 60 01 07 C0 00 00 00 2D 14")
        frames = FrameParser().feed(raw)
        self.assertEqual(len(frames), 1)
        self.assertEqual(frames[0].cmd, 0xC007)

    def test_serial_csv_parser(self) -> None:
        csv_payload = b"0,1.0.1.69,B173,SH10252535001227,3C494AEEBE2C\n"
        serial, fw = parse_serial_info_payload(csv_payload)
        self.assertEqual(serial, "SH10252535001227")
        self.assertEqual(fw, "1.0.1.69")

    def test_all_captured_rx_frames_concatenated(self) -> None:
        stream = bytes.fromhex(
            "55 60 01 07 40 05 00 00 02 02 5F 03 5F 03 46 "
            "55 60 01 42 40 08 00 00 31 2E 30 2E 31 2E 36 39 AB C0 "
            "55 60 01 01 40 06 00 01 31 2E 30 2E 30 0A A8 56"
        )
        frames = FrameParser().feed(stream)
        self.assertEqual([f.cmd for f in frames], [0x4007, 0x4042, 0x4001])

    def test_battery_three_entry_with_case_and_charging_bitmask(self) -> None:
        # count=3, Left=88% discharging, Right=84% charging (0x80 | 84), Case=62% charging (0x80 | 62)
        payload = bytes((0x03, 0x02, 88, 0x03, 0x80 | 84, 0x04, 0x80 | 62))
        status = parse_battery_payload(payload)
        self.assertEqual(status.left, ComponentBattery(level=88, charging=False))
        self.assertEqual(status.right, ComponentBattery(level=84, charging=True))
        self.assertEqual(status.case, ComponentBattery(level=62, charging=True))

    def test_battery_three_entry_alternate_order_without_count_prefix(self) -> None:
        # Case=45% discharging, Right=90% discharging, Left=91% charging
        payload = bytes((0x04, 45, 0x03, 90, 0x02, 0x80 | 91))
        status = parse_battery_payload(payload)
        self.assertEqual(status.case, ComponentBattery(level=45, charging=False))
        self.assertEqual(status.right, ComponentBattery(level=90, charging=False))
        self.assertEqual(status.left, ComponentBattery(level=91, charging=True))

    def test_captured_live_three_entry_battery_payload(self) -> None:
        # Live Ear (3) capture: 03 02 5F 03 5A 04 37 -> L=95%, R=90%, Case=55%
        payload = bytes.fromhex("03 02 5F 03 5A 04 37")
        status = parse_battery_payload(payload)
        self.assertEqual(status.left, ComponentBattery(level=95, charging=False))
        self.assertEqual(status.right, ComponentBattery(level=90, charging=False))
        self.assertEqual(status.case, ComponentBattery(level=55, charging=False))


if __name__ == "__main__":
    unittest.main()
