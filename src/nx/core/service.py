"""Background device controller coordinating BlueZ, RFCOMM, state, and config."""

from __future__ import annotations

import logging
import os
import threading
import time
from typing import Callable

from ..devices.registry import resolve_device_profile
from ..protocol.commands import (
    AncMode,
    BatteryStatus,
    CommandId,
    ComponentBattery,
    CustomEqBands,
    EnhancedBassState,
    EqPreset,
    FindBudsTarget,
    GestureConfig,
    GestureSide,
    GestureTrigger,
    build_anc_payload,
    build_bool_toggle_payload,
    build_custom_eq_payload,
    build_enhanced_bass_payload,
    build_eq_preset_payload,
    build_find_buds_payload,
    build_gesture_payload,
    parse_anc_payload,
    parse_ascii_payload,
    parse_battery_payload,
    parse_bool_payload,
    parse_custom_eq_payload,
    parse_enhanced_bass_payload,
    parse_eq_preset_payload,
    parse_gestures_payload,
    parse_serial_info_payload,
)
from ..protocol.framing import Frame
from ..protocol.transport import (
    BluetoothDevice,
    RfcommTransport,
    RfcommTransportError,
    list_bluez_devices,
)
from .audio import get_sink_volume, set_sink_volume
from .config import ConfigStore, SavedDeviceProfile
from .state import ConnectionStatus, DeviceState, StateStore

logger = logging.getLogger(__name__)

TransportFactory = Callable[[str, Callable[[Frame], None]], RfcommTransport]
DeviceLister = Callable[[], list[BluetoothDevice]]


HOT_CONNECT_SETTLE_SECONDS = 1.8
MAX_SILENT_CONNECT_ATTEMPTS = 3
SILENT_RETRY_INTERVAL = 1.5


def _default_transport_factory(address: str, on_unsolicited: Callable[[Frame], None]) -> RfcommTransport:
    debug_hex = os.environ.get("NX_DEBUG", "").strip().lower() in {"1", "true", "yes", "on"}
    return RfcommTransport(address=address, on_unsolicited=on_unsolicited, debug_hex=debug_hex)


