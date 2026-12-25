"""Compact, always-on-top connection popup HUD for NX (layer-shell + fallback).

Prefers ``gtk4-layer-shell`` (``Layer.OVERLAY``, non-focus-stealing) when
installed and supported by the Wayland compositor. On compositors without
layer-shell support (such as GNOME Wayland), falls back cleanly to a native
desktop notification via ``notify-send`` (if available) plus the minimal
non-focus-stealing ``Adw.Window`` HUD.
"""

from __future__ import annotations

import ctypes
import logging
import shutil
import subprocess

from gi.repository import Adw, GLib, Gtk

from .. import get_app_icon_path
from ..core.state import DeviceState, classify_battery_level
from ..protocol.commands import ComponentBattery

logger = logging.getLogger(__name__)

AUTO_DISMISS_MS = 2500


def _load_layer_shell():
    """Return the ``Gtk4LayerShell`` GI module if available, else ``None``."""
    try:
        ctypes.CDLL("libgtk4-layer-shell.so")
    except OSError:
        return None
    try:
        import gi

        gi.require_version("Gtk4LayerShell", "1.0")
        from gi.repository import Gtk4LayerShell

        return Gtk4LayerShell
    except (ValueError, ImportError):
        return None


def _send_desktop_notification(state: DeviceState) -> bool:
    """Send an always-on-top OS notification via ``notify-send`` as fallback."""
    notify_send = shutil.which("notify-send")
    if not notify_send:
        return False
    profile = state.profile
    title = state.device_name or (profile.model_name if profile else "Nothing Audio")
    parts = []
    if state.battery.left is not None:
        bolt = "⚡" if state.battery.left.charging else ""
        parts.append(f"L {state.battery.left.level}%{bolt}")
    if state.battery.right is not None:
        bolt = "⚡" if state.battery.right.charging else ""
        parts.append(f"R {state.battery.right.level}%{bolt}")
    if state.battery.case is not None:
        bolt = "⚡" if state.battery.case.charging else ""
        suffix = " (last known)" if state.case_battery_cached else ""
        parts.append(f"Case {state.battery.case.level}%{bolt}{suffix}")
    body = " · ".join(parts) if parts else "Connected"

    cmd = [notify_send, "--app-name=NX", f"--expire-time={AUTO_DISMISS_MS}"]
    icon_path = None
    if profile is not None:
        asset = profile.asset_path(state.color_variant)
        if asset.is_file():
            icon_path = asset
    if icon_path is None:
        icon_path = get_app_icon_path()
    if icon_path is not None:
        cmd.extend(["--icon", str(icon_path)])
    cmd.extend([title, body])
    try:
        subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except OSError as exc:
        logger.debug("notify-send fallback failed: %s", exc)
        return False


