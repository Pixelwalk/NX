"""Registry mapping connected devices to their capability profiles."""

from __future__ import annotations

from .base import DeviceCapabilities
from .catalog import CATALOG_PROFILES
from .ear_3 import EAR_3
from .ear_a_2024 import EAR_A_2024

# Ordered list of registered Nothing profiles (no CMF profiles in v1).
ALL_PROFILES: tuple[DeviceCapabilities, ...] = (
    EAR_3,
    EAR_A_2024,
    *CATALOG_PROFILES,
)


def resolve_device_profile(
    *,
    model_id: str | None = None,
    fast_pair_id: str | None = None,
    device_name: str | None = None,
) -> DeviceCapabilities | None:
    """Resolve a device to its :class:`DeviceCapabilities` profile.

    Lookup priority:
    1. Exact non-empty internal ``model_id`` match (case-insensitive, e.g. ``"B173"``).
    2. Exact Google Fast Pair model ID match (case-insensitive hex string).
    3. Longest case-insensitive substring match against ``model_name`` / ``name_aliases``
       so specific names (e.g. ``"Ear (3a)"``, ``"Ear (2024)"``) never collide with
       shorter prefixes (e.g. ``"Ear (3)"``, ``"Ear (2)"``, ``"Nothing Ear"``).
    """
    if model_id:
        needle = model_id.strip().lower()
        for profile in ALL_PROFILES:
            if profile.model_id and profile.model_id.lower() == needle:
                return profile

    if fast_pair_id:
        needle = fast_pair_id.strip().lower()
        for profile in ALL_PROFILES:
            if any(fp.lower() == needle for fp in profile.fast_pair_ids):
                return profile

    if device_name:
        needle = device_name.strip().lower()
        best_profile: DeviceCapabilities | None = None
        best_len = -1
        for profile in ALL_PROFILES:
            candidates = (profile.model_name, *profile.name_aliases)
            for alias in candidates:
                alias_low = alias.lower()
                if alias_low and alias_low in needle and len(alias_low) > best_len:
                    best_len = len(alias_low)
                    best_profile = profile
        if best_profile is not None:
            return best_profile

    return None
