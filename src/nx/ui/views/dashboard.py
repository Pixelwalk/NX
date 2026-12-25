"""Dashboard view: product image, battery L/R/Case, ANC, quick EQ, bass, and volume."""

from __future__ import annotations

import logging
import threading
from typing import Callable

from gi.repository import Adw, Gtk

from ...core.state import DeviceState, classify_battery_level
from ...protocol.commands import AncMode, ComponentBattery, EqPreset

logger = logging.getLogger(__name__)

_ANC_PRIMARY: tuple[tuple[str, str, AncMode], ...] = (
    ("off", "Off", AncMode.OFF),
    ("transparency", "Transparency", AncMode.TRANSPARENCY),
    ("nc", "Noise Cancelling", AncMode.NOISE_CANCELLATION),
)

_ANC_LEVELS: tuple[tuple[str, str, AncMode], ...] = (
    ("low", "Low", AncMode.NC_LOW),
    ("mid", "Mid", AncMode.NC_MID),
    ("high", "High", AncMode.NC_HIGH),
    ("adaptive", "Adaptive", AncMode.NC_ADAPTIVE),
)

_QUICK_EQ: tuple[tuple[str, EqPreset], ...] = (
    ("Balanced", EqPreset.BALANCED),
    ("Voice", EqPreset.VOICE),
    ("More Treble", EqPreset.MORE_TREBLE),
    ("More Bass", EqPreset.MORE_BASS),
    ("Custom", EqPreset.CUSTOM),
)


def _run_async(fn: Callable[[], None]) -> None:
    threading.Thread(target=fn, daemon=True).start()


class _BatteryCard(Gtk.Box):
    def __init__(self, title: str) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.add_css_class("nx-battery-card")

        lbl = Gtk.Label(label=title.upper(), xalign=0.0)
        lbl.add_css_class("nx-battery-label")
        self.append(lbl)

        self._value = Gtk.Label(label="--", xalign=0.0)
        self._value.add_css_class("nx-battery-value")
        self.append(self._value)

        self._bar = Gtk.LevelBar(min_value=0.0, max_value=1.0, value=0.0)
        self._bar.set_hexpand(True)
        self.append(self._bar)

        self._sub = Gtk.Label(label="Not reported", xalign=0.0)
        self._sub.add_css_class("nx-battery-sub")
        self.append(self._sub)

    def set_battery(
        self,
        entry: ComponentBattery | None,
        *,
        missing_label: str = "Unavailable",
        cached: bool = False,
    ) -> None:
        for cls in ("nx-bat-high", "nx-bat-mid", "nx-bat-low"):
            self._value.remove_css_class(cls)
            self._bar.remove_css_class(cls)
        if entry is None:
            self._value.set_label("--")
            self._bar.set_value(0.0)
            self._sub.set_label(missing_label)
            return
        tier = classify_battery_level(entry.level)
        css_cls = f"nx-bat-{tier}" if tier != "unknown" else ""
        if css_cls:
            self._value.add_css_class(css_cls)
            self._bar.add_css_class(css_cls)
        self._value.set_label(f"{entry.level}%")
        self._bar.set_value(max(0.0, min(1.0, entry.level / 100.0)))
        if cached:
            self._sub.set_label("Last known · ⚡" if entry.charging else "Last known")
        else:
            self._sub.set_label("⚡ Charging" if entry.charging else "On battery")


