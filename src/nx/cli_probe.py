"""CLI verification probe for Nothing / CMF audio devices over RFCOMM.

Usage examples::

    python3 -m nx.cli_probe scan
    python3 -m nx.cli_probe --debug battery
    python3 -m nx.cli_probe info
    python3 -m nx.cli_probe anc adaptive
    python3 -m nx.cli_probe eq more-bass
    python3 -m nx.cli_probe bass 3
    python3 -m nx.cli_probe low-latency on
    python3 -m nx.cli_probe in-ear off
    python3 -m nx.cli_probe find left
"""

from __future__ import annotations

import argparse
import logging
import sys

from .devices.registry import resolve_device_profile
from .protocol.commands import (
    AncMode,
    CommandId,
    EqPreset,
    FindBudsTarget,
    build_anc_payload,
    build_bool_toggle_payload,
    build_enhanced_bass_payload,
    build_eq_preset_payload,
    build_find_buds_payload,
    parse_ascii_payload,
    parse_battery_payload,
    parse_serial_info_payload,
)
from .protocol.transport import (
    BluetoothDevice,
    RfcommTransport,
    RfcommTransportError,
    list_bluez_devices,
)

_ANC_MAP: dict[str, AncMode] = {
    "off": AncMode.OFF,
    "transparency": AncMode.TRANSPARENCY,
    "nc": AncMode.NOISE_CANCELLATION,
    "high": AncMode.NC_HIGH,
    "mid": AncMode.NC_MID,
    "low": AncMode.NC_LOW,
    "adaptive": AncMode.NC_ADAPTIVE,
}

_EQ_MAP: dict[str, EqPreset] = {
    "balanced": EqPreset.BALANCED,
    "voice": EqPreset.VOICE,
    "more-treble": EqPreset.MORE_TREBLE,
    "treble": EqPreset.MORE_TREBLE,
    "more-bass": EqPreset.MORE_BASS,
    "bass": EqPreset.MORE_BASS,
    "custom": EqPreset.CUSTOM,
}

_FIND_MAP: dict[str, FindBudsTarget] = {
    "left": FindBudsTarget.LEFT,
    "right": FindBudsTarget.RIGHT,
    "stop": FindBudsTarget.STOP,
}


def _select_device(explicit_mac: str | None) -> tuple[str, BluetoothDevice | None]:
    if explicit_mac:
        return explicit_mac, None
    devices = list_bluez_devices(only_nothing=True)
    if not devices:
        raise RuntimeError(
            "No Nothing/CMF Bluetooth devices found via BlueZ. "
            "Pair/connect your device or pass --mac <AA:BB:CC:DD:EE:FF>."
        )
    # Prefer a connected device with the vendor RFCOMM UUID (already sorted first).
    chosen = devices[0]
    return chosen.address, chosen


def _open_transport(args: argparse.Namespace) -> tuple[RfcommTransport, BluetoothDevice | None]:
    mac, dev = _select_device(args.mac)
    transport = RfcommTransport(
        address=mac,
        channel=args.channel,
        timeout=args.timeout,
        debug_hex=args.debug,
    )
    ch = transport.connect()
    name = dev.display_name if dev else mac
    print(f"Connected to {name} ({mac}) on RFCOMM channel {ch}")
    return transport, dev


def _parse_on_off(value: str) -> bool:
    normalized = value.strip().lower()
    if normalized in {"on", "1", "true", "enable", "enabled"}:
        return True
    if normalized in {"off", "0", "false", "disable", "disabled"}:
        return False
    raise argparse.ArgumentTypeError(f"Expected 'on' or 'off', got {value!r}")


