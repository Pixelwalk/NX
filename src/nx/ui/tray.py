"""System tray / menu-bar controller for NX.

Uses an isolated ``AyatanaAppIndicator3`` subprocess (:mod:`nx.ui._tray_helper`)
so GTK 3 and GTK 4 never share a process. Degrades cleanly when unavailable
(e.g., headless or tray-less desktops).
"""

from __future__ import annotations

import json
import logging
import subprocess
import sys
import threading
from typing import Callable

from ..core.state import DeviceState
from ..protocol.commands import AncMode, EqPreset

logger = logging.getLogger(__name__)


def _format_tray_header(state: DeviceState) -> str:
    if not state.is_connected:
        return "NX — Disconnected"
    parts = [state.device_name or "Nothing Audio"]
    bat = state.battery
    bat_parts = []
    if bat.left is not None:
        bat_parts.append(f"L {bat.left.level}%")
    if bat.right is not None:
        bat_parts.append(f"R {bat.right.level}%")
    if bat.case is not None:
        bat_parts.append(f"Case {bat.case.level}%")
    if bat_parts:
        parts.append(" · ".join(bat_parts))
    return " — ".join(parts)


class TrayController:
    """Manages the optional Linux system tray icon lifecycle and events."""

    def __init__(
        self,
        *,
        on_show: Callable[[], None],
        on_quit: Callable[[], None],
        on_anc: Callable[[AncMode], None],
        on_eq: Callable[[EqPreset], None],
    ) -> None:
        self._on_show = on_show
        self._on_quit = on_quit
        self._on_anc = on_anc
        self._on_eq = on_eq

        self._proc: subprocess.Popen[str] | None = None
        self._reader: threading.Thread | None = None
        self._lock = threading.Lock()

    @property
    def is_available(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def start(self) -> bool:
        """Spawn the tray helper subprocess. Returns True if running."""
        if self.is_available:
            return True
        try:
            proc = subprocess.Popen(
                [sys.executable, "-m", "nx.ui._tray_helper"],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                bufsize=1,
            )
        except OSError as exc:
            logger.debug("Tray helper unavailable: %s", exc)
            return False

        self._proc = proc
        self._reader = threading.Thread(target=self._read_events, args=(proc,), daemon=True)
        self._reader.start()
        return True

    def update_state(self, state: DeviceState) -> None:
        """Push latest battery / connection / ANC / EQ snapshot to the tray."""
        proc = self._proc
        if proc is None or proc.poll() is not None or proc.stdin is None:
            return
        payload = {
            "cmd": "state",
            "header": _format_tray_header(state),
            "connected": state.is_connected,
            "anc": state.anc_mode.name if state.anc_mode is not None else None,
            "eq": state.eq_preset.name if state.eq_preset is not None else None,
        }
        with self._lock:
            try:
                proc.stdin.write(json.dumps(payload) + "\n")
                proc.stdin.flush()
            except OSError:
                pass

    def stop(self) -> None:
        """Cleanly terminate the tray helper subprocess."""
        proc = self._proc
        self._proc = None
        if proc is None:
            return
        try:
            if proc.stdin and proc.poll() is None:
                proc.stdin.write(json.dumps({"cmd": "quit"}) + "\n")
                proc.stdin.flush()
        except OSError:
            pass
        try:
            proc.wait(timeout=1.5)
        except subprocess.TimeoutExpired:
            proc.terminate()
            try:
                proc.wait(timeout=1.0)
            except subprocess.TimeoutExpired:
                proc.kill()

    def _read_events(self, proc: subprocess.Popen[str]) -> None:
        if proc.stdout is None:
            return
        for line in proc.stdout:
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except json.JSONDecodeError:
                continue
            event = msg.get("event")
            if event == "show":
                self._on_show()
            elif event == "quit":
                self._on_quit()
            elif event == "anc":
                mode_name = msg.get("mode")
                if mode_name in AncMode.__members__:
                    self._on_anc(AncMode[mode_name])
            elif event == "eq":
                preset_name = msg.get("preset")
                if preset_name in EqPreset.__members__:
                    self._on_eq(EqPreset[preset_name])
