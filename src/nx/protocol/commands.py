"""Nothing RFCOMM command IDs, enums, and payload builders/parsers.

Command ID convention (little-endian 16-bit on the wire):
* ``0xC0xx`` — Read / GET request (response arrives as ``0x40xx``)
* ``0xF0xx`` — Write / SET command (ACK arrives as ``0x70xx``)
* ``0xE0xx`` — Unsolicited push notification from the device

Opcodes that could not be independently verified against a live Nothing Ear (3)
(``B173``) capture or public ``FormalSnake/nothingctl`` / ``SoaOaoS/something-x``
source listing are explicitly marked with ``TODO(verify-ear3)`` comments.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from enum import IntEnum


class CommandId(IntEnum):
    """Known and provisional Nothing RFCOMM command identifiers."""

    # Device info / identification
    READ_MODEL_INFO = 0xC001  # Verified on Ear (3) FW 1.0.1.69 -> 0x4001 ("1.0.0\n")
    READ_SERIAL = 0xC006  # Verified on Ear (3) FW 1.0.1.69 -> 0x4006 (CSV info payload)
    READ_FIRMWARE = 0xC042  # Verified on Ear (3) FW 1.0.1.69 -> 0x4042 ("1.0.1.69")

    # Battery
    READ_BATTERY = 0xC007  # Verified on Ear (3) FW 1.0.1.69 -> 0x4007 ([count][id, val]...)
    PUSH_BATTERY = 0xE001  # TODO(verify-ear3): confirm unsolicited battery push ID

    # ANC / Noise Control
    READ_ANC = 0xC00F  # TODO(verify-ear3): times out on Ear (3) FW 1.0.1.69; gated off in EAR_3
    SET_ANC = 0xF00F  # Verified on Ear (3) FW 1.0.1.69 -> 0x700F ([0x01, mode, 0x00])

    # EQ & Custom 3-band EQ
    READ_EQ = 0xC01F  # Verified on Ear (3) FW 1.0.1.69 -> 0x401F
    SET_EQ = 0xF01F  # TODO(verify-ear3): confirm EQ preset write payload on B173
    READ_CUSTOM_EQ = 0xC020  # TODO(verify-ear3): times out on Ear (3) FW 1.0.1.69; gated off in EAR_3
    SET_CUSTOM_EQ = 0xF020  # TODO(verify-ear3): confirm 3-band custom EQ write opcode on B173

    # Enhanced Bass (Bass Boost)
    READ_ENHANCED_BASS = 0xC01E  # Verified on Ear (3) FW 1.0.1.69 -> 0x401E
    SET_ENHANCED_BASS = 0xF01D  # Verified in community docs (confirm B173 payload)

    # Gestures (pinch / tap / hold)
    READ_GESTURES = 0xC030  # TODO(verify-ear3): times out on Ear (3) FW 1.0.1.69; gated off in EAR_3
    SET_GESTURE = 0xF030  # TODO(verify-ear3): times out on Ear (3) FW 1.0.1.69; gated off in EAR_3

    # Device settings
    READ_IN_EAR = 0xC01B  # TODO(verify-ear3): times out on Ear (3) FW 1.0.1.69; gated off in EAR_3
    SET_IN_EAR = 0xF01B  # TODO(verify-ear3): confirm in-ear write opcode on B173
    READ_LOW_LATENCY = 0xC01A  # TODO(verify-ear3): times out on Ear (3) FW 1.0.1.69; gated off in EAR_3
    SET_LOW_LATENCY = 0xF01C  # Verified in community docs

    # Find My Buds (ring left / right / stop)
    FIND_MY_BUDS = 0xF002  # TODO(verify-ear3): omitted from nothingctl public map; verify on B173


def expected_response_cmd(request_cmd: int) -> int:
    """Return the expected solicited response command ID for a request."""
    return request_cmd & 0x7FFF


class BatteryComponent(IntEnum):
    """Component identifiers inside battery payloads."""

    LEFT = 0x02
    RIGHT = 0x03
    CASE = 0x04


class AncMode(IntEnum):
    """Active Noise Cancellation modes supported across Nothing devices."""

    OFF = 0x05
    TRANSPARENCY = 0x07
    NOISE_CANCELLATION = 0x01
    NC_HIGH = 0x01
    NC_MID = 0x02
    NC_LOW = 0x03
    NC_ADAPTIVE = 0x04


class EqPreset(IntEnum):
    """Standard Nothing EQ preset IDs.

    TODO(verify-ear3): confirm exact numeric mapping on Ear (3) B173 firmware.
    """

    BALANCED = 0x00
    VOICE = 0x01
    MORE_TREBLE = 0x02
    MORE_BASS = 0x03
    CUSTOM = 0x05


class GestureSide(IntEnum):
    """Earbud side selector for gesture configuration."""

    LEFT = 0x02
    RIGHT = 0x03


class GestureTrigger(IntEnum):
    """Pinch/press trigger slots."""

    DOUBLE_PINCH = 0x02
    TRIPLE_PINCH = 0x03
    PINCH_AND_HOLD = 0x07
    DOUBLE_PINCH_AND_HOLD = 0x08


class GestureAction(IntEnum):
    """Assignable gesture actions.

    TODO(verify-ear3): confirm Super Mic / action IDs on Ear (3) B173 firmware.
    """

    NONE = 0x00
    SKIP_BACK = 0x08
    SKIP_FORWARD = 0x09
    VOICE_ASSISTANT = 0x0B
    VOLUME_UP = 0x12
    VOLUME_DOWN = 0x13
    NOISE_CONTROL = 0x14


class FindBudsTarget(IntEnum):
    """Target earbud for Find My Buds ring command."""

    STOP = 0x00
    LEFT = 0x01
    RIGHT = 0x02


# ---------------------------------------------------------------------------
# Parsed data models
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ComponentBattery:
    """Battery level and charging state for one component (L, R, or Case)."""

    level: int  # 0..100
    charging: bool


@dataclass(frozen=True, slots=True)
class BatteryStatus:
    """Battery snapshot for all reported components."""

    left: ComponentBattery | None = None
    right: ComponentBattery | None = None
    case: ComponentBattery | None = None


@dataclass(frozen=True, slots=True)
class DeviceInfo:
    """Device identification metadata returned by info/firmware/serial reads."""

    model_id: str | None = None
    firmware: str | None = None
    serial: str | None = None
    raw_info: bytes = b""


@dataclass(frozen=True, slots=True)
class EnhancedBassState:
    """Enhanced Bass toggle and intensity level."""

    enabled: bool
    level: int  # 0..5 typical


@dataclass(frozen=True, slots=True)
class CustomEqBands:
    """3-band custom EQ gains (typically -6 to +6 dB)."""

    bass: float
    mid: float
    treble: float


@dataclass(frozen=True, slots=True)
class GestureConfig:
    """Single gesture slot binding."""

    side: GestureSide
    trigger: GestureTrigger
    action: int


# ---------------------------------------------------------------------------
# Payload builders
# ---------------------------------------------------------------------------


def build_anc_payload(mode: AncMode) -> bytes:
    """Build SET_ANC payload: ``[0x01, mode, 0x00]``."""
    return bytes((0x01, int(mode), 0x00))


def build_eq_preset_payload(preset: EqPreset) -> bytes:
    """Build SET_EQ payload.

    TODO(verify-ear3): confirm whether Ear (3) expects trailing byte(s).
    """
    return bytes((int(preset), 0x00))


def build_custom_eq_payload(bass: float, mid: float, treble: float, min_db: float = -6.0, max_db: float = 6.0) -> bytes:
    """Build a 3-band custom EQ payload encoded as signed float32 little-endian.

    Values are clamped to ``[min_db, max_db]``.

    TODO(verify-ear3): confirm whether Ear (3) B173 uses float32 LE or
    scaled int8/int16 values for custom EQ bands.
    """
    def _clamp(value: float) -> float:
        return max(min_db, min(max_db, float(value)))

    b_val, m_val, t_val = _clamp(bass), _clamp(mid), _clamp(treble)
    return struct.pack("<Bfff", 0x03, b_val, m_val, t_val)


def build_enhanced_bass_payload(enabled: bool, level: int = 1, max_level: int = 5) -> bytes:
    """Build SET_ENHANCED_BASS payload: ``[enabled, level]``.

    Level is clamped to ``0..max_level``; when ``enabled`` is False the level
    byte is written as ``0x00`` or kept as requested depending on caller.
    """
    clamped = max(0, min(max_level, int(level)))
    if not enabled:
        return bytes((0x00, 0x00))
    return bytes((0x01, clamped))


def build_bool_toggle_payload(enabled: bool) -> bytes:
    """Build a 1-byte boolean toggle payload (in-ear, low latency)."""
    return bytes((0x01 if enabled else 0x00,))


def build_gesture_payload(side: GestureSide, trigger: GestureTrigger, action: int) -> bytes:
    """Build SET_GESTURE payload: ``[0x01, side, 0x01, trigger, action]``.

    TODO(verify-ear3): confirm exact header byte format on Ear (3) B173.
    """
    return bytes((0x01, int(side), 0x01, int(trigger), action & 0xFF))


def build_find_buds_payload(target: FindBudsTarget) -> bytes:
    """Build FIND_MY_BUDS payload.

    TODO(verify-ear3): confirm exact command ID and payload for left/right/stop.
    """
    if target == FindBudsTarget.STOP:
        return bytes((0x00, 0x00))
    return bytes((int(target), 0x01))


# ---------------------------------------------------------------------------
# Payload parsers
# ---------------------------------------------------------------------------


def parse_battery_payload(payload: bytes) -> BatteryStatus:
    """Parse battery response payload into :class:`BatteryStatus`.

    Handles both the standard ``[count, id, val, id, val, ...]`` format and
    raw pairs ``[id, val, ...]``. Each ``val`` encodes charging in bit 7 and
    percentage (0..100) in bits 0..6.
    """
    if not payload:
        return BatteryStatus()

    offset = 0
    if len(payload) >= 3 and len(payload) == 1 + payload[0] * 2:
        offset = 1

    left: ComponentBattery | None = None
    right: ComponentBattery | None = None
    case: ComponentBattery | None = None

    while offset + 1 < len(payload):
        comp_id = payload[offset]
        raw_val = payload[offset + 1]
        offset += 2

        level = raw_val & 0x7F
        charging = bool(raw_val & 0x80)
        if level > 100:
            continue
        entry = ComponentBattery(level=level, charging=charging)
        if comp_id == BatteryComponent.LEFT:
            left = entry
        elif comp_id == BatteryComponent.RIGHT:
            right = entry
        elif comp_id == BatteryComponent.CASE:
            case = entry

    return BatteryStatus(left=left, right=right, case=case)


def parse_ascii_payload(payload: bytes) -> str:
    """Decode an ASCII firmware/serial/model string payload, stripping NULs."""
    return payload.strip(b"\x00\r\n ").decode("ascii", errors="replace")


def parse_serial_info_payload(payload: bytes) -> tuple[str | None, str | None]:
    """Extract ``(serial, firmware)`` from a Nothing Ear (3) CSV info payload.

    Handles both plain ASCII serial strings and multi-field CSV payloads such as
    ``...,1.0.1.69,...,SH10252535001227,...,3C494AEEBE2C``.
    """
    text = parse_ascii_payload(payload)
    if not text:
        return None, None
    if "," not in text:
        return text, None

    serial: str | None = None
    firmware: str | None = None
    for raw_token in text.split(","):
        token = raw_token.strip()
        if not token:
            continue
        if serial is None and token.startswith("SH") and len(token) >= 10 and token.isalnum():
            serial = token
        elif firmware is None and token.count(".") == 3 and all(p.isdigit() for p in token.split(".")):
            firmware = token
    return serial, firmware


def parse_anc_payload(payload: bytes) -> AncMode | None:
    """Parse READ_ANC response payload into an :class:`AncMode`."""
    if not payload:
        return None
    mode_byte = payload[1] if len(payload) >= 2 else payload[0]
    try:
        return AncMode(mode_byte)
    except ValueError:
        return None


def parse_eq_preset_payload(payload: bytes) -> EqPreset | None:
    """Parse READ_EQ response payload into an :class:`EqPreset`."""
    if not payload:
        return None
    preset_byte = payload[0]
    try:
        return EqPreset(preset_byte)
    except ValueError:
        return None


def parse_custom_eq_payload(payload: bytes) -> CustomEqBands | None:
    """Parse a 3-band custom EQ payload encoded as ``<Bfff``."""
    if len(payload) < 13:
        return None
    _, bass, mid, treble = struct.unpack_from("<Bfff", payload, 0)
    return CustomEqBands(bass=round(bass, 2), mid=round(mid, 2), treble=round(treble, 2))


def parse_enhanced_bass_payload(payload: bytes) -> EnhancedBassState | None:
    """Parse READ_ENHANCED_BASS response payload."""
    if not payload:
        return None
    if len(payload) == 1:
        val = payload[0]
        return EnhancedBassState(enabled=val > 0, level=val)
    return EnhancedBassState(enabled=bool(payload[0]), level=payload[1])


def parse_bool_payload(payload: bytes) -> bool | None:
    """Parse a single-byte boolean response payload."""
    if not payload:
        return None
    return bool(payload[0])


def parse_gestures_payload(payload: bytes) -> list[GestureConfig]:
    """Parse READ_GESTURES payload into a list of :class:`GestureConfig`.

    TODO(verify-ear3): confirm entry stride on Ear (3) B173 hardware.
    """
    if not payload:
        return []
    configs: list[GestureConfig] = []
    offset = 1 if len(payload) >= 4 and len(payload) == 1 + payload[0] * 3 else 0
    while offset + 2 < len(payload):
        side_raw, trigger_raw, action = payload[offset], payload[offset + 1], payload[offset + 2]
        offset += 3
        try:
            side = GestureSide(side_raw)
            trigger = GestureTrigger(trigger_raw)
        except ValueError:
            continue
        configs.append(GestureConfig(side=side, trigger=trigger, action=action))
    return configs