def _cmd_scan(args: argparse.Namespace) -> int:
    devices = list_bluez_devices(only_nothing=not args.all)
    if not devices:
        print("No matching Bluetooth devices found.")
        return 1
    print(f"Found {len(devices)} device(s):")
    for dev in devices:
        state = "connected" if dev.connected else ("paired" if dev.paired else "discovered")
        profile = resolve_device_profile(device_name=dev.display_name)
        profile_label = profile.model_name if profile else "unmapped"
        nt_flag = " [NT-RFCOMM]" if dev.has_nothing_service else ""
        print(f"  - {dev.display_name} ({dev.address}) [{state}]{nt_flag} -> profile: {profile_label}")
    return 0


def _cmd_info(args: argparse.Namespace) -> int:
    transport, dev = _open_transport(args)
    with transport:
        fw_text = "unavailable"
        try:
            fw_frame = transport.send_command(CommandId.READ_FIRMWARE)
            fw_text = parse_ascii_payload(fw_frame.payload) or fw_frame.payload.hex(" ").upper()
        except (TimeoutError, RfcommTransportError) as exc:
            fw_text = f"error ({exc})"

        model_text = "unavailable"
        try:
            model_frame = transport.send_command(CommandId.READ_MODEL_INFO)
            model_text = parse_ascii_payload(model_frame.payload) or model_frame.payload.hex(" ").upper()
        except (TimeoutError, RfcommTransportError) as exc:
            model_text = f"error ({exc})"

        serial_text = "unavailable"
        try:
            serial_frame = transport.send_command(CommandId.READ_SERIAL)
            parsed_serial, parsed_fw = parse_serial_info_payload(serial_frame.payload)
            serial_text = parsed_serial or parse_ascii_payload(serial_frame.payload) or serial_frame.payload.hex(" ").upper()
            if parsed_fw and fw_text in {"unavailable"}:
                fw_text = parsed_fw
        except (TimeoutError, RfcommTransportError) as exc:
            serial_text = f"error ({exc})"

        profile = resolve_device_profile(
            model_id=model_text if model_text not in {"unavailable"} and not model_text.startswith("error") else None,
            device_name=dev.display_name if dev else None,
        )
        print("Device Info:")
        print(f"  Address : {transport.address}")
        print(f"  Profile : {profile.model_name if profile else 'unknown'}")
        print(f"  Model   : {model_text}")
        print(f"  Firmware: {fw_text}")
        print(f"  Serial  : {serial_text}")
        if profile:
            print(f"  Asset   : {profile.asset_path()}")
    return 0


def _cmd_battery(args: argparse.Namespace) -> int:
    transport, _ = _open_transport(args)
    with transport:
        frame = transport.send_command(CommandId.READ_BATTERY)
        status = parse_battery_payload(frame.payload)
        print("Battery:")
        for label, entry in (("Left", status.left), ("Right", status.right), ("Case", status.case)):
            if entry is None:
                print(f"  {label:<5}: --")
            else:
                state = "charging" if entry.charging else "discharging"
                print(f"  {label:<5}: {entry.level}% ({state})")
    return 0


def _cmd_anc(args: argparse.Namespace) -> int:
    mode = _ANC_MAP[args.mode]
    transport, _ = _open_transport(args)
    with transport:
        transport.send_command(CommandId.SET_ANC, build_anc_payload(mode))
        print(f"ANC mode set to: {args.mode} ({mode.name})")
    return 0


def _cmd_eq(args: argparse.Namespace) -> int:
    preset = _EQ_MAP[args.preset]
    transport, _ = _open_transport(args)
    with transport:
        transport.send_command(CommandId.SET_EQ, build_eq_preset_payload(preset))
        print(f"EQ preset set to: {args.preset} ({preset.name})")
    return 0


def _cmd_bass(args: argparse.Namespace) -> int:
    raw = args.level.strip().lower()
    if raw == "off":
        enabled, level = False, 0
    else:
        try:
            level = int(raw)
        except ValueError:
            raise SystemExit(f"Invalid bass level {args.level!r}: expected 'off' or integer 0..5")
        if not (0 <= level <= 5):
            raise SystemExit(f"Bass level out of range: {level} (expected 0..5)")
        enabled = level > 0
    transport, _ = _open_transport(args)
    with transport:
        payload = build_enhanced_bass_payload(enabled=enabled, level=level)
        transport.send_command(CommandId.SET_ENHANCED_BASS, payload)
        state = f"level {level}" if enabled else "off"
        print(f"Enhanced Bass set to: {state}")
    return 0


