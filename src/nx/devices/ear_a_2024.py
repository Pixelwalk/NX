"""Capability profile for Nothing Ear (a) (2024)."""

from ..protocol.commands import AncMode, CommandId, EqPreset, GestureTrigger
from .base import DeviceCapabilities, DeviceFormFactor, SettingsFlags

EAR_A_2024 = DeviceCapabilities(
    model_name="Nothing Ear (a) (2024)",
    model_id="B162",  # Internal Nothing Ear (a) base model ID
    asset_filename="ear-a-2024-black.png",
    form_factor=DeviceFormFactor.IN_EAR,
    color_assets={
        "black": "ear-a-2024-black.png",
        "white": "ear-a-2024-white.png",
        "yellow": "ear-a-2024-yellow.png",
    },
    # TODO(verify-ear-a): add exact Google Fast Pair 3-byte model IDs from BLE advertisement
    fast_pair_ids=(),
    name_aliases=(
        "Nothing Ear (a) (2024)",
        "Nothing Ear (a)",
        "Ear (a)",
        "B162",
    ),
    anc_modes=(
        AncMode.OFF,
        AncMode.TRANSPARENCY,
        AncMode.NC_HIGH,
        AncMode.NC_MID,
        AncMode.NC_LOW,
        AncMode.NC_ADAPTIVE,
    ),
    eq_presets=(
        EqPreset.BALANCED,
        EqPreset.VOICE,
        EqPreset.MORE_TREBLE,
        EqPreset.MORE_BASS,
        EqPreset.CUSTOM,
    ),
    custom_eq_bands=3,
    custom_eq_min_db=-6.0,
    custom_eq_max_db=6.0,
    enhanced_bass_supported=True,
    enhanced_bass_max_level=5,
    spatial_audio_supported=False,
    spatial_audio_modes=(),
    gesture_slots=(
        GestureTrigger.DOUBLE_PINCH,
        GestureTrigger.TRIPLE_PINCH,
        GestureTrigger.PINCH_AND_HOLD,
        GestureTrigger.DOUBLE_PINCH_AND_HOLD,
    ),
    # Unverified on live Ear (a) hardware; gated off until tested.
    unsupported_commands=frozenset(
        {
            CommandId.READ_ANC,
            CommandId.READ_CUSTOM_EQ,
            CommandId.READ_LOW_LATENCY,
            CommandId.READ_IN_EAR,
            CommandId.READ_GESTURES,
            CommandId.SET_GESTURE,
        }
    ),
    settings=SettingsFlags(
        in_ear_detection=True,
        low_latency=True,
        find_my_buds=True,
        dual_connection=True,
        ldac=True,
        super_mic=False,
        ear_tip_fit_test=False,
        personalized_sound=False,
    ),
)
