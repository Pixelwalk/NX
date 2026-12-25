"""Unit tests for ConfigStore, XDG path handling, and DeviceState observers."""

from __future__ import annotations

import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from nx.core.config import (
    AppConfig,
    ConfigStore,
    SavedDeviceProfile,
    SavedEqPreset,
    get_config_path,
)
from nx.core.state import ConnectionStatus, DeviceState, StateStore, classify_battery_level
from nx.devices import (
    ALL_PROFILES,
    EAR_1,
    EAR_2,
    EAR_3,
    EAR_3A,
    EAR_2024,
    EAR_A_2024,
    EAR_OPEN,
    EAR_STICK,
    HEADPHONE_1,
    HEADPHONE_A,
    resolve_device_profile,
)
from nx.protocol.commands import (
    AncMode,
    BatteryStatus,
    CommandId,
    ComponentBattery,
    CustomEqBands,
    EqPreset,
    GestureAction,
    GestureConfig,
    GestureSide,
    GestureTrigger,
)


class TestConfigPath(unittest.TestCase):
    def test_respects_xdg_config_home(self) -> None:
        with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": "/tmp/custom-xdg"}):
            self.assertEqual(get_config_path(), Path("/tmp/custom-xdg/nx/config.json"))

    def test_falls_back_to_dot_config_when_unset(self) -> None:
        env = dict(os.environ)
        env.pop("XDG_CONFIG_HOME", None)
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertEqual(get_config_path(), Path.home() / ".config" / "nx" / "config.json")


