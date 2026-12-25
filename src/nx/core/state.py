"""Typed application state and thread-safe observer store for NX."""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass, replace
from enum import Enum
from typing import Any, Callable

from ..devices.base import DeviceCapabilities
from ..protocol.commands import (
    AncMode,
    BatteryStatus,
    CustomEqBands,
    EnhancedBassState,
    EqPreset,
    GestureConfig,
)

logger = logging.getLogger(__name__)

StateListener = Callable[["DeviceState"], None]


def classify_battery_level(level: int | None) -> str:
    """Classify a battery percentage into ``high``, ``mid``, ``low``, or ``unknown``.

    * ``>= 50%``: ``"high"`` (green)
    * ``30%–49%``: ``"mid"`` (yellow / amber)
    * ``< 30%``: ``"low"`` (red)
    """
    if level is None:
        return "unknown"
    if level >= 50:
        return "high"
    if level >= 30:
        return "mid"
    return "low"


class ConnectionStatus(str, Enum):
    """Lifecycle state of the active device connection."""

    DISCONNECTED = "disconnected"
    CONNECTING = "connecting"
    CONNECTED = "connected"
    RECONNECTING = "reconnecting"
    ERROR = "error"


@dataclass(frozen=True, slots=True)
class DeviceState:
    """Immutable snapshot of the active device's known state."""

    connection_status: ConnectionStatus = ConnectionStatus.DISCONNECTED
    error_message: str | None = None

    address: str | None = None
    device_name: str | None = None
    profile: DeviceCapabilities | None = None
    color_variant: str | None = None
    model_id: str | None = None
    firmware: str | None = None
    serial: str | None = None
    telemetry_warning: str | None = None

    battery: BatteryStatus = BatteryStatus()
    case_battery_cached: bool = False
    anc_mode: AncMode | None = None
    eq_preset: EqPreset | None = None
    custom_eq: CustomEqBands | None = None
    enhanced_bass: EnhancedBassState | None = None
    low_latency: bool | None = None
    in_ear_detection: bool | None = None
    gestures: tuple[GestureConfig, ...] = ()

    volume_percent: int | None = None
    volume_muted: bool | None = None

    @property
    def is_connected(self) -> bool:
        return self.connection_status == ConnectionStatus.CONNECTED


class StateStore:
    """Thread-safe holder for :class:`DeviceState` with observer callbacks.

    Listeners are invoked outside the internal lock so UI layers (such as
    GTK4 via ``GLib.idle_add``) can safely read snapshots or unsubscribe from
    within a callback without risking deadlocks.
    """

    def __init__(self, initial: DeviceState | None = None) -> None:
        self._lock = threading.Lock()
        self._state = initial if initial is not None else DeviceState()
        self._listeners: list[StateListener] = []

    def snapshot(self) -> DeviceState:
        """Return the current immutable :class:`DeviceState`."""
        with self._lock:
            return self._state

    def subscribe(self, listener: StateListener, *, emit_initial: bool = False) -> Callable[[], None]:
        """Register ``listener`` to receive state snapshots on every change.

        Returns an idempotent unsubscribe callable.
        """
        with self._lock:
            if listener not in self._listeners:
                self._listeners.append(listener)
            current = self._state

        if emit_initial:
            self._safe_notify(listener, current)

        def _unsubscribe() -> None:
            self.unsubscribe(listener)

        return _unsubscribe

    def unsubscribe(self, listener: StateListener) -> None:
        """Remove a previously registered listener if present."""
        with self._lock:
            try:
                self._listeners.remove(listener)
            except ValueError:
                pass

    def update(self, **changes: Any) -> DeviceState:
        """Apply field updates atomically and notify listeners if anything changed."""
        with self._lock:
            new_state = replace(self._state, **changes)
            if new_state == self._state:
                return self._state
            self._state = new_state
            listeners = tuple(self._listeners)

        for listener in listeners:
            self._safe_notify(listener, new_state)
        return new_state

    def set_state(self, state: DeviceState) -> DeviceState:
        """Replace the entire state snapshot and notify listeners if changed."""
        with self._lock:
            if state == self._state:
                return self._state
            self._state = state
            listeners = tuple(self._listeners)

        for listener in listeners:
            self._safe_notify(listener, state)
        return state

    @staticmethod
    def _safe_notify(listener: StateListener, state: DeviceState) -> None:
        try:
            listener(state)
        except Exception:
            logger.exception("Unhandled error in DeviceState listener %r", listener)
