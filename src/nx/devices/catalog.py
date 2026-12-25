"""Capability profiles for the broader Nothing audio lineup (no CMF devices in v1)."""

from __future__ import annotations

from ..protocol.commands import AncMode, CommandId, EqPreset, GestureTrigger
from .base import DeviceCapabilities, DeviceFormFactor, SettingsFlags

_UNVERIFIED_COMMON: frozenset[int] = frozenset(
    {
        CommandId.READ_ANC,
        CommandId.READ_CUSTOM_EQ,
        CommandId.READ_LOW_LATENCY,
        CommandId.READ_IN_EAR,
        CommandId.READ_GESTURES,
        CommandId.SET_GESTURE,
    }
)

_STANDARD_ANC: tuple[AncMode, ...] = (
    AncMode.OFF,
    AncMode.TRANSPARENCY,
    AncMode.NC_HIGH,
    AncMode.NC_MID,
    AncMode.NC_LOW,
    AncMode.NC_ADAPTIVE,
)

_STANDARD_EQ: tuple[EqPreset, ...] = (
    EqPreset.BALANCED,
    EqPreset.VOICE,
    EqPreset.MORE_TREBLE,
    EqPreset.MORE_BASS,
    EqPreset.CUSTOM,
)

_STANDARD_GESTURES: tuple[GestureTrigger, ...] = (
    GestureTrigger.DOUBLE_PINCH,
    GestureTrigger.TRIPLE_PINCH,
    GestureTrigger.PINCH_AND_HOLD,
    GestureTrigger.DOUBLE_PINCH_AND_HOLD,
)

# ---------------------------------------------------------------------------
# Confirmed model IDs
# ---------------------------------------------------------------------------

EAR_1 = DeviceCapabilities(
    model_name="Nothing Ear (1)",
    model_id="B181",
    asset_filename="ear-3-black.png",  # Fallback until dedicated Ear (1) art is added
    form_factor=DeviceFormFactor.IN_EAR,
    color_assets={
        "black": "ear-3-black.png",
        "white": "ear-a-2024-white.png",
    },
    name_aliases=("Nothing Ear (1)", "Ear (1)", "B181"),
    anc_modes=(AncMode.OFF, AncMode.TRANSPARENCY, AncMode.NC_HIGH, AncMode.NC_LOW),
    eq_presets=_STANDARD_EQ,
    enhanced_bass_supported=False,
    enhanced_bass_max_level=0,
    gesture_slots=_STANDARD_GESTURES,
    unsupported_commands=_UNVERIFIED_COMMON,
    settings=SettingsFlags(in_ear_detection=True, low_latency=True, find_my_buds=True),
)

EAR_2 = DeviceCapabilities(
    model_name="Nothing Ear (2)",
    model_id="B155",
    asset_filename="ear-a-2024-white.png",  # Fallback until dedicated Ear (2) art is added
    form_factor=DeviceFormFactor.IN_EAR,
    color_assets={
        "white": "ear-a-2024-white.png",
        "black": "ear-3-black.png",
    },
    name_aliases=("Nothing Ear (2)", "Ear (2)", "B155"),
    anc_modes=_STANDARD_ANC,
    eq_presets=_STANDARD_EQ,
    enhanced_bass_supported=False,
    enhanced_bass_max_level=0,
    gesture_slots=_STANDARD_GESTURES,
    unsupported_commands=_UNVERIFIED_COMMON,
    settings=SettingsFlags(
        in_ear_detection=True,
        low_latency=True,
        find_my_buds=True,
        dual_connection=True,
        ear_tip_fit_test=True,
        personalized_sound=True,
    ),
)

EAR_2024 = DeviceCapabilities(
    model_name="Nothing Ear (2024)",
    model_id="B171",
    asset_filename="ear-3-black.png",  # Fallback until dedicated Ear (2024) art is added
    form_factor=DeviceFormFactor.IN_EAR,
    color_assets={
        "black": "ear-3-black.png",
        "white": "ear-a-2024-white.png",
    },
    name_aliases=("Nothing Ear (2024)", "Ear (2024)", "Nothing Ear", "B171"),
    anc_modes=_STANDARD_ANC,
    eq_presets=_STANDARD_EQ,
    enhanced_bass_supported=True,
    enhanced_bass_max_level=5,
    gesture_slots=_STANDARD_GESTURES,
    unsupported_commands=_UNVERIFIED_COMMON,
    settings=SettingsFlags(
        in_ear_detection=True,
        low_latency=True,
        find_my_buds=True,
        dual_connection=True,
        ldac=True,
        ear_tip_fit_test=True,
        personalized_sound=True,
    ),
)

# ---------------------------------------------------------------------------
# Name/alias-matched profiles (model_id empty until confirmed on hardware)
# ---------------------------------------------------------------------------

