"""Adw.Application entry point for the NX GTK4 desktop app.

Launch with::

    python3 -m nx.ui.app
    python3 -m nx.ui.app --demo
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
import threading
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GLib, Gtk

from ..core.service import DeviceService
from ..core.state import DeviceState
from ..protocol.commands import AncMode, EqPreset
from .demo import DemoDeviceService
from .popup import ConnectionPopup
from .tray import TrayController
from .window import NxWindow


def _load_stylesheet() -> None:
    css_path = Path(__file__).resolve().parent / "style.css"
    if not css_path.is_file():
        return
    display = Gdk.Display.get_default()
    if display is None:
        return
    provider = Gtk.CssProvider()
    provider.load_from_path(str(css_path))
    Gtk.StyleContext.add_provider_for_display(
        display,
        provider,
        Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
    )


class NxApplication(Adw.Application):
    """Main Libadwaita application managing window and device service lifecycle."""

    def __init__(self, *, demo_mode: bool = False) -> None:
        super().__init__(application_id="dev.nx.Companion")
        self._demo_mode = demo_mode
        self._service = DemoDeviceService() if demo_mode else DeviceService()
        self._window: NxWindow | None = None
        self._popup: ConnectionPopup | None = None
        self._quitting = False
        self._was_connected = False
        self._popup_shown_for_session = False
        self._tray = TrayController(
            on_show=lambda: GLib.idle_add(self._show_window),
            on_quit=lambda: GLib.idle_add(self._quit_app),
            on_anc=self._tray_set_anc,
            on_eq=self._tray_set_eq,
        )
        self._tray_unsub = None
        self._popup_unsub = None

    def should_hide_on_close(self) -> bool:
        if self._quitting:
            return False
        if not self._tray.is_available:
            return False
        return bool(self._service.config.load().keep_in_tray)

    def _show_window(self) -> bool:
        if self._window is not None:
            self._window.set_visible(True)
            self._window.present()
        return False

    def _handle_popup_state(self, state: DeviceState) -> None:
        if not state.is_connected:
            self._was_connected = False
            self._popup_shown_for_session = False
            return

        has_bud_battery = state.battery.left is not None or state.battery.right is not None
        if not self._popup_shown_for_session and has_bud_battery:
            self._popup_shown_for_session = True
            self._was_connected = True
            if self._service.config.load().show_connection_popup:
                GLib.idle_add(self._show_connection_popup, state)

    def _show_connection_popup(self, state: DeviceState) -> bool:
        if self._quitting:
            return False
        if self._popup is None:
            self._popup = ConnectionPopup(self)
        self._popup.show_for_state(state)
        return False

    def _quit_app(self) -> bool:
        self._quitting = True
        if self._popup is not None:
            self._popup.dismiss()
        self._tray.stop()
        self._service.stop()
        self.quit()
        return False

    def _tray_set_anc(self, mode: AncMode) -> None:
        threading.Thread(target=lambda: self._safe_tray_call(lambda: self._service.set_anc(mode)), daemon=True).start()

    def _tray_set_eq(self, preset: EqPreset) -> None:
        threading.Thread(target=lambda: self._safe_tray_call(lambda: self._service.set_eq_preset(preset)), daemon=True).start()

    @staticmethod
    def _safe_tray_call(fn) -> None:
        try:
            fn()
        except Exception:
            pass

    def do_startup(self) -> None:
        Adw.Application.do_startup(self)
        _load_stylesheet()
        if self._tray.start():
            self._tray_unsub = self._service.state.subscribe(self._tray.update_state, emit_initial=True)
        self._popup_unsub = self._service.state.subscribe(self._handle_popup_state, emit_initial=False)

    def do_activate(self) -> None:
        if self._window is None:
            self._window = NxWindow(self, self._service, demo_mode=self._demo_mode)
            if not self._demo_mode:
                self._service.start()
        self._window.set_visible(True)
        self._window.present()

    def do_shutdown(self) -> None:
        if self._popup_unsub is not None:
            self._popup_unsub()
            self._popup_unsub = None
        if self._popup is not None:
            self._popup.dismiss()
        if self._tray_unsub is not None:
            self._tray_unsub()
            self._tray_unsub = None
        self._tray.stop()
        self._service.stop()
        Adw.Application.do_shutdown(self)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="nx", description="NX companion app for Nothing audio devices.")
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Launch with in-memory mock Nothing Ear (3) state (no Bluetooth or config writes).",
    )
    args, remaining = parser.parse_known_args(argv)
    if os.environ.get("NX_DEBUG", "").strip().lower() in {"1", "true", "yes", "on"}:
        logging.basicConfig(
            level=logging.DEBUG,
            format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        )
    app = NxApplication(demo_mode=args.demo)
    return int(app.run([sys.argv[0], *remaining]))


if __name__ == "__main__":
    raise SystemExit(main())
