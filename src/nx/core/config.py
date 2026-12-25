"""Local JSON configuration persistence respecting ``XDG_CONFIG_HOME``."""

from __future__ import annotations

import json
import logging
import os
import tempfile
import threading
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from ..protocol.commands import (
    AncMode,
    CustomEqBands,
    EqPreset,
    GestureConfig,
    GestureSide,
    GestureTrigger,
)

logger = logging.getLogger(__name__)


def get_config_path() -> Path:
    """Resolve ``$XDG_CONFIG_HOME/nx/config.json`` (default ``~/.config/nx/config.json``)."""
    xdg = os.environ.get("XDG_CONFIG_HOME", "").strip()
    base = Path(xdg) if xdg else (Path.home() / ".config")
    return base / "nx" / "config.json"


def _normalize_mac(address: str) -> str:
    return address.strip().upper()


@dataclass(slots=True)
class SavedEqPreset:
    """User-saved 3-band custom EQ preset."""

    name: str
    bass: float = 0.0
    mid: float = 0.0
    treble: float = 0.0

    def to_bands(self) -> CustomEqBands:
        return CustomEqBands(bass=self.bass, mid=self.mid, treble=self.treble)


@dataclass(slots=True)
class SavedDeviceProfile:
    """Per-device settings persisted locally and optionally restored on reconnect."""

    auto_restore: bool = True
    color_variant: str | None = None  # e.g. "black", "silver"
    anc_mode: str | None = None  # AncMode.name
    eq_preset: str | None = None  # EqPreset.name
    custom_eq: list[float] | None = None  # [bass, mid, treble]
    enhanced_bass_enabled: bool | None = None
    enhanced_bass_level: int | None = None
    low_latency: bool | None = None
    in_ear_detection: bool | None = None
    last_firmware: str | None = None
    last_serial: str | None = None
    last_model_id: str | None = None
    last_case_battery: int | None = None
    last_case_charging: bool | None = None
    last_case_timestamp: float | None = None
    gestures: dict[str, int] = field(default_factory=dict)  # "SIDE:TRIGGER" -> action int

    def parsed_gestures(self) -> tuple[GestureConfig, ...]:
        configs: list[GestureConfig] = []
        for key, action in self.gestures.items():
            if ":" not in key:
                continue
            side_name, trigger_name = key.split(":", 1)
            try:
                side = GestureSide[side_name]
                trigger = GestureTrigger[trigger_name]
            except KeyError:
                continue
            configs.append(GestureConfig(side=side, trigger=trigger, action=int(action)))
        return tuple(configs)

    def parsed_anc_mode(self) -> AncMode | None:
        if not self.anc_mode:
            return None
        try:
            return AncMode[self.anc_mode]
        except KeyError:
            return None

    def parsed_eq_preset(self) -> EqPreset | None:
        if not self.eq_preset:
            return None
        try:
            return EqPreset[self.eq_preset]
        except KeyError:
            return None

    def parsed_custom_eq(self) -> CustomEqBands | None:
        if not self.custom_eq or len(self.custom_eq) != 3:
            return None
        return CustomEqBands(
            bass=float(self.custom_eq[0]),
            mid=float(self.custom_eq[1]),
            treble=float(self.custom_eq[2]),
        )


