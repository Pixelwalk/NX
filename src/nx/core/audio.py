"""Optional PipeWire/PulseAudio volume sync helper via ``pactl``."""

from __future__ import annotations

import logging
import re
import shutil
import subprocess
from dataclasses import dataclass

logger = logging.getLogger(__name__)

_VOLUME_RE = re.compile(r"(\d+)\s*%")
_MUTE_RE = re.compile(r"Mute:\s*(yes|no)", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class SinkVolume:
    """Volume and mute state of a PulseAudio/PipeWire sink."""

    sink_name: str
    percent: int  # 0..150
    muted: bool


def _mac_token(address: str) -> str:
    return address.strip().upper().replace(":", "_")


def _run_pactl(args: list[str], timeout: float = 2.0) -> str | None:
    pactl = shutil.which("pactl")
    if not pactl:
        return None
    try:
        proc = subprocess.run(
            [pactl, *args],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        logger.debug("pactl %s failed: %s", " ".join(args), exc)
        return None
    if proc.returncode != 0:
        logger.debug("pactl %s returned %d: %s", " ".join(args), proc.returncode, proc.stderr.strip())
        return None
    return proc.stdout


def find_bluetooth_sink(address: str, timeout: float = 2.0) -> str | None:
    """Return the ``pactl`` sink name corresponding to Bluetooth ``address``, or ``None``."""
    output = _run_pactl(["list", "short", "sinks"], timeout=timeout)
    if not output:
        return None
    token = _mac_token(address)
    for line in output.splitlines():
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        sink_name = parts[1].strip()
        if "bluez" in sink_name.lower() and token in sink_name.upper():
            return sink_name
    return None


def get_sink_volume(address: str, timeout: float = 2.0) -> SinkVolume | None:
    """Read current volume percentage and mute flag for the Bluetooth sink."""
    sink_name = find_bluetooth_sink(address, timeout=timeout)
    if not sink_name:
        return None

    vol_out = _run_pactl(["get-sink-volume", sink_name], timeout=timeout)
    if not vol_out:
        return None
    vol_match = _VOLUME_RE.search(vol_out)
    if not vol_match:
        return None
    percent = int(vol_match.group(1))

    mute_out = _run_pactl(["get-sink-mute", sink_name], timeout=timeout)
    muted = False
    if mute_out:
        mute_match = _MUTE_RE.search(mute_out)
        if mute_match:
            muted = mute_match.group(1).lower() == "yes"

    return SinkVolume(sink_name=sink_name, percent=percent, muted=muted)


def set_sink_volume(address: str, percent: int, timeout: float = 2.0) -> bool:
    """Set the Bluetooth sink volume (clamped 0..100%). Returns True on success."""
    sink_name = find_bluetooth_sink(address, timeout=timeout)
    if not sink_name:
        return False
    clamped = max(0, min(100, int(percent)))
    return _run_pactl(["set-sink-volume", sink_name, f"{clamped}%"], timeout=timeout) is not None


def set_sink_mute(address: str, muted: bool, timeout: float = 2.0) -> bool:
    """Set mute state on the Bluetooth sink. Returns True on success."""
    sink_name = find_bluetooth_sink(address, timeout=timeout)
    if not sink_name:
        return False
    flag = "1" if muted else "0"
    return _run_pactl(["set-sink-mute", sink_name, flag], timeout=timeout) is not None
