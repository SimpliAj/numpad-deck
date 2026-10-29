import os
import tempfile
import unittest
from unittest import mock

from numpad_deck import audio
from numpad_deck.errors import ActionError

DEVICES = [
    {"id": "a", "name": "Speakers", "default": False},
    {"id": "b", "name": "Headset", "default": True},
    {"id": "c", "name": "Monitor", "default": False},
]


class CycleOutputTest(unittest.TestCase):
    def cycle(self, ids, devices=DEVICES):
        with mock.patch.object(audio, "outputs", return_value=devices), \
             mock.patch.object(audio, "set_output") as set_output:
            name = audio.cycle_output(ids)
        return name, set_output.call_args[0][0]

    def test_all_devices_when_none_or_empty(self):
        self.assertEqual(self.cycle(None), ("Monitor", "c"))
        self.assertEqual(self.cycle([]), ("Monitor", "c"))

    def test_wraps_around(self):
        self.assertEqual(self.cycle(["a", "b"]), ("Speakers", "a"))

    def test_skips_inactive_ids(self):
        self.assertEqual(self.cycle(["b", "gone", "c"]), ("Monitor", "c"))

    def test_default_outside_list_picks_first(self):
        self.assertEqual(self.cycle(["c", "a"]), ("Monitor", "c"))

    def test_nothing_to_switch_to(self):
        for ids, devices in ((["gone"], DEVICES), (None, [])):
            with self.assertRaises(ActionError) as cm:
                self.cycle(ids, devices)
            self.assertEqual(cm.exception.code, "audio_device_not_found")


class FakeVolume:
    def __init__(self, level, muted=False):
        self.level, self.muted = level, muted

    def GetMasterVolume(self):
        return self.level

    def SetMasterVolume(self, level, ctx):
        self.level = level

    def GetMute(self):
        return int(self.muted)

    def SetMute(self, muted, ctx):
        self.muted = muted


class AppVolumeTest(unittest.TestCase):
    def run_change(self, change, *volumes):
        sessions = [(name, mock.Mock(SimpleAudioVolume=v)) for name, v in volumes]
        with mock.patch.object(audio, "_sessions", return_value=sessions):
            return audio.app_volume("Spotify.EXE", change)

    def test_relative_change_applies_to_all_sessions(self):
        a, b, other = FakeVolume(0.5), FakeVolume(0.2), FakeVolume(0.9)
        result = self.run_change("+10", ("spotify.exe", a), ("Spotify.exe", b), ("chrome.exe", other))
        self.assertEqual(result, {"volume": 60, "muted": False})
        self.assertAlmostEqual(a.level, 0.6)
        self.assertAlmostEqual(b.level, 0.6)
        self.assertEqual(other.level, 0.9)

    def test_clamps(self):
        self.assertEqual(self.run_change("+30", ("spotify.exe", FakeVolume(0.9)))["volume"], 100)
        self.assertEqual(self.run_change("-30", ("spotify.exe", FakeVolume(0.1)))["volume"], 0)
        self.assertEqual(self.run_change("250", ("spotify.exe", FakeVolume(0.1)))["volume"], 100)

    def test_absolute(self):
        v = FakeVolume(0.9)
        self.assertEqual(self.run_change(" 50 ", ("spotify.exe", v)), {"volume": 50, "muted": False})
        self.assertAlmostEqual(v.level, 0.5)

    def test_mute_toggles(self):
        a, b = FakeVolume(0.4), FakeVolume(0.4, muted=True)
        self.assertEqual(self.run_change("MUTE", ("spotify.exe", a), ("spotify.exe", b)), {"volume": 40, "muted": True})
        self.assertTrue(b.muted)
        self.assertEqual(self.run_change("mute", ("spotify.exe", a))["muted"], False)

    def test_invalid_change(self):
        with self.assertRaises(ActionError) as cm:
            self.run_change("loud", ("spotify.exe", FakeVolume(0.5)))
        self.assertEqual(cm.exception.code, "invalid_volume")

    def test_app_not_playing(self):
        with self.assertRaises(ActionError) as cm:
            self.run_change("+10", ("chrome.exe", FakeVolume(0.5)))
        self.assertEqual(cm.exception.to_dict(), {"code": "app_not_playing", "app": "Spotify.EXE"})


class PlaySoundTest(unittest.TestCase):
    def test_missing_file(self):
        with self.assertRaises(ActionError) as cm:
            audio.play_sound(os.path.join(tempfile.gettempdir(), "numpad-deck-missing.wav"))
        self.assertEqual(cm.exception.code, "sound_failed")

    def test_mci_error(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "x.wav")
            open(path, "wb").close()
            with mock.patch.object(audio, "_mci", return_value=263):
                with self.assertRaises(ActionError) as cm:
                    audio.play_sound(path)
        self.assertEqual(cm.exception.to_dict(), {"code": "sound_failed", "path": path})


class RealDevicesTest(unittest.TestCase):
    def setUp(self):
        self.outputs = audio.outputs()
        if not self.outputs:
            self.skipTest("no audio output devices")

    def test_outputs_have_exactly_one_default(self):
        self.assertEqual(sum(d["default"] for d in self.outputs), 1)
        self.assertTrue(all(d["id"] and d["name"] for d in self.outputs))

    def test_set_output_rejects_unknown_device(self):
        with self.assertRaises(ActionError) as cm:
            audio.set_output("not-a-device")
        self.assertEqual(cm.exception.code, "audio_device_not_found")

    def test_sessions_is_a_list(self):
        found = audio.sessions()
        self.assertIsInstance(found, list)
        self.assertEqual(len(found), len({s["app"] for s in found}))


if __name__ == "__main__":
    unittest.main()