@dataclass(slots=True)
class AppConfig:
    """Root configuration structure persisted to ``config.json``."""

    version: int = 1
    last_device_address: str | None = None
    keep_in_tray: bool = True
    show_connection_popup: bool = True
    devices: dict[str, SavedDeviceProfile] = field(default_factory=dict)
    custom_eq_presets: dict[str, SavedEqPreset] = field(default_factory=dict)

    def get_device_profile(self, address: str) -> SavedDeviceProfile | None:
        """Look up saved profile for ``address`` (case-insensitive)."""
        return self.devices.get(_normalize_mac(address))

    def ensure_device_profile(self, address: str) -> SavedDeviceProfile:
        """Return existing saved profile for ``address`` or create a default one."""
        key = _normalize_mac(address)
        profile = self.devices.get(key)
        if profile is None:
            profile = SavedDeviceProfile()
            self.devices[key] = profile
        return profile

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "last_device_address": self.last_device_address,
            "keep_in_tray": self.keep_in_tray,
            "show_connection_popup": self.show_connection_popup,
            "devices": {k: asdict(v) for k, v in self.devices.items()},
            "custom_eq_presets": {k: asdict(v) for k, v in self.custom_eq_presets.items()},
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AppConfig:
        cfg = cls(
            version=int(data.get("version", 1)),
            last_device_address=data.get("last_device_address"),
            keep_in_tray=bool(data.get("keep_in_tray", True)),
            show_connection_popup=bool(data.get("show_connection_popup", True)),
        )
        raw_devices = data.get("devices")
        if isinstance(raw_devices, dict):
            for addr, entry in raw_devices.items():
                if not isinstance(entry, dict):
                    continue
                cfg.devices[_normalize_mac(str(addr))] = SavedDeviceProfile(
                    auto_restore=bool(entry.get("auto_restore", True)),
                    color_variant=entry.get("color_variant"),
                    anc_mode=entry.get("anc_mode"),
                    eq_preset=entry.get("eq_preset"),
                    custom_eq=(
                        [float(x) for x in entry["custom_eq"]]
                        if isinstance(entry.get("custom_eq"), list) and len(entry["custom_eq"]) == 3
                        else None
                    ),
                    enhanced_bass_enabled=entry.get("enhanced_bass_enabled"),
                    enhanced_bass_level=(
                        int(entry["enhanced_bass_level"])
                        if entry.get("enhanced_bass_level") is not None
                        else None
                    ),
                    low_latency=entry.get("low_latency"),
                    in_ear_detection=entry.get("in_ear_detection"),
                    last_firmware=entry.get("last_firmware"),
                    last_serial=entry.get("last_serial"),
                    last_model_id=entry.get("last_model_id"),
                    last_case_battery=(
                        int(entry["last_case_battery"])
                        if entry.get("last_case_battery") is not None
                        else None
                    ),
                    last_case_charging=entry.get("last_case_charging"),
                    last_case_timestamp=(
                        float(entry["last_case_timestamp"])
                        if entry.get("last_case_timestamp") is not None
                        else None
                    ),
                    gestures=(
                        {str(k): int(v) for k, v in entry["gestures"].items()}
                        if isinstance(entry.get("gestures"), dict)
                        else {}
                    ),
                )

        raw_presets = data.get("custom_eq_presets")
        if isinstance(raw_presets, dict):
            for key, entry in raw_presets.items():
                if not isinstance(entry, dict):
                    continue
                cfg.custom_eq_presets[str(key)] = SavedEqPreset(
                    name=str(entry.get("name", key)),
                    bass=float(entry.get("bass", 0.0)),
                    mid=float(entry.get("mid", 0.0)),
                    treble=float(entry.get("treble", 0.0)),
                )
        return cfg


class ConfigStore:
    """Thread-safe atomic JSON reader/writer for :class:`AppConfig`."""

    def __init__(self, path: Path | None = None) -> None:
        self._path = path
        self._lock = threading.Lock()

    @property
    def path(self) -> Path:
        return self._path if self._path is not None else get_config_path()

    def load(self) -> AppConfig:
        """Load config from disk, returning defaults if missing or invalid."""
        target = self.path
        with self._lock:
            if not target.is_file():
                return AppConfig()
            try:
                raw = json.loads(target.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError, ValueError) as exc:
                logger.warning("Failed to load config from %s (%s); using defaults", target, exc)
                return AppConfig()
            if not isinstance(raw, dict):
                return AppConfig()
            return AppConfig.from_dict(raw)

    def save(self, config: AppConfig) -> Path:
        """Write ``config`` atomically to disk and return the destination path."""
        target = self.path
        payload = json.dumps(config.to_dict(), indent=2, sort_keys=True) + "\n"
        with self._lock:
            target.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp_name = tempfile.mkstemp(prefix=".config-", suffix=".tmp", dir=target.parent)
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as tmp_file:
                    tmp_file.write(payload)
                os.replace(tmp_name, target)
            except BaseException:
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass
                raise
        return target

    def save_device_profile(self, address: str, profile: SavedDeviceProfile) -> AppConfig:
        """Load, update one device profile, save atomically, and return the config."""
        cfg = self.load()
        key = _normalize_mac(address)
        cfg.devices[key] = profile
        cfg.last_device_address = key
        self.save(cfg)
        return cfg

    def update_device_profile(self, address: str, **changes: Any) -> AppConfig:
        """Patch fields on a device's saved profile and persist to disk."""
        cfg = self.load()
        profile = cfg.ensure_device_profile(address)
        for field_name, value in changes.items():
            if hasattr(profile, field_name):
                setattr(profile, field_name, value)
        cfg.last_device_address = _normalize_mac(address)
        self.save(cfg)
        return cfg

    def save_custom_eq_preset(self, preset: SavedEqPreset) -> AppConfig:
        """Add or overwrite a named custom EQ preset."""
        cfg = self.load()
        cfg.custom_eq_presets[preset.name] = preset
        self.save(cfg)
        return cfg

    def delete_custom_eq_preset(self, name: str) -> AppConfig:
        """Remove a named custom EQ preset if it exists."""
        cfg = self.load()
        cfg.custom_eq_presets.pop(name, None)
        self.save(cfg)
        return cfg

    def set_keep_in_tray(self, enabled: bool) -> AppConfig:
        """Persist the 'Keep running in tray' preference."""
        cfg = self.load()
        cfg.keep_in_tray = bool(enabled)
        self.save(cfg)
        return cfg

    def set_show_connection_popup(self, enabled: bool) -> AppConfig:
        """Persist the 'Show connection popup' preference."""
        cfg = self.load()
        cfg.show_connection_popup = bool(enabled)
        self.save(cfg)
        return cfg