class ConnectionPopup(Adw.Window):
    """Minimal monochrome floating HUD shown once on device connect."""

    def __init__(self, app: Adw.Application) -> None:
        super().__init__(application=app)
        self.set_decorated(False)
        self.set_resizable(False)
        self.set_focusable(False)
        self.set_default_size(340, -1)
        self.set_title("NX Connected")
        self.add_css_class("nx-popup-window")

        self._layer_shell_active = False
        layer_shell = _load_layer_shell()
        if layer_shell is not None:
            try:
                if layer_shell.is_supported():
                    layer_shell.init_for_window(self)
                    layer_shell.set_layer(self, layer_shell.Layer.OVERLAY)
                    layer_shell.set_keyboard_mode(self, layer_shell.KeyboardMode.NONE)
                    layer_shell.set_anchor(self, layer_shell.Edge.TOP, True)
                    layer_shell.set_anchor(self, layer_shell.Edge.RIGHT, True)
                    layer_shell.set_margin(self, layer_shell.Edge.TOP, 18)
                    layer_shell.set_margin(self, layer_shell.Edge.RIGHT, 18)
                    self._layer_shell_active = True
            except Exception as exc:
                logger.debug("gtk4-layer-shell init failed: %s", exc)

        self._dismiss_source_id: int | None = None

        card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        card.add_css_class("nx-popup-card")
        card.set_valign(Gtk.Align.CENTER)

        click = Gtk.GestureClick.new()
        click.connect("released", lambda _g, _n, _x, _y: self.dismiss())
        card.add_controller(click)

        self._picture = Gtk.Picture()
        self._picture.set_size_request(84, 84)
        self._picture.set_can_shrink(True)
        self._picture.set_content_fit(Gtk.ContentFit.CONTAIN)
        card.append(self._picture)

        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        right.set_hexpand(True)
        right.set_valign(Gtk.Align.CENTER)

        self._title_lbl = Gtk.Label(label="Nothing Ear (3)", xalign=0.0)
        self._title_lbl.add_css_class("nx-popup-title")
        right.append(self._title_lbl)

        self._subtitle_lbl = Gtk.Label(label="● Connected", xalign=0.0)
        self._subtitle_lbl.add_css_class("nx-popup-subtitle")
        right.append(self._subtitle_lbl)

        bat_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        self._left_lbl = Gtk.Label(label="L --", xalign=0.0)
        self._right_lbl = Gtk.Label(label="R --", xalign=0.0)
        self._case_lbl = Gtk.Label(label="Case --", xalign=0.0)
        for lbl in (self._left_lbl, self._right_lbl, self._case_lbl):
            lbl.add_css_class("nx-popup-battery")
            bat_row.append(lbl)
        right.append(bat_row)

        card.append(right)
        self.set_content(card)

    @staticmethod
    def _apply_bat_label(lbl: Gtk.Label, prefix: str, entry: ComponentBattery | None, *, cached: bool = False) -> None:
        for cls in ("nx-bat-high", "nx-bat-mid", "nx-bat-low"):
            lbl.remove_css_class(cls)
        if entry is None:
            lbl.set_label(f"{prefix} --")
            return
        tier = classify_battery_level(entry.level)
        if tier != "unknown":
            lbl.add_css_class(f"nx-bat-{tier}")
        bolt = "⚡" if entry.charging else ""
        suffix = "*" if cached else ""
        lbl.set_label(f"{prefix} {entry.level}%{bolt}{suffix}")

    def show_for_state(self, state: DeviceState, *, auto_dismiss_ms: int = AUTO_DISMISS_MS) -> None:
        """Show overlay HUD (or native notification fallback if layer-shell is unavailable)."""
        if not self._layer_shell_active and _send_desktop_notification(state):
            return

        profile = state.profile
        name = state.device_name or (profile.model_name if profile else "Nothing Audio")
        self._title_lbl.set_label(name)

        if profile is not None:
            asset_path = profile.asset_path(state.color_variant)
            if asset_path.is_file():
                self._picture.set_filename(str(asset_path))

        self._apply_bat_label(self._left_lbl, "L", state.battery.left)
        self._apply_bat_label(self._right_lbl, "R", state.battery.right)
        self._apply_bat_label(self._case_lbl, "Case", state.battery.case, cached=state.case_battery_cached)

        if state.case_battery_cached and state.battery.case is not None:
            self._subtitle_lbl.set_label("● Connected · *last known case")
        else:
            self._subtitle_lbl.set_label("● Connected")

        self._cancel_timer()
        self.set_visible(True)
        self.present()
        self._dismiss_source_id = GLib.timeout_add(auto_dismiss_ms, self._on_timeout)

    def dismiss(self) -> None:
        """Hide the popup immediately and cancel any pending auto-dismiss timer."""
        self._cancel_timer()
        self.set_visible(False)

    def _cancel_timer(self) -> None:
        if self._dismiss_source_id is not None:
            GLib.source_remove(self._dismiss_source_id)
            self._dismiss_source_id = None

    def _on_timeout(self) -> bool:
        self._dismiss_source_id = None
        self.set_visible(False)
        return False