class DashboardView(Gtk.ScrolledWindow):
    """Main overview screen for the active Nothing/CMF device."""

    def __init__(self, service, on_scan_requested: Callable[[], None]) -> None:
        super().__init__(hexpand=True, vexpand=True)
        self.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self._service = service
        self._on_scan_requested = on_scan_requested
        self._updating = False
        self._current_asset_path: str | None = None

        self._stack = Gtk.Stack()
        self._stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.set_child(self._stack)

        # Empty / disconnected state
        empty = Adw.StatusPage()
        empty.set_icon_name("audio-headphones-symbolic")
        empty.set_title("No Device Connected")
        empty.set_description(
            "Connect your Nothing or CMF earbuds over Bluetooth to view battery, "
            "Noise Control, and EQ settings."
        )
        scan_btn = Gtk.Button(label="Scan & Connect")
        scan_btn.add_css_class("suggested-action")
        scan_btn.add_css_class("pill")
        scan_btn.set_halign(Gtk.Align.CENTER)
        scan_btn.connect("clicked", lambda _b: self._on_scan_requested())
        empty.set_child(scan_btn)
        self._stack.add_named(empty, "empty")

        # Connected dashboard content
        clamp = Adw.Clamp(maximum_size=760, tightening_threshold=560)
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=20)
        root.set_margin_top(24)
        root.set_margin_bottom(28)
        root.set_margin_start(24)
        root.set_margin_end(24)
        clamp.set_child(root)
        self._stack.add_named(clamp, "content")

        # Hero card (product image + identity + battery cards)
        hero = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=24)
        hero.add_css_class("nx-hero-card")
        hero.set_valign(Gtk.Align.CENTER)

        self._picture = Gtk.Picture()
        self._picture.set_size_request(156, 156)
        self._picture.set_can_shrink(True)
        self._picture.set_content_fit(Gtk.ContentFit.CONTAIN)
        self._picture.set_cursor_from_name("pointer")
        self._picture.set_tooltip_text("Click to switch device finish")
        click = Gtk.GestureClick.new()
        click.connect("released", self._on_picture_clicked)
        self._picture.add_controller(click)
        hero.append(self._picture)

        hero_right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        hero_right.set_hexpand(True)
        hero_right.set_valign(Gtk.Align.CENTER)

        title_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._status_dot = Gtk.Label(label="●")
        self._status_dot.add_css_class("nx-dot-connected")
        self._title_lbl = Gtk.Label(label="Nothing Ear (3)", xalign=0.0)
        self._title_lbl.add_css_class("nx-product-title")
        title_row.append(self._title_lbl)
        title_row.append(self._status_dot)
        hero_right.append(title_row)

        self._subtitle_lbl = Gtk.Label(label="Connected", xalign=0.0)
        self._subtitle_lbl.add_css_class("nx-product-subtitle")
        hero_right.append(self._subtitle_lbl)

        bat_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self._bat_left = _BatteryCard("Left")
        self._bat_right = _BatteryCard("Right")
        self._bat_case = _BatteryCard("Case")
        bat_row.append(self._bat_left)
        bat_row.append(self._bat_right)
        bat_row.append(self._bat_case)
        hero_right.append(bat_row)

        hero.append(hero_right)
        root.append(hero)

        # Noise Control card
        anc_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        anc_card.add_css_class("nx-card")
        anc_hdr = Gtk.Label(label="NOISE CONTROL", xalign=0.0)
        anc_hdr.add_css_class("nx-section-title")
        anc_card.append(anc_hdr)

        self._anc_group = Adw.ToggleGroup()
        self._anc_group.set_homogeneous(True)
        for name, label, _mode in _ANC_PRIMARY:
            self._anc_group.add(Adw.Toggle(name=name, label=label))
        self._anc_group.connect("notify::active-name", self._on_anc_primary_changed)
        anc_card.append(self._anc_group)

        self._anc_level_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        level_lbl = Gtk.Label(label="Level", xalign=0.0)
        level_lbl.add_css_class("dim-label")
        self._anc_level_box.append(level_lbl)

        self._anc_level_group = Adw.ToggleGroup()
        self._anc_level_group.set_hexpand(True)
        self._anc_level_group.set_homogeneous(True)
        for name, label, _mode in _ANC_LEVELS:
            self._anc_level_group.add(Adw.Toggle(name=name, label=label))
        self._anc_level_group.connect("notify::active-name", self._on_anc_level_changed)
        self._anc_level_box.append(self._anc_level_group)
        anc_card.append(self._anc_level_box)
        root.append(anc_card)

        # Quick Equalizer card
        eq_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        eq_card.add_css_class("nx-card")
        eq_hdr = Gtk.Label(label="EQUALIZER", xalign=0.0)
        eq_hdr.add_css_class("nx-section-title")
        eq_card.append(eq_hdr)

        self._eq_flow = Gtk.FlowBox()
        self._eq_flow.set_selection_mode(Gtk.SelectionMode.NONE)
        self._eq_flow.set_column_spacing(8)
        self._eq_flow.set_row_spacing(8)
        self._eq_flow.set_max_children_per_line(5)
        self._eq_buttons: dict[EqPreset, Gtk.ToggleButton] = {}
        for label, preset in _QUICK_EQ:
            btn = Gtk.ToggleButton(label=label)
            btn.add_css_class("nx-chip")
            btn.connect("toggled", self._on_eq_chip_toggled, preset)
            self._eq_buttons[preset] = btn
            self._eq_flow.append(btn)
        eq_card.append(self._eq_flow)
        root.append(eq_card)

        # Enhanced Bass + Volume card
        audio_group = Adw.PreferencesGroup()
        self._bass_switch = Adw.SwitchRow(title="Enhanced Bass", subtitle="Boost low-end response")
        self._bass_switch.connect("notify::active", self._on_bass_toggled)
        audio_group.add(self._bass_switch)

        self._bass_row = Adw.ActionRow(title="Bass Level", subtitle="Intensity from 1 to 5")
        self._bass_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 1, 5, 1)
        self._bass_scale.set_size_request(180, -1)
        self._bass_scale.set_draw_value(True)
        self._bass_scale.set_value_pos(Gtk.PositionType.RIGHT)
        self._bass_scale.set_valign(Gtk.Align.CENTER)
        self._bass_scale.connect("value-changed", self._on_bass_level_changed)
        self._bass_row.add_suffix(self._bass_scale)
        audio_group.add(self._bass_row)

        self._vol_row = Adw.ActionRow(title="Output Volume", subtitle="PipeWire / PulseAudio Bluetooth sink")
        self._vol_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        self._vol_scale.set_size_request(180, -1)
        self._vol_scale.set_draw_value(True)
        self._vol_scale.set_value_pos(Gtk.PositionType.RIGHT)
        self._vol_scale.set_valign(Gtk.Align.CENTER)
        self._vol_scale.connect("value-changed", self._on_volume_changed)
        self._vol_row.add_suffix(self._vol_scale)
        audio_group.add(self._vol_row)

        root.append(audio_group)

    def update_state(self, state: DeviceState) -> None:
        self._updating = True
        try:
            if not state.is_connected:
                self._stack.set_visible_child_name("empty")
                return

            self._stack.set_visible_child_name("content")
            profile = state.profile

            name = state.device_name or (profile.model_name if profile else "Nothing Audio")
            self._title_lbl.set_label(name)
            sub_parts = ["Connected"]
            if state.firmware:
                sub_parts.append(f"FW {state.firmware}")
            if state.model_id:
                sub_parts.append(state.model_id)
            self._subtitle_lbl.set_label(" · ".join(sub_parts))

            # Product image (honoring saved color variant)
            if profile is not None:
                asset_path = profile.asset_path(state.color_variant)
                path_str = str(asset_path)
                if path_str != self._current_asset_path and asset_path.is_file():
                    self._picture.set_filename(path_str)
                    self._current_asset_path = path_str
                colors = profile.available_colors
                if len(colors) > 1:
                    active_color = (state.color_variant or colors[0]).title()
                    self._picture.set_tooltip_text(f"{active_color} — Click to switch finish")
                else:
                    self._picture.set_tooltip_text(None)

            # Battery (live readings only; do not show stale cached percentages)
            self._bat_left.set_battery(state.battery.left)
            self._bat_right.set_battery(state.battery.right)
            live_case = None if state.case_battery_cached else state.battery.case
            self._bat_case.set_battery(live_case, missing_label="Unavailable", cached=False)

            # ANC modes
            supported_anc = set(profile.anc_modes) if profile else set()
            anc_enabled = bool(supported_anc) if profile else True
            self._anc_group.set_sensitive(anc_enabled)
            has_levels = any(m in supported_anc for _, _, m in _ANC_LEVELS) if profile else True
            self._anc_level_box.set_visible(has_levels)

            if state.anc_mode is not None:
                if state.anc_mode == AncMode.OFF:
                    self._anc_group.set_active_name("off")
                    self._anc_level_box.set_sensitive(False)
                elif state.anc_mode == AncMode.TRANSPARENCY:
                    self._anc_group.set_active_name("transparency")
                    self._anc_level_box.set_sensitive(False)
                else:
                    self._anc_group.set_active_name("nc")
                    self._anc_level_box.set_sensitive(True)
                    for name, _label, mode in _ANC_LEVELS:
                        if state.anc_mode == mode:
                            self._anc_level_group.set_active_name(name)
                            break

            # EQ presets
            supported_eq = set(profile.eq_presets) if profile else set()
            for preset, btn in self._eq_buttons.items():
                btn.set_sensitive(not profile or preset in supported_eq)
                btn.set_active(state.eq_preset == preset)

            # Enhanced Bass
            bass_supported = profile.enhanced_bass_supported if profile else True
            max_level = max(1, profile.enhanced_bass_max_level) if (profile and bass_supported) else 5
            self._bass_switch.set_sensitive(bass_supported)
            self._bass_row.set_sensitive(bass_supported and bool(state.enhanced_bass and state.enhanced_bass.enabled))
            self._bass_scale.set_range(1, max_level)
            if state.enhanced_bass is not None:
                self._bass_switch.set_active(state.enhanced_bass.enabled)
                if state.enhanced_bass.level >= 1:
                    self._bass_scale.set_value(min(max_level, state.enhanced_bass.level))

            # Volume
            if state.volume_percent is not None:
                self._vol_row.set_sensitive(True)
                self._vol_scale.set_value(state.volume_percent)
            else:
                self._vol_row.set_sensitive(False)
        finally:
            self._updating = False

    def _on_picture_clicked(self, _gesture: Gtk.GestureClick, _n_press: int, _x: float, _y: float) -> None:
        state = self._service.state.snapshot()
        profile = state.profile
        if profile is None or len(profile.available_colors) < 2:
            return
        colors = profile.available_colors
        current = (state.color_variant or colors[0]).lower()
        try:
            next_idx = (colors.index(current) + 1) % len(colors)
        except ValueError:
            next_idx = 0
        self._service.set_color_variant(colors[next_idx])

    def _on_anc_primary_changed(self, group: Adw.ToggleGroup, _param) -> None:
        if self._updating:
            return
        name = group.get_active_name()
        mode_map = {"off": AncMode.OFF, "transparency": AncMode.TRANSPARENCY, "nc": AncMode.NC_HIGH}
        mode = mode_map.get(name)
        if mode is None:
            return
        if name == "nc":
            level_name = self._anc_level_group.get_active_name()
            for lname, _lbl, lmode in _ANC_LEVELS:
                if lname == level_name:
                    mode = lmode
                    break
        _run_async(lambda: self._call_safe(lambda: self._service.set_anc(mode)))

    def _on_anc_level_changed(self, group: Adw.ToggleGroup, _param) -> None:
        if self._updating:
            return
        name = group.get_active_name()
        for lname, _lbl, lmode in _ANC_LEVELS:
            if lname == name:
                _run_async(lambda m=lmode: self._call_safe(lambda: self._service.set_anc(m)))
                break

    def _on_eq_chip_toggled(self, btn: Gtk.ToggleButton, preset: EqPreset) -> None:
        if self._updating or not btn.get_active():
            return
        _run_async(lambda: self._call_safe(lambda: self._service.set_eq_preset(preset)))

    def _on_bass_toggled(self, row: Adw.SwitchRow, _param) -> None:
        if self._updating:
            return
        enabled = row.get_active()
        level = int(self._bass_scale.get_value())
        _run_async(lambda: self._call_safe(lambda: self._service.set_enhanced_bass(enabled, level)))

    def _on_bass_level_changed(self, scale: Gtk.Scale) -> None:
        if self._updating or not self._bass_switch.get_active():
            return
        level = int(round(scale.get_value()))
        _run_async(lambda: self._call_safe(lambda: self._service.set_enhanced_bass(True, level)))

    def _on_volume_changed(self, scale: Gtk.Scale) -> None:
        if self._updating:
            return
        val = int(round(scale.get_value()))
        _run_async(lambda: self._service.set_volume(val))

    @staticmethod
    def _call_safe(fn: Callable[[], None]) -> None:
        try:
            fn()
        except Exception as exc:
            logger.debug("Dashboard action failed: %s", exc)