EAR_STICK = DeviceCapabilities(
    model_name="Nothing Ear (stick)",
    model_id="",
    asset_filename="ear-a-2024-white.png",  # Fallback until dedicated Ear (stick) art is added
    form_factor=DeviceFormFactor.OPEN_EAR,
    color_assets={"white": "ear-a-2024-white.png"},
    name_aliases=("Nothing Ear (stick)", "Ear (stick)"),
    anc_modes=(),
    eq_presets=_STANDARD_EQ,
    enhanced_bass_supported=False,
    enhanced_bass_max_level=0,
    gesture_slots=_STANDARD_GESTURES,
    unsupported_commands=_UNVERIFIED_COMMON,
    settings=SettingsFlags(in_ear_detection=True, low_latency=True, find_my_buds=True),
)

EAR_OPEN = DeviceCapabilities(
    model_name="Nothing Ear (open)",
    model_id="",
    asset_filename="ear-open-white.png",
    form_factor=DeviceFormFactor.OPEN_EAR,
    color_assets={
        "white": "ear-open-white.png",
        "blue": "ear-open-blue.png",
    },
    name_aliases=("Nothing Ear (open)", "Ear (open)"),
    anc_modes=(),
    eq_presets=_STANDARD_EQ,
    enhanced_bass_supported=True,
    enhanced_bass_max_level=5,
    gesture_slots=_STANDARD_GESTURES,
    unsupported_commands=_UNVERIFIED_COMMON,
    settings=SettingsFlags(
        in_ear_detection=False,
        low_latency=True,
        find_my_buds=True,
        dual_connection=True,
    ),
)

EAR_3A = DeviceCapabilities(
    model_name="Nothing Ear (3a)",
    model_id="",
    asset_filename="ear-3a-black.png",
    form_factor=DeviceFormFactor.IN_EAR,
    color_assets={
        "black": "ear-3a-black.png",
        "white": "ear-3a-white.png",
        "pink": "ear-3a-pink.png",
        "yellow": "ear-3a-yellow.png",
    },
    name_aliases=("Nothing Ear (3a)", "Ear (3a)"),
    anc_modes=_STANDARD_ANC,
    eq_presets=_STANDARD_EQ,
    enhanced_bass_supported=True,
    enhanced_bass_max_level=5,
    gesture_slots=_STANDARD_GESTURES,
    unsupported_commands=_UNVERIFIED_COMMON,
    settings=SettingsFlags(
        in_ear_detection=True,
        low_latency=True,
        find_my_buds=True,
        dual_connection=True,
    ),
)

HEADPHONE_1 = DeviceCapabilities(
    model_name="Nothing Headphone (1)",
    model_id="",
    asset_filename="headphone-1-black.png",
    form_factor=DeviceFormFactor.OVER_EAR,
    color_assets={
        "black": "headphone-1-black.png",
        "silver": "headphone-1-silver.png",
    },
    name_aliases=("Nothing Headphone (1)", "Headphone (1)"),
    anc_modes=_STANDARD_ANC,
    eq_presets=_STANDARD_EQ,
    enhanced_bass_supported=True,
    enhanced_bass_max_level=5,
    spatial_audio_supported=True,
    spatial_audio_modes=("off", "concert", "theatre"),
    gesture_slots=(),
    unsupported_commands=_UNVERIFIED_COMMON,
    settings=SettingsFlags(
        in_ear_detection=True,
        low_latency=True,
        find_my_buds=False,
        dual_connection=True,
        ldac=True,
    ),
)

HEADPHONE_A = DeviceCapabilities(
    model_name="Nothing Headphone (a)",
    model_id="",
    asset_filename="headphone-a-black.png",
    form_factor=DeviceFormFactor.OVER_EAR,
    color_assets={
        "black": "headphone-a-black.png",
        "white": "headphone-a-white.png",
        "pink": "headphone-a-pink.png",
        "yellow": "headphone-a-yellow.png",
    },
    name_aliases=("Nothing Headphone (a)", "Headphone (a)"),
    anc_modes=_STANDARD_ANC,
    eq_presets=_STANDARD_EQ,
    enhanced_bass_supported=True,
    enhanced_bass_max_level=5,
    spatial_audio_supported=False,
    spatial_audio_modes=(),
    gesture_slots=(),
    unsupported_commands=_UNVERIFIED_COMMON,
    settings=SettingsFlags(
        in_ear_detection=True,
        low_latency=True,
        find_my_buds=False,
        dual_connection=True,
    ),
)

CATALOG_PROFILES: tuple[DeviceCapabilities, ...] = (
    EAR_3A,
    EAR_2024,
    EAR_OPEN,
    EAR_STICK,
    EAR_2,
    EAR_1,
    HEADPHONE_1,
    HEADPHONE_A,
)
