"""Modular view pages for the NX GTK4 / Libadwaita window."""

from .dashboard import DashboardView
from .devices import DevicesView
from .equalizer import EqualizerView
from .gestures import GesturesView
from .settings import SettingsView

__all__ = [
    "DashboardView",
    "DevicesView",
    "EqualizerView",
    "GesturesView",
    "SettingsView",
]
