import unittest
from unittest import mock

from numpad_deck import actions, state
from numpad_deck.engine import device_match
from numpad_deck.errors import ActionError, describe


class DeviceMatchTest(unittest.TestCase):
    def test_usb_hardware_id_reduces_to_vid_pid(self):
        self.assertEqual(device_match(r"HID\VID_20A0&PID_422D&REV_0105&MI_00"), "VID_20A0&PID_422D")

    def test_lowercase_ids_are_normalised(self):
        self.assertEqual(device_match(r"hid\vid_0c45&pid_fdfd&mi_02&col03"), "VID_0C45&PID_FDFD")

    def test_bluetooth_id_without_vid_pid_keeps_last_part(self):
        hwid = r"HID\{00001812-0000-1000-8000-00805F9B34FB}_DEV_VID&012717_PID&32B0"
        self.assertEqual(device_match(hwid), "{00001812-0000-1000-8000-00805F9B34FB}_DEV_VID&012717_PID&32B0")


class MigrateTest(unittest.TestCase):
    def test_prototype_config_becomes_standard_profile(self):
        cfg = state.migrate({"device": "VID_1&PID_2", "bindings": {"37": {"type": "hotkey", "value": "f13"}}, "extra_keys": ["e052"]})
        self.assertEqual(cfg["profiles"][0]["id"], "standard")
        self.assertEqual(cfg["profiles"][0]["bindings"]["37"]["value"], "f13")
        self.assertNotIn("bindings", cfg)
        self.assertEqual(cfg["keys"], ["e052"])
        self.assertEqual(cfg["layout"], "numpad")

    def test_empty_config_gets_defaults(self):
        cfg = state.migrate({})
        self.assertEqual(cfg["device"], "")
        self.assertTrue(cfg["passthrough_unbound"])


class ProfileTest(unittest.TestCase):
    def setUp(self):
        self.cfg = state.migrate({"profiles": [
            {"id": "standard", "name": "Standard", "apps": [], "bindings": {"37": {"type": "hotkey", "value": "a"}}},
            {"id": "ps", "name": "Photoshop", "apps": ["Photoshop.exe"], "bindings": {"4f": {"type": "hotkey", "value": "b"}}},
        ]})
        state.state.update(config=self.cfg, app="", manual_profile="standard")

    def test_app_in_front_activates_its_profile(self):
        state.state["app"] = "photoshop.exe"
        self.assertEqual(state.active_profile(self.cfg)["id"], "ps")

    def test_unbound_key_falls_back_to_standard(self):
        state.state["app"] = "photoshop.exe"
        self.assertEqual(state.find_binding(self.cfg, "37")["value"], "a")
        self.assertEqual(state.find_binding(self.cfg, "4f")["value"], "b")

    def test_hold_only_binding_counts_as_assigned(self):
        self.cfg["profiles"][1]["bindings"]["37"] = {"hold": {"type": "text", "value": "x"}}
        state.state["app"] = "photoshop.exe"
        self.assertIn("hold", state.find_binding(self.cfg, "37"))

    def test_next_profile_wraps_around(self):
        state.switch_profile("_next")
        self.assertEqual(state.state["manual_profile"], "ps")
        state.switch_profile("_next")
        self.assertEqual(state.state["manual_profile"], "standard")

    def test_unknown_profile_is_ignored(self):
        state.switch_profile("nope")
        self.assertEqual(state.state["manual_profile"], "standard")


class MultiActionTest(unittest.TestCase):
    def test_steps_run_in_order_with_clamped_delays(self):
        calls = []
        with mock.patch.object(actions.keys, "send_text", side_effect=lambda v: calls.append(("text", v))), \
             mock.patch.object(actions.time, "sleep", side_effect=lambda s: calls.append(("sleep", s))):
            actions.run({"type": "multi", "value": [
                {"type": "text", "value": "a"}, {"type": "delay", "value": 99999}, {"type": "text", "value": "b"},
                {"type": "multi", "value": [{"type": "text", "value": "nested"}]},
            ]})
        self.assertEqual(calls, [("text", "a"), ("sleep", 10.0), ("text", "b")])


class DeviceChangeTest(unittest.TestCase):
    def test_switching_device_turns_passthrough_on_and_remembers_previous(self):
        from numpad_deck import engine
        cfg = state.migrate({"device": "VID_20A0&PID_422D", "passthrough_unbound": False})
        with mock.patch.object(engine, "save_config"):
            engine.change_device(cfg, "VID_0C45&PID_FDFD")
        self.assertEqual(cfg["device"], "VID_0C45&PID_FDFD")
        self.assertTrue(cfg["passthrough_unbound"])
        self.assertEqual(state.state["device_changed"]["previous"], "VID_20A0&PID_422D")


class ErrorTest(unittest.TestCase):
    def test_action_error_keeps_code_and_params(self):
        self.assertEqual(describe(ActionError("unknown_key", key="foo")), {"code": "unknown_key", "key": "foo"})

    def test_other_exceptions_become_raw(self):
        self.assertEqual(describe(ValueError("boom")), {"code": "raw", "message": "boom"})

    def test_unknown_hotkey_raises_translatable_error(self):
        with self.assertRaises(ActionError) as ctx:
            actions.keys.send_hotkey("ctrl+nope")
        self.assertEqual(ctx.exception.params, {"key": "nope"})


if __name__ == "__main__":
    unittest.main()
