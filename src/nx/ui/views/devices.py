"""My Devices view: paired/discovered BlueZ Nothing/CMF devices and auto-restore."""

from __future__ import annotations

import logging
import threading

from gi.repository import Adw, GLib, Gtk

from ...core.state import DeviceState
from ...devices.registry import resolve_device_profile
from ...protocol.transport import BluetoothDevice

logger = logging.getLogger(__name__)


class DevicesView(Gtk.ScrolledWindow):
    """Lists paired Nothing/CMF Bluetooth devices with connect and auto-restore controls."""

    def __init__(self, service) -> None:
        super().__init__(hexpand=True, vexpand=True)
        self.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self._service = service
        self._last_state: DeviceState | None = None
        self._last_devices: list[BluetoothDevice] = []
        self._last_render_key: tuple[bool, str | None, str | None] | None = None

        clamp = Adw.Clamp(maximum_size=720, tightening_threshold=540)
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=20)
        root.set_margin_top(24)
        root.set_margin_bottom(28)
        root.set_margin_start(24)
        root.set_margin_end(24)
        clamp.set_child(root)
        self.set_child(clamp)

        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        title = Gtk.Label(label="Paired Nothing & CMF Devices", xalign=0.0)
        title.add_css_class("heading")
        title.set_hexpand(True)
        header.append(title)

        self._refresh_btn = Gtk.Button(label="Scan")
        self._refresh_btn.set_icon_name("view-refresh-symbolic")
        self._refresh_btn.connect("clicked", lambda _b: self.refresh_devices())
        header.append(self._refresh_btn)
        root.append(header)

        self._list_box = Gtk.ListBox()
        self._list_box.set_selection_mode(Gtk.SelectionMode.NONE)
        self._list_box.add_css_class("boxed-list")
        root.append(self._list_box)

        self.refresh_devices()

    def update_state(self, state: DeviceState) -> None:
        self._last_state = state
        render_key = (state.is_connected, state.address, state.color_variant)
        if self._last_devices and render_key != self._last_render_key:
            self._last_render_key = render_key
            self._populate_devices(self._last_devices)

    def refresh_devices(self) -> None:
        self._refresh_btn.set_sensitive(False)

        def _scan() -> None:
            devices = self._service.list_devices(only_nothing=True)
            GLib.idle_add(self._populate_devices, devices)

        threading.Thread(target=_scan, daemon=True).start()

    def _populate_devices(self, devices: list[BluetoothDevice]) -> bool:
        self._refresh_btn.set_sensitive(True)
        self._last_devices = list(devices)
        if self._last_state is not None:
            self._last_render_key = (
                self._last_state.is_connected,
                self._last_state.address,
                self._last_state.color_variant,
            )
        while (child := self._list_box.get_first_child()) is not None:
            self._list_box.remove(child)

        if not devices:
            empty = Adw.ActionRow(
                title="No Nothing or CMF devices found",
                subtitle="Pair your earbuds in system Bluetooth settings and click Scan.",
            )
            self._list_box.append(empty)
            return False

        cfg = self._service.config.load()
        active_addr = self._last_state.address if self._last_state else None
        active_connected = bool(self._last_state and self._last_state.is_connected)

        for dev in devices:
            is_active = active_connected and active_addr and active_addr.upper() == dev.address.upper()
            status = "Connected" if is_active else ("Paired" if dev.paired else "Discovered")
            row = Adw.ActionRow(title=dev.display_name, subtitle=f"{dev.address} · {status}")

            saved = cfg.get_device_profile(dev.address)
            color = (
                self._last_state.color_variant
                if (is_active and self._last_state and self._last_state.color_variant)
                else (saved.color_variant if saved else None)
            )
            profile = resolve_device_profile(device_name=dev.display_name)
            if profile is not None and profile.asset_path(color).is_file():
                thumb = Gtk.Picture.new_for_filename(str(profile.asset_path(color)))
                thumb.set_size_request(44, 44)
                thumb.set_can_shrink(True)
                thumb.set_content_fit(Gtk.ContentFit.CONTAIN)
                row.add_prefix(thumb)
            else:
                icon = Gtk.Image.new_from_icon_name("audio-headphones-symbolic")
                row.add_prefix(icon)

            auto_toggle = Gtk.Switch(valign=Gtk.Align.CENTER)
            auto_toggle.set_active(saved.auto_restore if saved else True)
            auto_toggle.set_tooltip_text("Auto-restore saved settings on reconnect")
            auto_toggle.connect("notify::active", self._on_auto_restore_toggled, dev.address)

            auto_lbl = Gtk.Label(label="Auto-restore")
            auto_lbl.add_css_class("dim-label")
            row.add_suffix(auto_lbl)
            row.add_suffix(auto_toggle)

            if is_active:
                btn = Gtk.Button(label="Disconnect")
                btn.set_valign(Gtk.Align.CENTER)
                btn.connect("clicked", lambda _b: self._service.disconnect_device())
            else:
                btn = Gtk.Button(label="Connect")
                btn.add_css_class("suggested-action")
                btn.set_valign(Gtk.Align.CENTER)
                btn.connect("clicked", lambda _b, addr=dev.address: self._service.connect_device(addr))
            row.add_suffix(btn)

            self._list_box.append(row)
        return False

    def _on_auto_restore_toggled(self, switch: Gtk.Switch, _param, address: str) -> None:
        self._service.config.update_device_profile(address, auto_restore=switch.get_active())
