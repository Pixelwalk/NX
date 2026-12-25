"""In-memory mock service for ``--demo`` mode (never touches config.json or Bluetooth)."""

from __future__ import annotations

from ..core.config import AppConfig, SavedDeviceProfile, SavedEqPreset
from ..core.state import ConnectionStatus, DeviceState, StateStore
from ..devices.ear_3 import EAR_3
from ..devices.ear_a_2024 import EAR_A_2024
from ..protocol.commands import (
    AncMode,
    BatteryStatus,
    ComponentBattery,
    CustomEqBands,
    EnhancedBassState,
    EqPreset,
    FindBudsTarget,
    GestureAction,
    GestureConfig,
    GestureSide,
    GestureTrigger,
)
from ..protocol.transport import BluetoothDevice

DEMO_EAR_3_ADDRESS = "00:00:00:00:E3:01"
DEMO_EAR_A_ADDRESS = "00:00:00:00:EA:02"


class InMemoryConfigStore:
    """Drop-in replacement for :class:`ConfigStore` that stores state in memory only."""

    def __init__(self) -> None:
        self._config = AppConfig(
            last_device_address=DEMO_EAR_3_ADDRESS,
            devices={
                DEMO_EAR_3_ADDRESS: SavedDeviceProfile(
                    auto_restore=True,
                    color_variant="black",
                    anc_mode=AncMode.NC_ADAPTIVE.name,
                    eq_preset=EqPreset.BALANCED.name,
                    enhanced_bass_enabled=True,
                    enhanced_bass_level=3,
                    low_latency=False,
                    in_ear_detection=True,
                ),
            },
            custom_eq_presets={
                "Studio Warm": SavedEqPreset(name="Studio Warm", bass=2.5, mid=0.0, treble=-1.0),
                "Late Night": SavedEqPreset(name="Late Night", bass=1.5, mid=-0.5, treble=1.0),
            },
        )

    def load(self) -> AppConfig:
        return AppConfig.from_dict(self._config.to_dict())

    def save(self, config: AppConfig) -> None:
        self._config = AppConfig.from_dict(config.to_dict())

    def save_device_profile(self, address: str, profile: SavedDeviceProfile) -> AppConfig:
        key = address.strip().upper()
        self._config.devices[key] = profile
        self._config.last_device_address = key
        return self.load()

    def update_device_profile(self, address: str, **changes) -> AppConfig:
        profile = self._config.ensure_device_profile(address)
        for field_name, value in changes.items():
            if hasattr(profile, field_name):
                setattr(profile, field_name, value)
        self._config.last_device_address = address.strip().upper()
        return self.load()

    def save_custom_eq_preset(self, preset: SavedEqPreset) -> AppConfig:
        self._config.custom_eq_presets[preset.name] = preset
        return self.load()

    def delete_custom_eq_preset(self, name: str) -> AppConfig:
        self._config.custom_eq_presets.pop(name, None)
        return self.load()

    def set_keep_in_tray(self, enabled: bool) -> AppConfig:
        self._config.keep_in_tray = bool(enabled)
        return self.load()

    def set_show_connection_popup(self, enabled: bool) -> AppConfig:
        self._config.show_connection_popup = bool(enabled)
        return self.load()


