import unittest
from unittest import mock

from numpad_deck import engine, padfilter, state

PAD, MAIN = "VID_20A0&PID_422D", "VID_0C45&PID_8009"


def dev(match, filters=(), active=False, instance=None):
    return {"instance": instance or f"HID\\{match}\\1", "hwid": f"HID\\{match}", "match": match,
            "filters": list(filters), "active": active}


class StatusTest(unittest.TestCase):
    def test_ok_when_only_the_pad_is_filtered(self):
        self.assertEqual(padfilter.status([dev(PAD, ["keyboard"], True), dev(MAIN)], PAD, False), "ok")

    def test_class_wide_filter_has_to_go(self):
        self.assertEqual(padfilter.status([dev(PAD, ["keyboard"], True)], PAD, True), "bind")

    def test_new_pad_or_other_usb_port_needs_binding(self):
        self.assertEqual(padfilter.status([dev(PAD), dev(MAIN)], PAD, False), "bind")

    def test_restart_while_other_keyboards_still_run_through_the_old_filter(self):
        self.assertEqual(padfilter.status([dev(PAD, ["keyboard"], True), dev(MAIN, active=True)], PAD, False), "restart")

    def test_unplugged_pad_asks_for_nothing(self):
        self.assertEqual(padfilter.status([dev(MAIN)], PAD, False), "ok")


class PlanTest(unittest.TestCase):
    def test_moves_the_filter_and_keeps_foreign_filters(self):
        found = [dev(PAD, ["other"]), dev(MAIN, ["keyboard", "foreign"])]
        self.assertEqual(padfilter.plan(found, PAD), {f"HID\\{PAD}\\1": ["other", "keyboard"], f"HID\\{MAIN}\\1": ["foreign"]})

    def test_nothing_to_do(self):
        self.assertEqual(padfilter.plan([dev(PAD, ["keyboard"]), dev(MAIN)], PAD), {})

    def test_empty_match_removes_it_everywhere(self):
        self.assertEqual(padfilter.plan([dev(PAD, ["keyboard"])], ""), {f"HID\\{PAD}\\1": []})

    def test_class_list_keeps_kbdclass(self):
        self.assertEqual(padfilter.without(["keyboard", "kbdclass"]), ["kbdclass"])


class RefreshTest(unittest.TestCase):
    def filter_state(self, slots):
        state.state["config"] = {"device": PAD}
        with mock.patch.object(padfilter, "devices", return_value=[dev(PAD, ["keyboard"], True), dev(MAIN)]), \
             mock.patch.object(padfilter, "class_filters", return_value=["kbdclass"]), \
             mock.patch.object(engine, "device_name", return_value=""):
            engine.refresh_devices(slots)
        return state.state["filter"]

    def test_pad_with_a_driver_slot(self):
        self.assertEqual(self.filter_state({PAD}), "ok")
        self.assertEqual([(k["match"], k["selected"]) for k in state.state["keyboards"]], [(PAD, True), (MAIN, False)])

    def test_pad_without_a_slot_needs_a_restart(self):
        self.assertEqual(self.filter_state(set()), "restart")


class RequestTest(unittest.TestCase):
    def test_only_plain_device_ids_reach_the_admin_process(self):
        with mock.patch.object(padfilter.os, "startfile") as start:
            for bad in ("", 'X" --other', "A B", "a\\b"):
                self.assertFalse(padfilter.request_bind(bad))
            start.assert_not_called()
            self.assertTrue(padfilter.request_bind(PAD))
            self.assertIn("--bind-device", start.call_args[0][2])

    def test_declined_prompt(self):
        with mock.patch.object(padfilter.os, "startfile", side_effect=OSError):
            self.assertFalse(padfilter.request_bind(PAD))


class RawNameTest(unittest.TestCase):
    def test_instance_id(self):
        self.assertEqual(padfilter.instance_from_raw(r"\\?\HID#VID_20A0&PID_422D&MI_00#7&5&0&0000#{884b96c3}"),
                         r"HID\VID_20A0&PID_422D&MI_00\7&5&0&0000")
        self.assertEqual(padfilter.instance_from_raw("junk"), "")


if __name__ == "__main__":
    unittest.main()
