"""Isolated GTK3 / AyatanaAppIndicator3 subprocess helper for NX system tray.

Running AppIndicator in a small subprocess avoids loading GTK 3 and GTK 4 into
the same Python process. Communication uses JSON lines over stdin/stdout.
"""

from __future__ import annotations

import json
import sys
import threading

import gi

gi.require_version("Gtk", "3.0")
try:
    gi.require_version("AyatanaAppIndicator3", "0.1")
    from gi.repository import AyatanaAppIndicator3 as AppIndicator
except (ValueError, ImportError):
    gi.require_version("AppIndicator3", "0.1")
    from gi.repository import AppIndicator3 as AppIndicator

from gi.repository import GLib, Gtk


def _emit(payload: dict) -> None:
    try:
        sys.stdout.write(json.dumps(payload) + "\n")
        sys.stdout.flush()
    except OSError:
        pass


class _TrayHelper:
    def __init__(self) -> None:
        self._indicator = AppIndicator.Indicator.new(
            "nx-companion",
            "audio-headphones-symbolic",
            AppIndicator.IndicatorCategory.HARDWARE,
        )
        self._indicator.set_status(AppIndicator.IndicatorStatus.ACTIVE)
        self._indicator.set_title("NX")

        self._menu = Gtk.Menu()
        self._updating = False

        self._header_item = Gtk.MenuItem(label="NX — Disconnected")
        self._header_item.set_sensitive(False)
        self._menu.append(self._header_item)
        self._menu.append(Gtk.SeparatorMenuItem())

        # ANC mode radio items
        self._anc_items: dict[str, Gtk.RadioMenuItem] = {}
        first_radio: Gtk.RadioMenuItem | None = None
        for key, label in (
            ("OFF", "ANC: Off"),
            ("TRANSPARENCY", "ANC: Transparency"),
            ("NC_HIGH", "ANC: Noise Cancelling"),
        ):
            item = Gtk.RadioMenuItem.new_with_label_from_widget(first_radio, label)
            if first_radio is None:
                first_radio = item
            item.connect("toggled", self._on_anc_toggled, key)
            self._anc_items[key] = item
            self._menu.append(item)

        # Quick EQ submenu
        eq_root = Gtk.MenuItem(label="Equalizer")
        eq_submenu = Gtk.Menu()
        self._eq_items: dict[str, Gtk.RadioMenuItem] = {}
        first_eq: Gtk.RadioMenuItem | None = None
        for key, label in (
            ("BALANCED", "Balanced"),
            ("VOICE", "Voice"),
            ("MORE_TREBLE", "More Treble"),
            ("MORE_BASS", "More Bass"),
            ("CUSTOM", "Custom"),
        ):
            item = Gtk.RadioMenuItem.new_with_label_from_widget(first_eq, label)
            if first_eq is None:
                first_eq = item
            item.connect("toggled", self._on_eq_toggled, key)
            self._eq_items[key] = item
            eq_submenu.append(item)
        eq_root.set_submenu(eq_submenu)
        self._menu.append(eq_root)

        self._menu.append(Gtk.SeparatorMenuItem())

        show_item = Gtk.MenuItem(label="Show NX")
        show_item.connect("activate", lambda _i: _emit({"event": "show"}))
        self._menu.append(show_item)

        quit_item = Gtk.MenuItem(label="Quit")
        quit_item.connect("activate", self._on_quit)
        self._menu.append(quit_item)

        self._menu.show_all()
        self._indicator.set_menu(self._menu)

    def _on_anc_toggled(self, item: Gtk.RadioMenuItem, key: str) -> None:
        if not self._updating and item.get_active():
            _emit({"event": "anc", "mode": key})

    def _on_eq_toggled(self, item: Gtk.RadioMenuItem, key: str) -> None:
        if not self._updating and item.get_active():
            _emit({"event": "eq", "preset": key})

    def _on_quit(self, _item: Gtk.MenuItem) -> None:
        _emit({"event": "quit"})
        Gtk.main_quit()

    def apply_state(self, data: dict) -> bool:
        self._updating = True
        try:
            header = str(data.get("header", "NX"))
            self._header_item.set_label(header)
            self._indicator.set_title(header)

            connected = bool(data.get("connected", False))
            anc = data.get("anc")
            for key, item in self._anc_items.items():
                item.set_sensitive(connected)
                if anc == key:
                    item.set_active(True)
                elif anc in ("NC_LOW", "NC_MID", "NC_ADAPTIVE") and key == "NC_HIGH":
                    item.set_active(True)

            eq = data.get("eq")
            for key, item in self._eq_items.items():
                item.set_sensitive(connected)
                if eq == key:
                    item.set_active(True)
        finally:
            self._updating = False
        return False


def _stdin_reader(helper: _TrayHelper) -> None:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        cmd = msg.get("cmd")
        if cmd == "quit":
            GLib.idle_add(Gtk.main_quit)
            return
        if cmd == "state":
            GLib.idle_add(helper.apply_state, msg)
    # Parent exited (EOF on stdin): exit cleanly.
    GLib.idle_add(Gtk.main_quit)


def main() -> int:
    helper = _TrayHelper()
    thread = threading.Thread(target=_stdin_reader, args=(helper,), daemon=True)
    thread.start()
    Gtk.main()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
