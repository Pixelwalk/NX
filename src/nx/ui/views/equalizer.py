"""Equalizer view: built-in presets, 3-band custom EQ, Enhanced Bass, and saved presets."""

from __future__ import annotations

import logging
import threading
from typing import Callable

from gi.repository import Adw, Gtk

from ...core.config import SavedEqPreset
from ...core.state import DeviceState
from ...protocol.commands import EqPreset

logger = logging.getLogger(__name__)

_BUILTIN_PRESETS: tuple[tuple[str, str, EqPreset], ...] = (
    ("Balanced", "Natural reference tuning", EqPreset.BALANCED),
    ("Voice", "Focused vocal clarity", EqPreset.VOICE),
    ("More Treble", "Crisper highs and detail", EqPreset.MORE_TREBLE),
    ("More Bass", "Deeper sub-bass punch", EqPreset.MORE_BASS),
)


def _run_async(fn: Callable[[], None]) -> None:
    threading.Thread(target=fn, daemon=True).start()


class EqualizerView(Gtk.ScrolledWindow):
    """Full equalizer tuning screen with persistent custom presets."""

    def __init__(self, service) -> None:
        super().__init__(hexpand=True, vexpand=True)
        self.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self._service = service
        self._updating = False

        clamp = Adw.Clamp(maximum_size=720, tightening_threshold=540)
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=20)
        root.set_margin_top(24)
        root.set_margin_bottom(28)
        root.set_margin_start(24)
        root.set_margin_end(24)
        clamp.set_child(root)
        self.set_child(clamp)

        # Built-in presets
        presets_group = Adw.PreferencesGroup(title="Built-in Presets")
        self._preset_checks: dict[EqPreset, Gtk.CheckButton] = {}
        first_check: Gtk.CheckButton | None = None
        for title, subtitle, preset in _BUILTIN_PRESETS:
            row = Adw.ActionRow(title=title, subtitle=subtitle)
            check = Gtk.CheckButton()
            if first_check is None:
                first_check = check
            else:
                check.set_group(first_check)
            check.connect("toggled", self._on_preset_selected, preset)
            row.add_prefix(check)
            row.set_activatable_widget(check)
            self._preset_checks[preset] = check
            presets_group.add(row)
        root.append(presets_group)

        # Custom 3-band EQ card
        custom_group = Adw.PreferencesGroup(
            title="Custom 3-Band EQ",
            description="Fine-tune Bass, Mid, and Treble gain (-6 to +6 dB).",
        )
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        card.add_css_class("nx-card")

        self._bass_scale, self._bass_lbl = self._build_band_row(card, "Bass")
        self._mid_scale, self._mid_lbl = self._build_band_row(card, "Mid")
        self._treble_scale, self._treble_lbl = self._build_band_row(card, "Treble")

        btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        btn_row.set_halign(Gtk.Align.END)
        reset_btn = Gtk.Button(label="Reset")
        reset_btn.connect("clicked", self._on_reset_bands)
        apply_btn = Gtk.Button(label="Apply Custom EQ")
        apply_btn.add_css_class("suggested-action")
        apply_btn.connect("clicked", self._on_apply_custom)
        btn_row.append(reset_btn)
        btn_row.append(apply_btn)
        card.append(btn_row)
        custom_group.add(card)
        root.append(custom_group)

        # Enhanced Bass
        bass_group = Adw.PreferencesGroup(title="Enhanced Bass")
        self._bass_switch = Adw.SwitchRow(title="Enable Enhanced Bass", subtitle="Hardware low-frequency boost")
        self._bass_switch.connect("notify::active", self._on_bass_toggled)
        bass_group.add(self._bass_switch)

        self._bass_level_row = Adw.ActionRow(title="Level")
        self._bass_level_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 1, 5, 1)
        self._bass_level_scale.set_size_request(200, -1)
        self._bass_level_scale.set_draw_value(True)
        self._bass_level_scale.set_value_pos(Gtk.PositionType.RIGHT)
        self._bass_level_scale.set_valign(Gtk.Align.CENTER)
        self._bass_level_scale.connect("value-changed", self._on_bass_level_changed)
        self._bass_level_row.add_suffix(self._bass_level_scale)
        bass_group.add(self._bass_level_row)
        root.append(bass_group)

        # Saved custom EQ presets (ConfigStore)
        saved_group = Adw.PreferencesGroup(
            title="Saved Custom Presets",
            description="Stored locally in your NX config file.",
        )
        save_row = Adw.EntryRow(title="New preset name")
        self._save_entry = save_row
        save_btn = Gtk.Button(label="Save")
        save_btn.set_valign(Gtk.Align.CENTER)
        save_btn.add_css_class("suggested-action")
        save_btn.connect("clicked", self._on_save_preset)
        save_row.add_suffix(save_btn)
        saved_group.add(save_row)

        self._saved_list_box = Gtk.ListBox()
        self._saved_list_box.set_selection_mode(Gtk.SelectionMode.NONE)
        self._saved_list_box.add_css_class("boxed-list")
        saved_group.add(self._saved_list_box)
        root.append(saved_group)

        self._reload_saved_presets()

    def _build_band_row(self, parent: Gtk.Box, label: str) -> tuple[Gtk.Scale, Gtk.Label]:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        name_lbl = Gtk.Label(label=label, xalign=0.0)
        name_lbl.set_size_request(64, -1)
        row.append(name_lbl)

        scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, -6.0, 6.0, 0.5)
        scale.set_hexpand(True)
        scale.set_draw_value(False)
        scale.add_mark(0.0, Gtk.PositionType.BOTTOM, "0")
        row.append(scale)

        val_lbl = Gtk.Label(label="0.0 dB", xalign=1.0)
        val_lbl.add_css_class("nx-eq-band-value")
        row.append(val_lbl)

        scale.connect("value-changed", lambda s, lbl=val_lbl: lbl.set_label(f"{s.get_value():+.1f} dB"))
        parent.append(row)
        return scale, val_lbl

    def update_state(self, state: DeviceState) -> None:
        self._updating = True
        try:
            connected = state.is_connected
            profile = state.profile
            supported_eq = set(profile.eq_presets) if profile else set()

            for preset, check in self._preset_checks.items():
                check.get_parent()
                check.set_sensitive(connected and (not profile or preset in supported_eq))
                if state.eq_preset == preset:
                    check.set_active(True)

            if state.custom_eq is not None:
                self._bass_scale.set_value(state.custom_eq.bass)
                self._mid_scale.set_value(state.custom_eq.mid)
                self._treble_scale.set_value(state.custom_eq.treble)

            bass_ok = connected and (profile.enhanced_bass_supported if profile else True)
            max_lvl = max(1, profile.enhanced_bass_max_level) if profile else 5
            self._bass_switch.set_sensitive(bass_ok)
            self._bass_level_scale.set_range(1, max_lvl)
            if state.enhanced_bass is not None:
                self._bass_switch.set_active(state.enhanced_bass.enabled)
                self._bass_level_row.set_sensitive(bass_ok and state.enhanced_bass.enabled)
                if state.enhanced_bass.level >= 1:
                    self._bass_level_scale.set_value(min(max_lvl, state.enhanced_bass.level))
            else:
                self._bass_level_row.set_sensitive(False)
        finally:
            self._updating = False

    def _reload_saved_presets(self) -> None:
        while (child := self._saved_list_box.get_first_child()) is not None:
            self._saved_list_box.remove(child)

        presets = self._service.config.load().custom_eq_presets
        if not presets:
            empty_row = Adw.ActionRow(
                title="No saved presets yet",
                subtitle="Adjust the sliders above and enter a name to save.",
            )
            self._saved_list_box.append(empty_row)
            return

        for preset in presets.values():
            row = Adw.ActionRow(
                title=preset.name,
                subtitle=f"Bass {preset.bass:+.1f} dB · Mid {preset.mid:+.1f} dB · Treble {preset.treble:+.1f} dB",
            )
            load_btn = Gtk.Button(label="Apply")
            load_btn.set_valign(Gtk.Align.CENTER)
            load_btn.connect("clicked", self._on_load_saved_preset, preset)

            del_btn = Gtk.Button(icon_name="user-trash-symbolic")
            del_btn.add_css_class("flat")
            del_btn.set_valign(Gtk.Align.CENTER)
            del_btn.set_tooltip_text(f"Delete {preset.name}")
            del_btn.connect("clicked", self._on_delete_saved_preset, preset.name)

            row.add_suffix(load_btn)
            row.add_suffix(del_btn)
            self._saved_list_box.append(row)

    def _on_preset_selected(self, btn: Gtk.CheckButton, preset: EqPreset) -> None:
        if self._updating or not btn.get_active():
            return
        _run_async(lambda: self._call_safe(lambda: self._service.set_eq_preset(preset)))

    def _on_reset_bands(self, _btn: Gtk.Button) -> None:
        self._bass_scale.set_value(0.0)
        self._mid_scale.set_value(0.0)
        self._treble_scale.set_value(0.0)

    def _on_apply_custom(self, _btn: Gtk.Button) -> None:
        b = round(self._bass_scale.get_value(), 1)
        m = round(self._mid_scale.get_value(), 1)
        t = round(self._treble_scale.get_value(), 1)
        _run_async(lambda: self._call_safe(lambda: self._service.set_custom_eq(b, m, t)))

    def _on_bass_toggled(self, row: Adw.SwitchRow, _param) -> None:
        if self._updating:
            return
        enabled = row.get_active()
        level = int(round(self._bass_level_scale.get_value()))
        _run_async(lambda: self._call_safe(lambda: self._service.set_enhanced_bass(enabled, level)))

    def _on_bass_level_changed(self, scale: Gtk.Scale) -> None:
        if self._updating or not self._bass_switch.get_active():
            return
        level = int(round(scale.get_value()))
        _run_async(lambda: self._call_safe(lambda: self._service.set_enhanced_bass(True, level)))

    def _on_save_preset(self, _btn: Gtk.Button) -> None:
        name = self._save_entry.get_text().strip()
        if not name:
            return
        preset = SavedEqPreset(
            name=name,
            bass=round(self._bass_scale.get_value(), 1),
            mid=round(self._mid_scale.get_value(), 1),
            treble=round(self._treble_scale.get_value(), 1),
        )
        self._service.config.save_custom_eq_preset(preset)
        self._save_entry.set_text("")
        self._reload_saved_presets()

    def _on_load_saved_preset(self, _btn: Gtk.Button, preset: SavedEqPreset) -> None:
        self._bass_scale.set_value(preset.bass)
        self._mid_scale.set_value(preset.mid)
        self._treble_scale.set_value(preset.treble)
        _run_async(lambda: self._call_safe(lambda: self._service.set_custom_eq(preset.bass, preset.mid, preset.treble)))

    def _on_delete_saved_preset(self, _btn: Gtk.Button, name: str) -> None:
        self._service.config.delete_custom_eq_preset(name)
        self._reload_saved_presets()

    @staticmethod
    def _call_safe(fn: Callable[[], None]) -> None:
        try:
            fn()
        except Exception as exc:
            logger.debug("Equalizer action failed: %s", exc)