class DeviceService:
    """Coordinates connection lifecycle, auto-reconnect, state refresh, and config restore."""

    def __init__(
        self,
        state_store: StateStore | None = None,
        config_store: ConfigStore | None = None,
        *,
        preferred_address: str | None = None,
        reconnect_interval: float = 4.0,
        transport_factory: TransportFactory = _default_transport_factory,
        device_lister: DeviceLister | None = None,
    ) -> None:
        self.state = state_store if state_store is not None else StateStore()
        self.config = config_store if config_store is not None else ConfigStore()
        self.preferred_address = preferred_address
        self.reconnect_interval = reconnect_interval

        self._transport_factory = transport_factory
        self._device_lister = device_lister or (lambda: list_bluez_devices(only_nothing=True))

        self._lock = threading.Lock()
        self._transport: RfcommTransport | None = None
        self._stop_event = threading.Event()
        self._wake_event = threading.Event()
        self._worker: threading.Thread | None = None
        self._initial_scan_done = False
        self._hot_connect_ready_at: dict[str, float] = {}
        self._prev_bluez_connected: dict[str, bool] = {}
        self._connect_attempts = 0

    @property
    def is_running(self) -> bool:
        return self._worker is not None and self._worker.is_alive()

    def start(self) -> None:
        """Start the background connect/reconnect loop."""
        with self._lock:
            if self._worker is not None and self._worker.is_alive():
                return
            self._stop_event.clear()
            self._wake_event.clear()
            self._worker = threading.Thread(
                target=self._run_loop,
                name="nx-device-service",
                daemon=True,
            )
            self._worker.start()

    def stop(self) -> None:
        """Stop the background worker and disconnect cleanly."""
        self._stop_event.set()
        self._wake_event.set()
        worker = self._worker
        self._worker = None
        if worker is not None and worker.is_alive() and worker is not threading.current_thread():
            worker.join(timeout=2.0)
        self._close_transport()
        self.state.update(connection_status=ConnectionStatus.DISCONNECTED)

    def trigger_reconnect(self) -> None:
        """Wake the background loop to attempt an immediate reconnect."""
        self._wake_event.set()

    # ------------------------------------------------------------------
    # Background lifecycle loop
    # ------------------------------------------------------------------

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            wait_time = self.reconnect_interval
            transport = self._get_transport()
            if transport is None or not transport.is_connected:
                if self.state.snapshot().is_connected:
                    logger.debug("RFCOMM transport dropped; resetting state to disconnected")
                    self._close_transport()
                    self._reset_disconnected_state()
                retry_delay = self._attempt_connect()
                if retry_delay is not None:
                    wait_time = retry_delay
            elif self.state.snapshot().telemetry_warning:
                # Retry telemetry once the RFCOMM link has had time to settle.
                self.refresh_state()
            self._wake_event.wait(timeout=wait_time)
            self._wake_event.clear()

    def _reset_disconnected_state(self, *, error_message: str | None = None) -> None:
        self.state.update(
            connection_status=ConnectionStatus.DISCONNECTED,
            battery=BatteryStatus(),
            case_battery_cached=False,
            telemetry_warning=None,
            error_message=error_message,
        )

    def _select_target(self) -> tuple[str | None, BluetoothDevice | None]:
        if self.preferred_address:
            return self.preferred_address, None

        try:
            devices = self._device_lister()
        except Exception as exc:
            logger.debug("BlueZ device discovery failed: %s", exc)
            return None, None

        if not devices:
            return None, None

        # Prefer connected devices first, then last used saved address.
        cfg = self.config.load()
        if cfg.last_device_address:
            for dev in devices:
                if dev.connected and dev.address.upper() == cfg.last_device_address.upper():
                    return dev.address, dev
        return devices[0].address, devices[0]

    def _attempt_connect(self) -> float | None:
        """Attempt one RFCOMM connection. Returns a custom retry delay in seconds, or None."""
        address, dev = self._select_target()
        if not address:
            self._initial_scan_done = True
            self._connect_attempts = 0
            self._prev_bluez_connected.clear()
            self._hot_connect_ready_at.clear()
            self.state.update(
                connection_status=ConnectionStatus.DISCONNECTED,
                error_message=None,
            )
            return None

        addr_key = address.upper()
        bluez_connected = bool(dev.connected) if dev is not None else True
        was_connected = self._prev_bluez_connected.get(addr_key, False)
        self._prev_bluez_connected[addr_key] = bluez_connected

        if not bluez_connected:
            self._initial_scan_done = True
            self._connect_attempts = 0
            self._hot_connect_ready_at.pop(addr_key, None)
            self.state.update(
                connection_status=ConnectionStatus.DISCONNECTED,
                error_message=None,
            )
            return None

        # On a real hot-connect (disconnected -> connected while NX is running),
        # give A2DP/HFP and channel 15 time to finish initializing before opening RFCOMM.
        now = time.monotonic()
        if self._initial_scan_done and not was_connected:
            ready_at = now + HOT_CONNECT_SETTLE_SECONDS
            self._hot_connect_ready_at[addr_key] = ready_at
            self._connect_attempts = 0
            logger.debug(
                "Hot-connect detected for %s; waiting %.1fs before opening RFCOMM",
                address,
                HOT_CONNECT_SETTLE_SECONDS,
            )
        self._initial_scan_done = True

        ready_at = self._hot_connect_ready_at.get(addr_key, 0.0)
        if now < ready_at:
            self.state.update(
                connection_status=ConnectionStatus.CONNECTING,
                address=address,
                device_name=dev.display_name if dev else self.state.snapshot().device_name,
                error_message=None,
            )
            return max(0.2, ready_at - now)

        current = self.state.snapshot()
        self.state.update(
            connection_status=ConnectionStatus.CONNECTING,
            address=address,
            device_name=dev.display_name if dev else current.device_name,
            error_message=None,
        )

        transport = self._transport_factory(address, self._handle_unsolicited)
        try:
            transport.connect()
        except (RfcommTransportError, OSError) as exc:
            self._connect_attempts += 1
            logger.debug(
                "Connect to %s failed (attempt %d/%d): %s",
                address,
                self._connect_attempts,
                MAX_SILENT_CONNECT_ATTEMPTS,
                exc,
            )
            if self._connect_attempts < MAX_SILENT_CONNECT_ATTEMPTS:
                self.state.update(
                    connection_status=ConnectionStatus.CONNECTING,
                    error_message=None,
                )
                return SILENT_RETRY_INTERVAL
            self.state.update(
                connection_status=ConnectionStatus.ERROR,
                error_message=str(exc),
            )
            return None

        self._connect_attempts = 0
        self._hot_connect_ready_at.pop(addr_key, None)
        with self._lock:
            self._transport = transport

        profile = resolve_device_profile(device_name=dev.display_name if dev else None)
        saved_profile = self.config.load().get_device_profile(address)
        # Hydrate cached metadata immediately so the Dashboard paints right away.
        hydrate: dict[str, object] = {
            "connection_status": ConnectionStatus.CONNECTED,
            "address": address,
            "device_name": dev.display_name if dev else address,
            "profile": profile,
            "error_message": None,
            "telemetry_warning": None,
        }
        if saved_profile is not None:
            hydrate["color_variant"] = saved_profile.color_variant
            if saved_profile.last_firmware:
                hydrate["firmware"] = saved_profile.last_firmware
            if saved_profile.last_serial:
                hydrate["serial"] = saved_profile.last_serial
            if saved_profile.last_model_id:
                hydrate["model_id"] = saved_profile.last_model_id
            if (anc := saved_profile.parsed_anc_mode()) is not None:
                hydrate["anc_mode"] = anc
            if (eq := saved_profile.parsed_eq_preset()) is not None:
                hydrate["eq_preset"] = eq
            if (ceq := saved_profile.parsed_custom_eq()) is not None:
                hydrate["custom_eq"] = ceq
            if saved_profile.enhanced_bass_enabled is not None:
                hydrate["enhanced_bass"] = EnhancedBassState(
                    enabled=saved_profile.enhanced_bass_enabled,
                    level=saved_profile.enhanced_bass_level or 0,
                )
            if saved_profile.low_latency is not None:
                hydrate["low_latency"] = saved_profile.low_latency
            if saved_profile.in_ear_detection is not None:
                hydrate["in_ear_detection"] = saved_profile.in_ear_detection
            if saved_gestures := saved_profile.parsed_gestures():
                hydrate["gestures"] = saved_gestures
        # Always start a new connection with cleared live battery readings.
        hydrate["battery"] = BatteryStatus()
        hydrate["case_battery_cached"] = False
        self.state.update(**hydrate)

        self.refresh_state()
        self._restore_saved_profile(address)
        self.refresh_volume()
        return None

    def _close_transport(self) -> None:
        with self._lock:
            transport = self._transport
            self._transport = None
        if transport is not None:
            transport.disconnect()

    def _get_transport(self) -> RfcommTransport | None:
        with self._lock:
            return self._transport

    def _require_transport(self) -> RfcommTransport:
        transport = self._get_transport()
        if transport is None or not transport.is_connected:
            raise RfcommTransportError("Device is not connected")
        return transport

    # ------------------------------------------------------------------
    # Unsolicited notifications & state refresh
    # ------------------------------------------------------------------

    def _merge_battery(self, incoming: BatteryStatus) -> tuple[BatteryStatus, bool]:
        """Merge incoming battery reading with cached case value when case is omitted."""
        current = self.state.snapshot()
        addr = current.address
        if incoming.case is not None:
            if addr:
                self.config.update_device_profile(
                    addr,
                    last_case_battery=incoming.case.level,
                    last_case_charging=incoming.case.charging,
                    last_case_timestamp=time.time(),
                )
            return incoming, False

        # Preserve last known case reading instead of dropping back to "--".
        cached_case = current.battery.case
        cached_flag = current.case_battery_cached
        if cached_case is None and addr:
            saved = self.config.load().get_device_profile(addr)
            if saved is not None and saved.last_case_battery is not None:
                cached_case = ComponentBattery(
                    level=saved.last_case_battery,
                    charging=bool(saved.last_case_charging),
                )
                cached_flag = True
        if cached_case is not None:
            return (
                BatteryStatus(
                    left=incoming.left if incoming.left is not None else current.battery.left,
                    right=incoming.right if incoming.right is not None else current.battery.right,
                    case=cached_case,
                ),
                cached_flag or True,
            )
        return incoming, False

    def _handle_unsolicited(self, frame: Frame) -> None:
        logger.debug(
            "Unsolicited RX frame: cmd=%#06x fsn=%d payload=%s",
            frame.cmd,
            frame.fsn,
            frame.payload.hex(" ").upper(),
        )
        if frame.cmd == CommandId.PUSH_BATTERY:
            incoming = parse_battery_payload(frame.payload)
            if incoming.left or incoming.right or incoming.case:
                merged, cached = self._merge_battery(incoming)
                self.state.update(battery=merged, case_battery_cached=cached)

    def _safe_query(self, transport: RfcommTransport, cmd: CommandId, timeout: float | None = None) -> Frame | None:
        try:
            return transport.send_command(cmd, timeout=timeout)
        except (TimeoutError, RfcommTransportError, OSError) as exc:
            logger.debug("Query %s failed: %s", cmd.name, exc)
            return None

    def refresh_state(self, *, fast_timeout: float = 0.65) -> DeviceState:
        """Query device telemetry in two phases for snappy Dashboard hydration.

        Phase 1 queries verified essentials (battery, firmware, model, serial)
        and immediately publishes them to :attr:`state`. Phase 2 probes
        secondary/unverified settings with a short timeout so unsupported
        opcodes never stall startup for 10+ seconds.
        """
        transport = self._get_transport()
        if transport is None or not transport.is_connected:
            return self.state.snapshot()

        # Phase 1: verified essentials with generous timeouts matching cli_probe
        essential_updates: dict[str, object] = {}
        persist_meta: dict[str, str] = {}

        bat_frame = self._safe_query(transport, CommandId.READ_BATTERY, timeout=3.0)
        if bat_frame is None and transport.is_connected:
            logger.debug("Retrying READ_BATTERY after initial timeout")
            bat_frame = self._safe_query(transport, CommandId.READ_BATTERY, timeout=3.0)
        if bat_frame is not None:
            logger.debug("Battery RX payload: %s", bat_frame.payload.hex(" ").upper())
            merged, cached = self._merge_battery(parse_battery_payload(bat_frame.payload))
            essential_updates["battery"] = merged
            essential_updates["case_battery_cached"] = cached

        if (f := self._safe_query(transport, CommandId.READ_FIRMWARE, timeout=2.5)) is not None:
            fw = parse_ascii_payload(f.payload)
            if fw:
                essential_updates["firmware"] = fw
                persist_meta["last_firmware"] = fw

        if (f := self._safe_query(transport, CommandId.READ_MODEL_INFO, timeout=2.5)) is not None:
            model = parse_ascii_payload(f.payload)
            if model:
                essential_updates["model_id"] = model
                persist_meta["last_model_id"] = model
                profile = resolve_device_profile(
                    model_id=model,
                    device_name=self.state.snapshot().device_name,
                )
                if profile is not None:
                    essential_updates["profile"] = profile

        if (f := self._safe_query(transport, CommandId.READ_SERIAL, timeout=2.5)) is not None:
            serial, csv_fw = parse_serial_info_payload(f.payload)
            if serial:
                essential_updates["serial"] = serial
                persist_meta["last_serial"] = serial
            if csv_fw and "firmware" not in essential_updates:
                essential_updates["firmware"] = csv_fw
                persist_meta["last_firmware"] = csv_fw

        got_battery = "battery" in essential_updates and (
            essential_updates["battery"].left is not None  # type: ignore[union-attr]
            or essential_updates["battery"].right is not None  # type: ignore[union-attr]
            or essential_updates["battery"].case is not None  # type: ignore[union-attr]
        )
        got_info = any(k in essential_updates for k in ("firmware", "model_id", "serial"))
        if got_battery or got_info:
            essential_updates["telemetry_warning"] = None
        else:
            essential_updates["telemetry_warning"] = "Could not read device status. Retrying…"

        if not transport.is_connected:
            logger.debug("RFCOMM transport closed during Phase 1 refresh; aborting")
            self._close_transport()
            self._reset_disconnected_state()
            return self.state.snapshot()

        if essential_updates:
            self.state.update(**essential_updates)
        if persist_meta and (addr := self.state.snapshot().address):
            self.config.update_device_profile(addr, **persist_meta)

        # Phase 2: secondary settings (skip commands gated off by device profile)
        active_profile = self.state.snapshot().profile
        secondary: dict[str, object] = {}
        phase2_queries = (
            (CommandId.READ_ANC, lambda f: ("anc_mode", parse_anc_payload(f.payload))),
            (CommandId.READ_EQ, lambda f: ("eq_preset", parse_eq_preset_payload(f.payload))),
            (CommandId.READ_CUSTOM_EQ, lambda f: ("custom_eq", parse_custom_eq_payload(f.payload))),
            (CommandId.READ_ENHANCED_BASS, lambda f: ("enhanced_bass", parse_enhanced_bass_payload(f.payload))),
            (CommandId.READ_LOW_LATENCY, lambda f: ("low_latency", parse_bool_payload(f.payload))),
            (CommandId.READ_IN_EAR, lambda f: ("in_ear_detection", parse_bool_payload(f.payload))),
        )
        for cmd, parser in phase2_queries:
            if active_profile is not None and not active_profile.supports_command(cmd):
                logger.debug("Skipping unsupported %s for %s", cmd.name, active_profile.model_name)
                continue
            if not transport.is_connected:
                logger.debug("RFCOMM transport closed during Phase 2 refresh; aborting")
                self._close_transport()
                self._reset_disconnected_state()
                return self.state.snapshot()
            if (f := self._safe_query(transport, cmd, timeout=fast_timeout)) is not None:
                key, val = parser(f)
                if val is not None:
                    secondary[key] = val

        # TODO(verify-ear3): confirm READ_GESTURES opcode/stride on Ear (3) B173 hardware
        if (
            (active_profile is None or active_profile.supports_command(CommandId.READ_GESTURES))
            and transport.is_connected
            and (f := self._safe_query(transport, CommandId.READ_GESTURES, timeout=fast_timeout)) is not None
        ):
            logger.debug("Gestures RX payload: %s", f.payload.hex(" ").upper())
            gestures = parse_gestures_payload(f.payload)
            if gestures:
                secondary["gestures"] = tuple(gestures)

        return self.state.update(**secondary) if secondary else self.state.snapshot()

    def refresh_battery(self) -> DeviceState:
        transport = self._get_transport()
        if transport is None or not transport.is_connected:
            return self.state.snapshot()
        frame = self._safe_query(transport, CommandId.READ_BATTERY)
        if frame is None:
            return self.state.snapshot()
        merged, cached = self._merge_battery(parse_battery_payload(frame.payload))
        return self.state.update(battery=merged, case_battery_cached=cached)

    def _restore_saved_profile(self, address: str) -> None:
        transport = self._get_transport()
        if transport is None or not transport.is_connected:
            return
        cfg = self.config.load()
        saved: SavedDeviceProfile | None = cfg.get_device_profile(address)
        if saved is None or not saved.auto_restore:
            return

        steps = []
        if (anc := saved.parsed_anc_mode()) is not None:
            steps.append(("ANC", lambda m=anc: self.set_anc(m, persist=False)))
        if (preset := saved.parsed_eq_preset()) is not None:
            steps.append(("EQ preset", lambda p=preset: self.set_eq_preset(p, persist=False)))
        if (bands := saved.parsed_custom_eq()) is not None and saved.parsed_eq_preset() == EqPreset.CUSTOM:
            steps.append(("custom EQ", lambda b=bands: self.set_custom_eq(b.bass, b.mid, b.treble, persist=False)))
        if saved.enhanced_bass_enabled is not None:
            lvl = saved.enhanced_bass_level if saved.enhanced_bass_level is not None else 1
            en = saved.enhanced_bass_enabled
            steps.append(("Enhanced Bass", lambda e=en, l=lvl: self.set_enhanced_bass(enabled=e, level=l, persist=False)))
        if saved.low_latency is not None:
            ll = saved.low_latency
            steps.append(("low latency", lambda v=ll: self.set_low_latency(v, persist=False)))
        if saved.in_ear_detection is not None:
            ie = saved.in_ear_detection
            steps.append(("in-ear detection", lambda v=ie: self.set_in_ear(v, persist=False)))

        for label, action in steps:
            if not transport.is_connected:
                logger.debug("RFCOMM transport closed during auto-restore; stopping")
                return
            try:
                action()
            except RfcommTransportError as exc:
                logger.debug("Auto-restore %s aborted due to transport error: %s", label, exc)
                self._close_transport()
                self._reset_disconnected_state()
                return
            except TimeoutError as exc:
                logger.debug("Auto-restore %s timed out: %s", label, exc)

    # ------------------------------------------------------------------
    # Control actions
    # ------------------------------------------------------------------

    def set_anc(self, mode: AncMode, *, persist: bool = True) -> None:
        transport = self._require_transport()
        transport.send_command(CommandId.SET_ANC, build_anc_payload(mode))
        self.state.update(anc_mode=mode)
        if persist and (addr := self.state.snapshot().address):
            self.config.update_device_profile(addr, anc_mode=mode.name)

    def set_eq_preset(self, preset: EqPreset, *, persist: bool = True) -> None:
        transport = self._require_transport()
        transport.send_command(CommandId.SET_EQ, build_eq_preset_payload(preset))
        self.state.update(eq_preset=preset)
        if persist and (addr := self.state.snapshot().address):
            self.config.update_device_profile(addr, eq_preset=preset.name)

    def set_custom_eq(self, bass: float, mid: float, treble: float, *, persist: bool = True) -> None:
        transport = self._require_transport()
        transport.send_command(CommandId.SET_CUSTOM_EQ, build_custom_eq_payload(bass, mid, treble))
        bands = CustomEqBands(bass=bass, mid=mid, treble=treble)
        self.state.update(eq_preset=EqPreset.CUSTOM, custom_eq=bands)
        if persist and (addr := self.state.snapshot().address):
            self.config.update_device_profile(
                addr,
                eq_preset=EqPreset.CUSTOM.name,
                custom_eq=[bass, mid, treble],
            )

    def set_enhanced_bass(self, enabled: bool, level: int = 1, *, persist: bool = True) -> None:
        transport = self._require_transport()
        transport.send_command(CommandId.SET_ENHANCED_BASS, build_enhanced_bass_payload(enabled, level))
        self.state.update(enhanced_bass=EnhancedBassState(enabled=enabled, level=level if enabled else 0))
        if persist and (addr := self.state.snapshot().address):
            self.config.update_device_profile(
                addr,
                enhanced_bass_enabled=enabled,
                enhanced_bass_level=level,
            )

    def set_low_latency(self, enabled: bool, *, persist: bool = True) -> None:
        transport = self._require_transport()
        transport.send_command(CommandId.SET_LOW_LATENCY, build_bool_toggle_payload(enabled))
        self.state.update(low_latency=enabled)
        if persist and (addr := self.state.snapshot().address):
            self.config.update_device_profile(addr, low_latency=enabled)

    def set_in_ear(self, enabled: bool, *, persist: bool = True) -> None:
        transport = self._require_transport()
        transport.send_command(CommandId.SET_IN_EAR, build_bool_toggle_payload(enabled))
        self.state.update(in_ear_detection=enabled)
        if persist and (addr := self.state.snapshot().address):
            self.config.update_device_profile(addr, in_ear_detection=enabled)

    def find_buds(self, target: FindBudsTarget) -> None:
        transport = self._require_transport()
        transport.send_command(CommandId.FIND_MY_BUDS, build_find_buds_payload(target))

    def _save_gesture_local(self, side: GestureSide, trigger: GestureTrigger, action: int) -> None:
        current = list(self.state.snapshot().gestures)
        updated = [g for g in current if not (g.side == side and g.trigger == trigger)]
        updated.append(GestureConfig(side=side, trigger=trigger, action=action))
        self.state.update(gestures=tuple(updated))
        if addr := self.state.snapshot().address:
            cfg = self.config.load()
            profile = cfg.ensure_device_profile(addr)
            profile.gestures[f"{side.name}:{trigger.name}"] = int(action)
            cfg.last_device_address = addr.strip().upper()
            self.config.save(cfg)

    def set_gesture(self, side: GestureSide, trigger: GestureTrigger, action: int) -> None:
        profile = self.state.snapshot().profile
        if profile is not None and not profile.supports_command(CommandId.SET_GESTURE):
            self._save_gesture_local(side, trigger, action)
            raise NotImplementedError("Gesture update is not supported on this device yet.")
        transport = self._require_transport()
        try:
            transport.send_command(CommandId.SET_GESTURE, build_gesture_payload(side, trigger, action))
        except TimeoutError:
            self._save_gesture_local(side, trigger, action)
            raise
        self._save_gesture_local(side, trigger, action)

    def list_devices(self, only_nothing: bool = True) -> list[BluetoothDevice]:
        try:
            return self._device_lister() if only_nothing else list_bluez_devices(only_nothing=False)
        except Exception as exc:
            logger.debug("BlueZ device scan failed: %s", exc)
            return []

    def connect_device(self, address: str) -> None:
        self.preferred_address = address
        self._close_transport()
        self.trigger_reconnect()

    def set_color_variant(self, color: str | None, *, persist: bool = True) -> None:
        normalized = color.strip().lower() if color else None
        self.state.update(color_variant=normalized)
        if persist and (addr := self.state.snapshot().address):
            self.config.update_device_profile(addr, color_variant=normalized)

    def disconnect_device(self) -> None:
        self.preferred_address = None
        self._close_transport()
        self._reset_disconnected_state()

    def refresh_volume(self) -> None:
        address = self.state.snapshot().address
        if not address:
            return
        vol = get_sink_volume(address)
        if vol is not None:
            self.state.update(volume_percent=vol.percent, volume_muted=vol.muted)

    def set_volume(self, percent: int) -> bool:
        address = self.state.snapshot().address
        if not address:
            return False
        clamped = max(0, min(100, int(percent)))
        ok = set_sink_volume(address, clamped)
        if ok:
            self.state.update(volume_percent=clamped)
        return ok
