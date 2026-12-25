"""Capability profile for Nothing Ear (3) (internal model base ``B173``)."""

from ..protocol.commands import AncMode, CommandId, EqPreset, GestureTrigger
from .base import DeviceCapabilities, DeviceFormFactor, SettingsFlags

EAR_3 = DeviceCapabilities(
    model_name="Nothing Ear (3)",
    model_id="B173",
    asset_filename="ear-3-black.png",
    form_factor=DeviceFormFactor.IN_EAR,
    color_assets={
        "black": "ear-3-black.png",
        "silver": "ear-3-silver.png",
    },
    # TODO(verify-ear3): add exact Google Fast Pair 3-byte model IDs from BLE advertisement
    fast_pair_ids=(),
    name_aliases=(
        "Nothing Ear (3)",
        "Ear (3)",
        "Nothing Ear 3",
        "B173",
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
    spatial_audio_supported=True,
    spatial_audio_modes=("off", "concert", "theatre"),
    gesture_slots=(
        GestureTrigger.DOUBLE_PINCH,
        GestureTrigger.TRIPLE_PINCH,
        GestureTrigger.PINCH_AND_HOLD,
        GestureTrigger.DOUBLE_PINCH_AND_HOLD,
    ),
    # Confirmed timing out on Nothing Ear (3) FW 1.0.1.69; gated off until verified.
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
        super_mic=True,
        ear_tip_fit_test=True,
        personalized_sound=True,
    ),
)