class DemoDeviceService:
    """In-memory mock matching the :class:`DeviceService` interface for UI demos."""

    def __init__(self) -> None:
        self.config = InMemoryConfigStore()
        self.state = StateStore(self._seed_state())
        self.is_demo = True
        self._ringing: FindBudsTarget = FindBudsTarget.STOP

    @staticmethod
    def _seed_state() -> DeviceState:
        return DeviceState(
            connection_status=ConnectionStatus.CONNECTED,
            address=DEMO_EAR_3_ADDRESS,
            device_name="Nothing Ear (3)",
            profile=EAR_3,
            color_variant="black",
            model_id="B173",
            firmware="1.0.1.74",
            serial="DEMO-B173-0042",
            battery=BatteryStatus(
                left=ComponentBattery(level=88, charging=False),
                right=ComponentBattery(level=84, charging=False),
                case=ComponentBattery(level=62, charging=True),
            ),
            anc_mode=AncMode.NC_ADAPTIVE,
            eq_preset=EqPreset.BALANCED,
            custom_eq=CustomEqBands(bass=1.5, mid=0.0, treble=1.0),
            enhanced_bass=EnhancedBassState(enabled=True, level=3),
            low_latency=False,
            in_ear_detection=True,
            gestures=(
                GestureConfig(GestureSide.LEFT, GestureTrigger.DOUBLE_PINCH, GestureAction.SKIP_BACK),
                GestureConfig(GestureSide.LEFT, GestureTrigger.TRIPLE_PINCH, GestureAction.VOLUME_DOWN),
                GestureConfig(GestureSide.LEFT, GestureTrigger.PINCH_AND_HOLD, GestureAction.NOISE_CONTROL),
                GestureConfig(GestureSide.LEFT, GestureTrigger.DOUBLE_PINCH_AND_HOLD, GestureAction.VOICE_ASSISTANT),
                GestureConfig(GestureSide.RIGHT, GestureTrigger.DOUBLE_PINCH, GestureAction.SKIP_FORWARD),
                GestureConfig(GestureSide.RIGHT, GestureTrigger.TRIPLE_PINCH, GestureAction.VOLUME_UP),
                GestureConfig(GestureSide.RIGHT, GestureTrigger.PINCH_AND_HOLD, GestureAction.NOISE_CONTROL),
                GestureConfig(GestureSide.RIGHT, GestureTrigger.DOUBLE_PINCH_AND_HOLD, GestureAction.NONE),
            ),
            volume_percent=65,
            volume_muted=False,
        )

    def start(self) -> None:
        pass

    def stop(self) -> None:
        pass

    def trigger_reconnect(self) -> None:
        self.state.set_state(self._seed_state())

    def refresh_state(self) -> DeviceState:
        return self.state.snapshot()

    def refresh_battery(self) -> DeviceState:
        return self.state.snapshot()

    def refresh_volume(self) -> None:
        pass

    def list_devices(self, only_nothing: bool = True) -> list[BluetoothDevice]:
        connected = self.state.snapshot().is_connected
        return [
            BluetoothDevice(
                address=DEMO_EAR_3_ADDRESS,
                name="Nothing Ear (3)",
                alias="Nothing Ear (3)",
                dbus_path="/demo/ear3",
                paired=True,
                connected=connected,
                uuids=("aeac4a03-dff5-498f-843a-34487cf133eb",),
            ),
            BluetoothDevice(
                address=DEMO_EAR_A_ADDRESS,
                name="Nothing Ear (a)",
                alias="Nothing Ear (a)",
                dbus_path="/demo/eara",
                paired=True,
                connected=False,
                uuids=("aeac4a03-dff5-498f-843a-34487cf133eb",),
            ),
        ]

    def connect_device(self, address: str) -> None:
        if address == DEMO_EAR_3_ADDRESS:
            self.state.set_state(self._seed_state())
        else:
            saved = self.config.load().get_device_profile(address)
            self.state.update(
                connection_status=ConnectionStatus.CONNECTED,
                address=address,
                device_name="Nothing Ear (a)",
                profile=EAR_A_2024,
                color_variant=saved.color_variant if saved else "yellow",
                model_id=EAR_A_2024.model_id,
                firmware="1.0.1.32",
                serial="DEMO-B162-0017",
            )

    def set_color_variant(self, color: str | None, *, persist: bool = True) -> None:
        normalized = color.strip().lower() if color else None
        self.state.update(color_variant=normalized)
        if persist and (addr := self.state.snapshot().address):
            self.config.update_device_profile(addr, color_variant=normalized)

    def disconnect_device(self) -> None:
        self.state.update(
            connection_status=ConnectionStatus.DISCONNECTED,
            error_message=None,
            telemetry_warning=None,
        )

    def set_anc(self, mode: AncMode, *, persist: bool = True) -> None:
        self.state.update(anc_mode=mode)
        if persist and (addr := self.state.snapshot().address):
            self.config.update_device_profile(addr, anc_mode=mode.name)

    def set_eq_preset(self, preset: EqPreset, *, persist: bool = True) -> None:
        self.state.update(eq_preset=preset)
        if persist and (addr := self.state.snapshot().address):
            self.config.update_device_profile(addr, eq_preset=preset.name)

    def set_custom_eq(self, bass: float, mid: float, treble: float, *, persist: bool = True) -> None:
        bands = CustomEqBands(bass=round(bass, 1), mid=round(mid, 1), treble=round(treble, 1))
        self.state.update(eq_preset=EqPreset.CUSTOM, custom_eq=bands)
        if persist and (addr := self.state.snapshot().address):
            self.config.update_device_profile(
                addr,
                eq_preset=EqPreset.CUSTOM.name,
                custom_eq=[bands.bass, bands.mid, bands.treble],
            )

    def set_enhanced_bass(self, enabled: bool, level: int = 1, *, persist: bool = True) -> None:
        self.state.update(enhanced_bass=EnhancedBassState(enabled=enabled, level=level if enabled else 0))
        if persist and (addr := self.state.snapshot().address):
            self.config.update_device_profile(addr, enhanced_bass_enabled=enabled, enhanced_bass_level=level)

    def set_low_latency(self, enabled: bool, *, persist: bool = True) -> None:
        self.state.update(low_latency=enabled)
        if persist and (addr := self.state.snapshot().address):
            self.config.update_device_profile(addr, low_latency=enabled)

    def set_in_ear(self, enabled: bool, *, persist: bool = True) -> None:
        self.state.update(in_ear_detection=enabled)
        if persist and (addr := self.state.snapshot().address):
            self.config.update_device_profile(addr, in_ear_detection=enabled)

    def set_gesture(self, side: GestureSide, trigger: GestureTrigger, action: int) -> None:
        current = [g for g in self.state.snapshot().gestures if not (g.side == side and g.trigger == trigger)]
        current.append(GestureConfig(side=side, trigger=trigger, action=action))
        self.state.update(gestures=tuple(current))

    def find_buds(self, target: FindBudsTarget) -> None:
        self._ringing = target

    def set_volume(self, percent: int) -> bool:
        clamped = max(0, min(100, int(percent)))
        self.state.update(volume_percent=clamped)
        return True
