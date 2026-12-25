"""Settings view: Low Latency, In-Ear Detection, Find My Buds, Fit Test, and Device Info."""

from __future__ import annotations

import logging
import threading
from typing import Callable

from gi.repository import Adw, Gtk

from ...core.state import DeviceState
from ...protocol.commands import FindBudsTarget

logger = logging.getLogger(__name__)


def _run_async(fn: Callable[[], None]) -> None:
    threading.Thread(target=fn, daemon=True).start()


class SettingsView(Gtk.ScrolledWindow):
    """Device preferences, diagnostics, and hardware metadata view."""

    def __init__(self, service, on_toast: Callable[[str], None] | None = None) -> None:
        super().__init__(hexpand=True, vexpand=True)
        self.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self._service = service
        self._on_toast = on_toast
        self._updating = False

        clamp = Adw.Clamp(maximum_size=720, tightening_threshold=540)
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=20)
        root.set_margin_top(24)
        root.set_margin_bottom(28)
        root.set_margin_start(24)
        root.set_margin_end(24)
        clamp.set_child(root)
        self.set_child(clamp)

        # Appearance / Color Variant
        self._appearance_group = Adw.PreferencesGroup(title="Appearance")
        self._color_row = Adw.ComboRow(
            title="Device Finish",
            subtitle="Product image shown on Dashboard and My Devices",
        )
        self._color_keys: tuple[str, ...] = ()
        self._color_row.connect("notify::selected", self._on_color_selected)
        self._appearance_group.add(self._color_row)
        root.append(self._appearance_group)

        # Playback & Detection
        pref_group = Adw.PreferencesGroup(title="Features")
        self._low_latency_row = Adw.SwitchRow(
            title="Low Latency Mode",
            subtitle="Reduce audio delay for gaming and video",
        )
        self._low_latency_row.connect("notify::active", self._on_low_latency_toggled)
        pref_group.add(self._low_latency_row)

        self._in_ear_row = Adw.SwitchRow(
            title="In-Ear Detection",
            subtitle="Automatically pause when an earbud is removed",
        )
        self._in_ear_row.connect("notify::active", self._on_in_ear_toggled)
        pref_group.add(self._in_ear_row)

        self._tray_row = Adw.SwitchRow(
            title="Keep Running in Tray",
            subtitle="Closing the window hides NX to the system tray",
        )
        self._tray_row.set_active(self._service.config.load().keep_in_tray)
        self._tray_row.connect("notify::active", self._on_keep_in_tray_toggled)
        pref_group.add(self._tray_row)

        self._popup_row = Adw.SwitchRow(
            title="Show Connection Popup",
            subtitle="Display a brief battery HUD when earbuds connect",
        )
        self._popup_row.set_active(self._service.config.load().show_connection_popup)
        self._popup_row.connect("notify::active", self._on_popup_toggled)
        pref_group.add(self._popup_row)
        root.append(pref_group)

        # Find My Buds
        find_group = Adw.PreferencesGroup(
            title="Find My Buds",
            description="Play a loud ring tone on an earbud. Remove earbuds from your ears first.",
        )
        find_row = Adw.ActionRow(title="Ring Earbud")
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        box.set_valign(Gtk.Align.CENTER)

        self._ring_left = Gtk.Button(label="Left")
        self._ring_right = Gtk.Button(label="Right")
        self._ring_stop = Gtk.Button(label="Stop")
        self._ring_stop.add_css_class("destructive-action")

        self._ring_left.connect("clicked", lambda _b: self._trigger_find(FindBudsTarget.LEFT))
        self._ring_right.connect("clicked", lambda _b: self._trigger_find(FindBudsTarget.RIGHT))
        self._ring_stop.connect("clicked", lambda _b: self._trigger_find(FindBudsTarget.STOP))

        box.append(self._ring_left)
        box.append(self._ring_right)
        box.append(self._ring_stop)
        find_row.add_suffix(box)
        find_group.add(find_row)
        root.append(find_group)

        # Ear Tip Fit Test
        fit_group = Adw.PreferencesGroup(title="Diagnostics")
        self._fit_row = Adw.ActionRow(
            title="Ear Tip Fit Test",
            subtitle="Check seal quality for optimal ANC performance",
        )
        self._fit_btn = Gtk.Button(label="Run Test")
        self._fit_btn.set_valign(Gtk.Align.CENTER)
        self._fit_btn.connect("clicked", self._on_fit_test)
        self._fit_row.add_suffix(self._fit_btn)
        fit_group.add(self._fit_row)
        root.append(fit_group)

        # Device Info
        info_group = Adw.PreferencesGroup(title="Device Info")
        self._model_row = self._info_row(info_group, "Model")
        self._firmware_row = self._info_row(info_group, "Firmware")
        self._serial_row = self._info_row(info_group, "Serial")
        self._mac_row = self._info_row(info_group, "Bluetooth Address")
        root.append(info_group)

    @staticmethod
    def _info_row(group: Adw.PreferencesGroup, title: str) -> Adw.ActionRow:
        row = Adw.ActionRow(title=title)
        row.set_subtitle("--")
        row.add_css_class("property")
        group.add(row)
        return row

    def update_state(self, state: DeviceState) -> None:
        self._updating = True
        try:
            connected = state.is_connected
            flags = state.profile.settings if state.profile else None

            ll_ok = connected and (flags.low_latency if flags else True)
            self._low_latency_row.set_sensitive(ll_ok)
            if state.low_latency is not None:
                self._low_latency_row.set_active(state.low_latency)

            in_ear_ok = connected and (flags.in_ear_detection if flags else True)
            self._in_ear_row.set_sensitive(in_ear_ok)
            if state.in_ear_detection is not None:
                self._in_ear_row.set_active(state.in_ear_detection)

            find_ok = connected and (flags.find_my_buds if flags else True)
            self._ring_left.set_sensitive(find_ok)
            self._ring_right.set_sensitive(find_ok)
            self._ring_stop.set_sensitive(find_ok)

            fit_ok = connected and (flags.ear_tip_fit_test if flags else False)
            self._fit_row.set_sensitive(fit_ok)
            self._fit_btn.set_sensitive(fit_ok)

            # Color variant picker
            colors = state.profile.available_colors if state.profile else ()
            if colors != self._color_keys:
                self._color_keys = colors
                self._color_row.set_model(Gtk.StringList.new([c.title() for c in colors]))
            self._appearance_group.set_visible(len(colors) > 1)
            self._color_row.set_sensitive(connected and len(colors) > 1)
            if colors:
                active_color = (state.color_variant or colors[0]).lower()
                idx = colors.index(active_color) if active_color in colors else 0
                self._color_row.set_selected(idx)

            model_label = state.profile.model_name if state.profile else (state.device_name or "--")
            if state.model_id:
                model_label = f"{model_label} ({state.model_id})"
            self._model_row.set_subtitle(model_label)
            self._firmware_row.set_subtitle(state.firmware or "--")
            self._serial_row.set_subtitle(state.serial or "--")
            self._mac_row.set_subtitle(state.address or "--")
        finally:
            self._updating = False

    def _on_color_selected(self, row: Adw.ComboRow, _param) -> None:
        if self._updating or not self._color_keys:
            return
        idx = row.get_selected()
        if 0 <= idx < len(self._color_keys):
            self._service.set_color_variant(self._color_keys[idx])

    def _on_low_latency_toggled(self, row: Adw.SwitchRow, _param) -> None:
        if self._updating:
            return
        enabled = row.get_active()
        _run_async(lambda: self._call_safe(lambda: self._service.set_low_latency(enabled)))

    def _on_in_ear_toggled(self, row: Adw.SwitchRow, _param) -> None:
        if self._updating:
            return
        enabled = row.get_active()
        _run_async(lambda: self._call_safe(lambda: self._service.set_in_ear(enabled)))

    def _on_keep_in_tray_toggled(self, row: Adw.SwitchRow, _param) -> None:
        if self._updating:
            return
        self._service.config.set_keep_in_tray(row.get_active())

    def _on_popup_toggled(self, row: Adw.SwitchRow, _param) -> None:
        if self._updating:
            return
        self._service.config.set_show_connection_popup(row.get_active())

    def _trigger_find(self, target: FindBudsTarget) -> None:
        _run_async(lambda: self._call_safe(lambda: self._service.find_buds(target)))
        if self._on_toast:
            msg = "Stopped Find My Buds" if target == FindBudsTarget.STOP else f"Ringing {target.name.title()} earbud"
            self._on_toast(msg)

    def _on_fit_test(self, _btn: Gtk.Button) -> None:
        if self._on_toast:
            self._on_toast("Ear Tip Fit Test is not available for this device yet.")

    @staticmethod
    def _call_safe(fn: Callable[[], None]) -> None:
        try:
            fn()
        except Exception as exc:
            logger.debug("Settings action failed: %s", exc)
