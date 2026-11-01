import time
import unittest
from unittest import mock

from numpad_deck import engine, state


class EngineTestCase(unittest.TestCase):
    def setUp(self):
        self.cfg = state.migrate({"profiles": [{"id": "standard", "name": "Standard", "apps": [], "bindings": {
            "47": {"type": "text", "value": "base7", "label": "Base"},
            "48": {"type": "text", "value": "base8"},
        }, "layers": {"2": {"47": {"type": "text", "value": "layer7"}}}}]})
        state.state.update(config=self.cfg, app="", manual_profile="standard", layer=None, layer_key=None)
        engine.toggles.clear()


class LayerTest(EngineTestCase):
    def test_layer_binding_wins_while_held(self):
        state.state["layer"] = "2"
        self.assertEqual(state.find_binding(self.cfg, "47")["value"], "layer7")

    def test_free_key_in_layer_falls_back_to_base(self):
        state.state["layer"] = "2"
        self.assertEqual(state.find_binding(self.cfg, "48")["value"], "base8")

    def test_without_layer_base_is_used(self):
        self.assertEqual(state.find_binding(self.cfg, "47")["value"], "base7")


class ToggleTest(EngineTestCase):
    def test_toggle_alternates_between_a_and_b(self):
        action = {"type": "toggle", "value": {"a": {"type": "text", "value": "A"}, "b": {"type": "text", "value": "B"}}}
        ran = []
        with mock.patch.object(engine.actions, "run", side_effect=lambda a: ran.append(a["value"])), \
             mock.patch.object(engine.osd, "show"):
            for _ in range(3):
                engine.fire(action, ident="k")
        self.assertEqual(ran, ["A", "B", "A"])
        self.assertEqual(state.state["toggles"], ["k"])


class PressTest(EngineTestCase):
    def setUp(self):
        super().setUp()
        self.fired = []
        patcher = mock.patch.object(engine, "_bg", side_effect=lambda action, *a, **k: self.fired.append(action["value"]))
        patcher.start()
        self.addCleanup(patcher.stop)
        for name, value in (("DOUBLE_SECONDS", 0.05), ("REPEAT_DELAY", 0.02), ("REPEAT_EVERY", 0.02)):
            p = mock.patch.object(engine, name, value)
            p.start()
            self.addCleanup(p.stop)

    def test_double_tap_runs_double_action(self):
        b = {"type": "text", "value": "single", "double": {"type": "text", "value": "double"}}
        p = engine.Press(b, {}, "id")
        self.assertTrue(p.release())
        self.assertTrue(p.press_again())
        self.assertFalse(p.release())
        time.sleep(0.1)
        self.assertEqual(self.fired, ["double"])

    def test_single_tap_runs_after_double_window(self):
        p = engine.Press({"type": "text", "value": "single", "double": {"type": "text", "value": "double"}}, {}, "id")
        p.release()
        time.sleep(0.12)
        self.assertEqual(self.fired, ["single"])
        self.assertFalse(p.press_again())

    def test_repeat_fires_until_release(self):
        calls = []
        with mock.patch.object(engine, "fire", side_effect=lambda action, *a, **k: calls.append(action["value"])):
            p = engine.Press({"type": "hotkey", "value": "volume_up", "repeat": True}, {}, "id")
            time.sleep(0.12)
            p.release()
            count = len(calls)
            time.sleep(0.06)
        self.assertGreaterEqual(count, 3)
        self.assertLessEqual(len(calls), count + 1)

    def test_needs_press(self):
        self.assertFalse(engine.needs_press({"type": "text", "value": "x"}))
        self.assertTrue(engine.needs_press({"type": "text", "value": "x", "repeat": True}))
        self.assertTrue(engine.needs_press({"double": {"type": "text", "value": "x"}}))


class OverviewTest(EngineTestCase):
    def test_pad_data_places_keys_with_labels(self):
        self.cfg["profiles"][0]["bindings"]["47"]["color"] = "#e5484d"
        with mock.patch("numpad_deck.desktop.language", return_value="de"):
            data = engine.pad_data()
        self.assertEqual(data["title"], "Standard")
        self.assertEqual((data["cols"], data["rows"]), (4, 5))
        by_legend = {k["legend"]: k for k in data["keys"]}
        self.assertEqual(len(data["keys"]), 17)
        self.assertEqual((by_legend["7"]["label"], by_legend["7"]["color"], by_legend["7"]["bound"]), ("Base", "#e5484d", True))
        self.assertEqual((by_legend["+"]["h"], by_legend["0"]["w"]), (2, 2))
        self.assertFalse(by_legend["9"]["bound"])

    def test_layer_shows_in_title_and_bindings(self):
        state.state["layer"] = "2"
        with mock.patch("numpad_deck.desktop.language", return_value="en"):
            data = engine.pad_data()
        self.assertEqual((data["title"], data["subtitle"]), ("Standard", "Layer 2"))
        self.assertEqual({k["legend"]: k for k in data["keys"]}["7"]["label"], "layer7")

    def test_overview_action_toggles_overlay(self):
        with mock.patch.object(engine.osd, "_queue") as q, mock.patch("numpad_deck.desktop.language", return_value="de"):
            engine.osd.pad_visible = False
            engine.fire({"type": "system", "value": "overview"})
            self.assertTrue(engine.osd.pad_visible)
            engine.fire({"type": "system", "value": "overview"})
            self.assertFalse(engine.osd.pad_visible)
        self.assertEqual([c.args[0][0] for c in q.put.call_args_list], ["pad", "hide"])


if __name__ == "__main__":
    unittest.main()