class TestConfigPersistence(unittest.TestCase):
    def test_save_and_load_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "nx" / "config.json"
            store = ConfigStore(path=cfg_path)

            cfg = AppConfig(last_device_address="aa:bb:cc:dd:ee:ff")
            cfg.devices["aa:bb:cc:dd:ee:ff"] = SavedDeviceProfile(
                auto_restore=True,
                color_variant="silver",
                anc_mode=AncMode.NC_ADAPTIVE.name,
                eq_preset=EqPreset.CUSTOM.name,
                custom_eq=[2.5, -1.0, 3.0],
                enhanced_bass_enabled=True,
                enhanced_bass_level=4,
                low_latency=True,
                in_ear_detection=False,
            )
            cfg.custom_eq_presets["Warm"] = SavedEqPreset(name="Warm", bass=3.0, mid=0.5, treble=-1.5)
            store.save(cfg)

            loaded = store.load()
            profile = loaded.get_device_profile("AA:BB:CC:DD:EE:FF")
            self.assertIsNotNone(profile)
            assert profile is not None
            self.assertTrue(profile.auto_restore)
            self.assertEqual(profile.color_variant, "silver")
            self.assertEqual(profile.parsed_anc_mode(), AncMode.NC_ADAPTIVE)
            self.assertEqual(profile.parsed_eq_preset(), EqPreset.CUSTOM)
            self.assertEqual(profile.parsed_custom_eq(), CustomEqBands(bass=2.5, mid=-1.0, treble=3.0))
            self.assertTrue(profile.enhanced_bass_enabled)
            self.assertEqual(profile.enhanced_bass_level, 4)
            self.assertTrue(profile.low_latency)
            self.assertFalse(profile.in_ear_detection)

            preset = loaded.custom_eq_presets.get("Warm")
            self.assertIsNotNone(preset)
            assert preset is not None
            self.assertEqual(preset.to_bands(), CustomEqBands(bass=3.0, mid=0.5, treble=-1.5))

    def test_per_device_profile_update_and_missing_lookup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = ConfigStore(path=Path(tmp) / "config.json")
            self.assertIsNone(store.load().get_device_profile("11:22:33:44:55:66"))

            store.update_device_profile("11:22:33:44:55:66", anc_mode=AncMode.TRANSPARENCY.name)
            store.update_device_profile("11:22:33:44:55:66", low_latency=True)

            loaded = store.load()
            self.assertEqual(loaded.last_device_address, "11:22:33:44:55:66")
            profile = loaded.get_device_profile("11:22:33:44:55:66")
            self.assertIsNotNone(profile)
            assert profile is not None
            self.assertEqual(profile.parsed_anc_mode(), AncMode.TRANSPARENCY)
            self.assertTrue(profile.low_latency)

    def test_corrupt_json_returns_default_config(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            cfg_path.write_text("{not valid json", encoding="utf-8")
            store = ConfigStore(path=cfg_path)
            loaded = store.load()
            self.assertEqual(loaded.devices, {})
            self.assertEqual(loaded.custom_eq_presets, {})

    def test_cached_case_battery_and_popup_pref_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = ConfigStore(path=Path(tmp) / "config.json")
            store.update_device_profile(
                "2C:BE:EE:4A:49:3C",
                last_case_battery=68,
                last_case_charging=True,
                last_case_timestamp=1735100000.5,
            )
            store.set_show_connection_popup(False)

            loaded = store.load()
            self.assertFalse(loaded.show_connection_popup)
            prof = loaded.get_device_profile("2c:be:ee:4a:49:3c")
            self.assertIsNotNone(prof)
            assert prof is not None
            self.assertEqual(prof.last_case_battery, 68)
            self.assertTrue(prof.last_case_charging)
            self.assertEqual(prof.last_case_timestamp, 1735100000.5)

    def test_gesture_bindings_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = ConfigStore(path=Path(tmp) / "config.json")
            cfg = AppConfig()
            profile = cfg.ensure_device_profile("2C:BE:EE:4A:49:3C")
            profile.gestures["LEFT:DOUBLE_PINCH"] = int(GestureAction.SKIP_BACK)
            profile.gestures["RIGHT:PINCH_AND_HOLD"] = int(GestureAction.NOISE_CONTROL)
            store.save(cfg)

            loaded = store.load().get_device_profile("2C:BE:EE:4A:49:3C")
            self.assertIsNotNone(loaded)
            assert loaded is not None
            self.assertEqual(
                set(loaded.parsed_gestures()),
                {
                    GestureConfig(GestureSide.LEFT, GestureTrigger.DOUBLE_PINCH, int(GestureAction.SKIP_BACK)),
                    GestureConfig(GestureSide.RIGHT, GestureTrigger.PINCH_AND_HOLD, int(GestureAction.NOISE_CONTROL)),
                },
            )


class TestStateStore(unittest.TestCase):
    def test_observer_notifications_and_unsubscribe(self) -> None:
        store = StateStore()
        seen: list[DeviceState] = []
        unsub = store.subscribe(seen.append, emit_initial=True)

        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0].connection_status, ConnectionStatus.DISCONNECTED)

        store.update(
            connection_status=ConnectionStatus.CONNECTED,
            battery=BatteryStatus(left=ComponentBattery(level=90, charging=False)),
        )
        # No-op update should not emit a duplicate notification.
        store.update(connection_status=ConnectionStatus.CONNECTED)

        self.assertEqual(len(seen), 2)
        self.assertTrue(seen[1].is_connected)
        self.assertEqual(seen[1].battery.left, ComponentBattery(level=90, charging=False))

        unsub()
        store.update(anc_mode=AncMode.OFF)
        self.assertEqual(len(seen), 2)

    def test_listener_exception_does_not_break_other_listeners(self) -> None:
        store = StateStore()
        received: list[AncMode | None] = []

        def _boom(_state: DeviceState) -> None:
            raise RuntimeError("boom")

        store.subscribe(_boom)
        store.subscribe(lambda s: received.append(s.anc_mode))

        store.update(anc_mode=AncMode.TRANSPARENCY)
        self.assertEqual(received, [AncMode.TRANSPARENCY])

    def test_concurrent_updates_are_thread_safe(self) -> None:
        store = StateStore()
        count = 0
        lock = threading.Lock()

        def _listener(_state: DeviceState) -> None:
            nonlocal count
            with lock:
                count += 1

        store.subscribe(_listener)

        def _worker(offset: int) -> None:
            for i in range(50):
                store.update(volume_percent=(offset + i) % 101)

        threads = [threading.Thread(target=_worker, args=(idx * 17,)) for idx in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.assertGreater(count, 0)
        self.assertIsNotNone(store.snapshot().volume_percent)


class TestBatteryThresholds(unittest.TestCase):
    def test_thresholds(self) -> None:
        self.assertEqual(classify_battery_level(None), "unknown")
        self.assertEqual(classify_battery_level(100), "high")
        self.assertEqual(classify_battery_level(50), "high")
        self.assertEqual(classify_battery_level(49), "mid")
        self.assertEqual(classify_battery_level(30), "mid")
        self.assertEqual(classify_battery_level(29), "low")
        self.assertEqual(classify_battery_level(0), "low")


class TestDeviceRegistry(unittest.TestCase):
    def test_ear_a_2024_matching_and_assets(self) -> None:
        for name in ("Ear (a)", "Nothing Ear (a)", "Nothing Ear (a) (2024)"):
            self.assertIs(resolve_device_profile(device_name=name), EAR_A_2024)
        self.assertIs(resolve_device_profile(model_id="B162"), EAR_A_2024)
        self.assertIs(resolve_device_profile(device_name="Nothing Ear (3)"), EAR_3)

        self.assertEqual(EAR_A_2024.available_colors, ("black", "white", "yellow"))
        for color, expected in (
            ("black", "ear-a-2024-black.png"),
            ("white", "ear-a-2024-white.png"),
            ("yellow", "ear-a-2024-yellow.png"),
        ):
            path = EAR_A_2024.asset_path(color)
            self.assertEqual(path.name, expected)
            self.assertTrue(path.is_file(), f"Missing asset: {path}")

    def test_ear_a_2024_command_gating(self) -> None:
        for cmd in (
            CommandId.READ_BATTERY,
            CommandId.READ_FIRMWARE,
            CommandId.READ_MODEL_INFO,
            CommandId.READ_SERIAL,
            CommandId.READ_EQ,
            CommandId.READ_ENHANCED_BASS,
            CommandId.SET_ANC,
        ):
            self.assertTrue(EAR_A_2024.supports_command(cmd))
        for cmd in (
            CommandId.READ_ANC,
            CommandId.READ_CUSTOM_EQ,
            CommandId.READ_LOW_LATENCY,
            CommandId.READ_IN_EAR,
            CommandId.READ_GESTURES,
            CommandId.SET_GESTURE,
        ):
            self.assertFalse(EAR_A_2024.supports_command(cmd))

    def test_confirmed_model_ids_resolve_accurately(self) -> None:
        self.assertIs(resolve_device_profile(model_id="B181"), EAR_1)
        self.assertIs(resolve_device_profile(model_id="B155"), EAR_2)
        self.assertIs(resolve_device_profile(model_id="B171"), EAR_2024)
        self.assertIs(resolve_device_profile(model_id="B162"), EAR_A_2024)
        self.assertIs(resolve_device_profile(model_id="B173"), EAR_3)

    def test_overlapping_names_never_collide(self) -> None:
        self.assertIs(resolve_device_profile(device_name="Nothing Ear (3a)"), EAR_3A)
        self.assertIs(resolve_device_profile(device_name="Nothing Ear (3)"), EAR_3)
        self.assertIs(resolve_device_profile(device_name="Nothing Ear (a)"), EAR_A_2024)
        self.assertIs(resolve_device_profile(device_name="Nothing Ear"), EAR_2024)
        self.assertIs(resolve_device_profile(device_name="Nothing Ear (2024)"), EAR_2024)
        self.assertIs(resolve_device_profile(device_name="Nothing Ear (2)"), EAR_2)
        self.assertIs(resolve_device_profile(device_name="Nothing Ear (1)"), EAR_1)
        self.assertIs(resolve_device_profile(device_name="Nothing Ear (stick)"), EAR_STICK)
        self.assertIs(resolve_device_profile(device_name="Nothing Ear (open)"), EAR_OPEN)
        self.assertIs(resolve_device_profile(device_name="Nothing Headphone (1)"), HEADPHONE_1)
        self.assertIs(resolve_device_profile(device_name="Nothing Headphone (a)"), HEADPHONE_A)

    def test_all_profiles_have_valid_assets_and_gate_unverified_opcodes(self) -> None:
        unverified = (
            CommandId.READ_ANC,
            CommandId.READ_CUSTOM_EQ,
            CommandId.READ_LOW_LATENCY,
            CommandId.READ_IN_EAR,
            CommandId.READ_GESTURES,
            CommandId.SET_GESTURE,
        )
        for profile in ALL_PROFILES:
            self.assertTrue(profile.asset_path().is_file(), f"Missing default asset for {profile.model_name}")
            for color in profile.available_colors:
                self.assertTrue(
                    profile.asset_path(color).is_file(),
                    f"Missing {color} asset for {profile.model_name}",
                )
            for cmd in unverified:
                self.assertFalse(
                    profile.supports_command(cmd),
                    f"{profile.model_name} should gate off {cmd.name}",
                )


if __name__ == "__main__":
    unittest.main()