def _cmd_low_latency(args: argparse.Namespace) -> int:
    enabled = _parse_on_off(args.state)
    transport, _ = _open_transport(args)
    with transport:
        transport.send_command(CommandId.SET_LOW_LATENCY, build_bool_toggle_payload(enabled))
        print(f"Low latency mode set to: {'on' if enabled else 'off'}")
    return 0


def _cmd_in_ear(args: argparse.Namespace) -> int:
    enabled = _parse_on_off(args.state)
    transport, _ = _open_transport(args)
    with transport:
        transport.send_command(CommandId.SET_IN_EAR, build_bool_toggle_payload(enabled))
        print(f"In-ear detection set to: {'on' if enabled else 'off'}")
    return 0


def _cmd_find(args: argparse.Namespace) -> int:
    target = _FIND_MAP[args.target]
    transport, _ = _open_transport(args)
    with transport:
        transport.send_command(CommandId.FIND_MY_BUDS, build_find_buds_payload(target))
        print(f"Find My Buds: {args.target}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="nx-probe",
        description="CLI verification probe for Nothing and CMF audio devices.",
    )
    parser.add_argument("--mac", help="Target Bluetooth MAC address (auto-detected if omitted)")
    parser.add_argument("--channel", type=int, help="Explicit RFCOMM channel (skip SDP/fallback probe)")
    parser.add_argument("--timeout", type=float, default=3.0, help="Socket/response timeout in seconds")
    parser.add_argument("--debug", action="store_true", help="Log raw TX/RX hex frames and debug details")

    sub = parser.add_subparsers(dest="command", required=True)

    p_scan = sub.add_parser("scan", help="List paired/connected Bluetooth devices")
    p_scan.add_argument("--all", action="store_true", help="Show all BlueZ devices, not only Nothing/CMF")
    p_scan.set_defaults(func=_cmd_scan)

    p_info = sub.add_parser("info", help="Read device info, firmware version, and serial number")
    p_info.set_defaults(func=_cmd_info)

    p_bat = sub.add_parser("battery", help="Read left, right, and case battery levels")
    p_bat.set_defaults(func=_cmd_battery)

    p_anc = sub.add_parser("anc", help="Set ANC mode")
    p_anc.add_argument("mode", choices=sorted(_ANC_MAP.keys()))
    p_anc.set_defaults(func=_cmd_anc)

    p_eq = sub.add_parser("eq", help="Set EQ preset")
    p_eq.add_argument("preset", choices=sorted(_EQ_MAP.keys()))
    p_eq.set_defaults(func=_cmd_eq)

    p_bass = sub.add_parser("bass", help="Set Enhanced Bass level (off or 0..5)")
    p_bass.add_argument("level")
    p_bass.set_defaults(func=_cmd_bass)

    p_ll = sub.add_parser("low-latency", help="Toggle low latency mode (on|off)")
    p_ll.add_argument("state", choices=("on", "off"))
    p_ll.set_defaults(func=_cmd_low_latency)

    p_inear = sub.add_parser("in-ear", help="Toggle in-ear detection (on|off)")
    p_inear.add_argument("state", choices=("on", "off"))
    p_inear.set_defaults(func=_cmd_in_ear)

    p_find = sub.add_parser("find", help="Ring left/right earbud or stop ringing")
    p_find.add_argument("target", choices=sorted(_FIND_MAP.keys()))
    p_find.set_defaults(func=_cmd_find)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.debug:
        logging.basicConfig(level=logging.DEBUG, format="%(levelname)s %(name)s: %(message)s")

    try:
        return int(args.func(args))
    except (RuntimeError, TimeoutError, RfcommTransportError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
