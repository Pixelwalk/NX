"""Device capability profiles and model registry for NX."""

from .base import DeviceCapabilities, DeviceFormFactor, SettingsFlags
from .catalog import (
    EAR_1,
    EAR_2,
    EAR_3A,
    EAR_2024,
    EAR_OPEN,
    EAR_STICK,
    HEADPHONE_1,
    HEADPHONE_A,
)
from .ear_3 import EAR_3
from .ear_a_2024 import EAR_A_2024
from .registry import ALL_PROFILES, resolve_device_profile

__all__ = [
    "ALL_PROFILES",
    "EAR_1",
    "EAR_2",
    "EAR_3",
    "EAR_3A",
    "EAR_2024",
    "EAR_A_2024",
    "EAR_OPEN",
    "EAR_STICK",
    "HEADPHONE_1",
    "HEADPHONE_A",
    "DeviceCapabilities",
    "DeviceFormFactor",
    "SettingsFlags",
    "resolve_device_profile",
]
