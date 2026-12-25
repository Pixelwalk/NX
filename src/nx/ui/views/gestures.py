"""Gesture Controls view: per-earbud bindings for slots declared by DeviceCapabilities."""

from __future__ import annotations

import logging
import threading
from typing import Callable

from gi.repository import Adw, GLib, Gtk

from ...core.state import DeviceState
from ...protocol.commands import GestureAction, GestureSide, GestureTrigger

logger = logging.getLogger(__name__)

_TRIGGER_LABELS: dict[GestureTrigger, str] = {
    GestureTrigger.DOUBLE_PINCH: "Double Pinch",
    GestureTrigger.TRIPLE_PINCH: "Triple Pinch",
    GestureTrigger.PINCH_AND_HOLD: "Press & Hold",
    GestureTrigger.DOUBLE_PINCH_AND_HOLD: "Double Pinch & Hold",
}

_ACTION_OPTIONS: tuple[tuple[str, GestureAction], ...] = (
    ("No Action", GestureAction.NONE),
    ("Noise Control", GestureAction.NOISE_CONTROL),
    ("Skip Forward", GestureAction.SKIP_FORWARD),
    ("Skip Back", GestureAction.SKIP_BACK),
    ("Volume Up", GestureAction.VOLUME_UP),
    ("Volume Down", GestureAction.VOLUME_DOWN),
    ("Voice Assistant", GestureAction.VOICE_ASSISTANT),
)


def _run_async(fn: Callable[[], None]) -> None:
    threading.Thread(target=fn, daemon=True).start()


class GesturesView(Gtk.ScrolledWindow):
    """Per-earbud (Left / Right) gesture customization screen."""

    def __init__(self, service, on_toast: Callable[[str], None] | None = None) -> None:
        super().__init__(hexpand=True, vexpand=True)
        self.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self._service = service
        self._on_toast = on_toast
        self._updating = False

        clamp = Adw.Clamp(maximum_size=720, tightening_threshold=540)
        self._root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=20)
        self._root.set_margin_top(24)
        self._root.set_margin_bottom(28)
        self._root.set_margin_start(24)
        self._root.set_margin_end(24)
        clamp.set_child(self._root)
        self.set_child(clamp)

        self._slots_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=20)
        self._root.append(self._slots_box)

        self._rows: dict[tuple[GestureSide, GestureTrigger], Adw.ComboRow] = {}
        self._rendered_slots: tuple[GestureTrigger, ...] | None = None
        self._action_model = Gtk.StringList.new([label for label, _act in _ACTION_OPTIONS])

        self._build_slots(
            (
                GestureTrigger.DOUBLE_PINCH,
                GestureTrigger.TRIPLE_PINCH,
                GestureTrigger.PINCH_AND_HOLD,
                GestureTrigger.DOUBLE_PINCH_AND_HOLD,
            )
        )

    def _build_slots(self, slots: tuple[GestureTrigger, ...]) -> None:
        while (child := self._slots_box.get_first_child()) is not None:
            self._slots_box.remove(child)
        self._rows.clear()
        self._rendered_slots = slots

        for side, title in ((GestureSide.LEFT, "Left Earbud"), (GestureSide.RIGHT, "Right Earbud")):
            group = Adw.PreferencesGroup(title=title)
            for trigger in slots:
                row = Adw.ComboRow(title=_TRIGGER_LABELS.get(trigger, trigger.name))
                row.set_model(self._action_model)
                row.connect("notify::selected", self._on_binding_changed, side, trigger)
                group.add(row)
                self._rows[(side, trigger)] = row
            self._slots_box.append(group)

    def update_state(self, state: DeviceState) -> None:
        self._updating = True
        try:
            slots = (
                state.profile.gesture_slots
                if state.profile and state.profile.gesture_slots
                else self._rendered_slots or ()
            )
            if slots != self._rendered_slots and slots:
                self._build_slots(slots)

            bindings = {(g.side, g.trigger): g.action for g in state.gestures}
            enabled = state.is_connected

            for (side, trigger), row in self._rows.items():
                row.set_sensitive(enabled)
                action_val = bindings.get((side, trigger), int(GestureAction.NONE))
                selected_idx = 0
                for idx, (_lbl, act) in enumerate(_ACTION_OPTIONS):
                    if int(act) == action_val:
                        selected_idx = idx
                        break
                row.set_selected(selected_idx)
        finally:
            self._updating = False

    def _on_binding_changed(self, row: Adw.ComboRow, _param, side: GestureSide, trigger: GestureTrigger) -> None:
        if self._updating:
            return
        idx = row.get_selected()
        if 0 <= idx < len(_ACTION_OPTIONS):
            action = int(_ACTION_OPTIONS[idx][1])
            _run_async(lambda: self._call_safe(lambda: self._service.set_gesture(side, trigger, action)))

    def _call_safe(self, fn: Callable[[], None]) -> None:
        try:
            fn()
        except NotImplementedError:
            # Expected when firmware gesture writes are unsupported; saved locally already.
            pass
        except TimeoutError:
            if self._on_toast:
                GLib.idle_add(self._on_toast, "Gesture update timed out. Saved locally.")
        except Exception as exc:
            logger.debug("Gesture update failed: %s", exc)
