"""Main Adw.ApplicationWindow for NX using Adw.NavigationSplitView."""

from __future__ import annotations

import threading

from gi.repository import Adw, GLib, Gtk

from ..core.state import DeviceState
from .views import DashboardView, DevicesView, EqualizerView, GesturesView, SettingsView

_NAV_ITEMS: tuple[tuple[str, str, str], ...] = (
    ("dashboard", "Dashboard", "audio-headphones-symbolic"),
    ("equalizer", "Equalizer", "audio-speakers-symbolic"),
    ("gestures", "Gesture Controls", "input-touchpad-symbolic"),
    ("devices", "My Devices", "bluetooth-active-symbolic"),
    ("settings", "Settings", "emblem-system-symbolic"),
)


class NxWindow(Adw.ApplicationWindow):
    """Primary desktop window hosting sidebar navigation and all 5 views."""

    def __init__(self, app: Adw.Application, service, *, demo_mode: bool = False) -> None:
        super().__init__(application=app, title="NX")
        self.set_icon_name("nx")
        self.set_default_size(980, 680)
        self.set_size_request(680, 480)

        self._service = service
        self._demo_mode = demo_mode
        self._unsubscribe = None
        self._last_toast_warning: str | None = None

        self._toast_overlay = Adw.ToastOverlay()
        self.set_content(self._toast_overlay)

        self._split_view = Adw.NavigationSplitView()
        self._toast_overlay.set_child(self._split_view)

        # ---------------- Sidebar ----------------
        sidebar_toolbar = Adw.ToolbarView()
        sidebar_header = Adw.HeaderBar()
        brand_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        brand_lbl = Gtk.Label(label="NX")
        brand_lbl.add_css_class("nx-brand-title")
        brand_box.append(brand_lbl)
        if demo_mode:
            badge = Gtk.Label(label="DEMO")
            badge.add_css_class("nx-brand-badge")
            brand_box.append(badge)
        sidebar_header.set_title_widget(brand_box)
        sidebar_toolbar.add_top_bar(sidebar_header)

        self._nav_list = Gtk.ListBox()
        self._nav_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self._nav_list.add_css_class("navigation-sidebar")
        self._nav_list.add_css_class("nx-sidebar")
        self._nav_rows: dict[str, Gtk.ListBoxRow] = {}

        for page_id, label, icon_name in _NAV_ITEMS:
            row = Gtk.ListBoxRow()
            row.set_name(page_id)
            row.add_css_class("nx-nav-row")
            box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            icon = Gtk.Image.new_from_icon_name(icon_name)
            lbl = Gtk.Label(label=label, xalign=0.0)
            box.append(icon)
            box.append(lbl)
            row.set_child(box)
            self._nav_list.append(row)
            self._nav_rows[page_id] = row

        self._nav_list.connect("row-selected", self._on_nav_selected)
        sidebar_toolbar.set_content(self._nav_list)

        sidebar_page = Adw.NavigationPage.new(sidebar_toolbar, "NX")
        self._split_view.set_sidebar(sidebar_page)

        # ---------------- Content area ----------------
        content_toolbar = Adw.ToolbarView()
        self._content_header = Adw.HeaderBar()
        self._content_title = Adw.WindowTitle(title="Dashboard", subtitle="")
        self._content_header.set_title_widget(self._content_title)

        refresh_btn = Gtk.Button(icon_name="view-refresh-symbolic")
        refresh_btn.set_tooltip_text("Refresh device state")
        refresh_btn.connect("clicked", self._on_refresh_clicked)
        self._content_header.pack_end(refresh_btn)

        content_toolbar.add_top_bar(self._content_header)

        self._stack = Gtk.Stack()
        self._stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        content_toolbar.set_content(self._stack)

        self._dashboard = DashboardView(service, on_scan_requested=lambda: self.navigate_to("devices"))
        self._equalizer = EqualizerView(service)
        self._gestures = GesturesView(service, on_toast=self.show_toast)
        self._devices = DevicesView(service)
        self._settings = SettingsView(service, on_toast=self.show_toast)

        self._views = {
            "dashboard": self._dashboard,
            "equalizer": self._equalizer,
            "gestures": self._gestures,
            "devices": self._devices,
            "settings": self._settings,
        }
        for page_id, view in self._views.items():
            self._stack.add_named(view, page_id)

        content_page = Adw.NavigationPage.new(content_toolbar, "Dashboard")
        self._split_view.set_content(content_page)

        # Subscribe to StateStore and marshal updates onto GTK main thread.
        self._unsubscribe = service.state.subscribe(self._on_state_changed, emit_initial=True)
        self.connect("close-request", self._on_close_request)

        # Select Dashboard initially.
        self._nav_list.select_row(self._nav_rows["dashboard"])

    def navigate_to(self, page_id: str) -> None:
        row = self._nav_rows.get(page_id)
        if row is not None:
            self._nav_list.select_row(row)
            if page_id == "devices":
                self._devices.refresh_devices()

    def show_toast(self, message: str) -> None:
        toast = Adw.Toast.new(message)
        toast.set_timeout(3)
        self._toast_overlay.add_toast(toast)

    def _on_nav_selected(self, _list_box: Gtk.ListBox, row: Gtk.ListBoxRow | None) -> None:
        if row is None:
            return
        page_id = row.get_name()
        if page_id in self._views:
            self._stack.set_visible_child_name(page_id)
            for pid, label, _icon in _NAV_ITEMS:
                if pid == page_id:
                    self._content_title.set_title(label)
                    break

    def _on_refresh_clicked(self, _btn: Gtk.Button) -> None:
        threading.Thread(target=self._service.refresh_state, daemon=True).start()
        self._devices.refresh_devices()
        if self._demo_mode:
            self.show_toast("Demo state refreshed")

    def _on_state_changed(self, state: DeviceState) -> None:
        GLib.idle_add(self._apply_state, state)

    def _apply_state(self, state: DeviceState) -> bool:
        if state.is_connected:
            subtitle = state.device_name or (state.profile.model_name if state.profile else "Connected")
        else:
            subtitle = state.connection_status.value.title()
        self._content_title.set_subtitle(subtitle)

        if state.telemetry_warning and state.telemetry_warning != self._last_toast_warning:
            self._last_toast_warning = state.telemetry_warning
            self.show_toast(state.telemetry_warning)
        elif not state.telemetry_warning:
            self._last_toast_warning = None

        for view in self._views.values():
            view.update_state(state)
        return False

    def _on_close_request(self, _win: Gtk.Window) -> bool:
        app = self.get_application()
        if app is not None and getattr(app, "should_hide_on_close", lambda: False)():
            self.set_visible(False)
            return True
        if self._unsubscribe is not None:
            self._unsubscribe()
            self._unsubscribe = None
        self._service.stop()
        return False
