"""Base capability profile dataclasses for Nothing and CMF audio devices."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

from .. import get_device_asset_path
from ..protocol.commands import AncMode, EqPreset, GestureTrigger


class DeviceFormFactor(str, Enum):
    """Physical form factor of a supported device."""

    IN_EAR = "in_ear"
    OPEN_EAR = "open_ear"
    OVER_EAR = "over_ear"


@dataclass(frozen=True, slots=True)
class SettingsFlags:
    """Boolean feature toggles supported by a device."""

    in_ear_detection: bool = True
    low_latency: bool = True
    find_my_buds: bool = True
    dual_connection: bool = False
    ldac: bool = False
    super_mic: bool = False
    ear_tip_fit_test: bool = False
    personalized_sound: bool = False


@dataclass(frozen=True, slots=True)
class DeviceCapabilities:
    """Declarative capability profile describing one Nothing/CMF model."""

    model_name: str
    model_id: str  # Internal hardware base ID (e.g., "B173" for Ear (3))
    asset_filename: str  # Filename inside assets/devices/
    form_factor: DeviceFormFactor = DeviceFormFactor.IN_EAR
    color_assets: dict[str, str] = field(default_factory=dict)
    fast_pair_ids: tuple[str, ...] = ()
    name_aliases: tuple[str, ...] = ()

    # Audio & ANC capabilities
    anc_modes: tuple[AncMode, ...] = ()
    eq_presets: tuple[EqPreset, ...] = ()
    custom_eq_bands: int = 3
    custom_eq_min_db: float = -6.0
    custom_eq_max_db: float = 6.0

    # Enhanced Bass
    enhanced_bass_supported: bool = False
    enhanced_bass_max_level: int = 0

    # Spatial audio
    spatial_audio_supported: bool = False
    spatial_audio_modes: tuple[str, ...] = ()

    # Controls
    gesture_slots: tuple[GestureTrigger, ...] = ()

    # Commands confirmed unsupported / unverified on this model (skipped on connect/write)
    unsupported_commands: frozenset[int] = frozenset()

    # Misc settings
    settings: SettingsFlags = field(default_factory=SettingsFlags)

    def supports_command(self, cmd: int) -> bool:
        """Return False when ``cmd`` is explicitly gated off for this model."""
        return int(cmd) not in self.unsupported_commands

    @property
    def available_colors(self) -> tuple[str, ...]:
        """Return ordered unique color variant keys mapped to device assets."""
        seen_files: set[str] = set()
        colors: list[str] = []
        for color, filename in self.color_assets.items():
            if filename not in seen_files:
                seen_files.add(filename)
                colors.append(color)
        return tuple(colors)

    def asset_path(self, color: str | None = None) -> Path:
        """Resolve the absolute path to the device PNG asset dynamically."""
        filename = self.asset_filename
        if color:
            filename = self.color_assets.get(color.lower(), filename)
        return get_device_asset_path(filename)
