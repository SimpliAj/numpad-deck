import json
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest import mock

from numpad_deck import streamdeck_import as sd
from numpad_deck.errors import ActionError

PROFILE = "ABCDEF12-0000-4000-8000-000000000001"
PAGE1, PAGE2 = str(uuid.UUID(int=1)), str(uuid.UUID(int=2))


def act(uid, settings=None, title="", image=None, **extra):
    state = {"Title": title} if title else {}
    if image:
        state["Image"] = image
    return {"UUID": uid, "Name": uid.rsplit(".", 1)[1], "Settings": settings or {}, "States": [state], "State": 0, **extra}


def hk(vk, ctrl=False, shift=False, alt=False):
    return {"KeyCmd": False, "KeyCtrl": ctrl, "KeyShift": shift, "KeyOption": alt, "KeyModifiers": 0,
            "NativeCode": vk, "QTKeyCode": vk, "VKeyCode": vk}


BLANK = hk(-1)


def build(base, pages, name="Test"):
    d = Path(base) / f"{PROFILE}.sdProfile"
    (d / "Profiles").mkdir(parents=True)
    ids = list(pages)
    (d / "manifest.json").write_text(json.dumps({"Device": {"Model": "20GAA9901", "UUID": "x"}, "Name": name, "Version": "2.0",
                                                 "Pages": {"Current": ids[-1], "Default": ids[0], "Pages": ids[1:]}}))
    for pid, actions in pages.items():
        pd = d / "Profiles" / sd._folder(pid)
        (pd / "Images").mkdir(parents=True)
        (pd / "Images" / "a.png").write_bytes(b"\x89PNGfake")
        (pd / "manifest.json").write_text(json.dumps({"Controllers": [{"Type": "Keypad", "Actions": actions}]}))


class StreamDeckImportTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patcher = mock.patch.object(sd.icons, "_store", return_value="0123456789abcdef0123.png")
        self.store = patcher.start()
        self.addCleanup(patcher.stop)

    def run_convert(self, actions, slots=None, page2=None):
        pages = {PAGE1: actions}
        if page2 is not None:
            pages[PAGE2] = page2
        build(self.tmp.name, pages)
        return sd.convert(PROFILE, slots or [f"k{i}" for i in range(20)], base=self.tmp.name)

    def test_folder_name_encoding(self):
        self.assertEqual(sd._folder("ccdf147e-e73d-47d2-9e0e-5c2d4a47480f"), "PJFH8WN77L3T57GEBGMKKHQ81SZ")

    def test_openapp_website_and_icon(self):
        profile, skipped = self.run_convert({
            "0,0": act("com.elgato.streamdeck.system.openapp", {"exec": "C:/x/app.exe", "args": ""}, title="App", image="Images/a.png"),
            "1,0": act("com.elgato.streamdeck.system.openapp", {"exec": '"C:/x/app.exe"', "args": "--a b"}),
            "2,0": act("com.elgato.streamdeck.system.website", {"path": "https://example.com"}),
        })
        b = profile["bindings"]
        self.assertEqual(b["k0"], {"type": "run", "value": "C:/x/app.exe", "label": "App", "icon": "0123456789abcdef0123.png"})
        self.assertEqual(b["k1"]["type"], "cmd")
        self.assertEqual(b["k1"]["value"], '"C:/x/app.exe" --a b')
        self.assertEqual(b["k1"]["label"], "openapp")
        self.assertEqual(b["k2"]["value"], "https://example.com")
        self.assertEqual(skipped, [])
        self.assertEqual(profile["id"], "sd-abcdef12")
        self.assertEqual(profile["name"], "Test")

    def test_hotkeys(self):
        profile, skipped = self.run_convert({
            "0,0": act("com.elgato.streamdeck.system.hotkey", {"Hotkeys": [hk(77, ctrl=True, shift=True), BLANK, BLANK]}),
            "1,0": act("com.elgato.streamdeck.system.hotkey", {"Hotkeys": [hk(0x60)]}, title="Num0"),
            "2,0": act("com.elgato.streamdeck.system.hotkey", {"Hotkeys": [hk(0x41, alt=True), hk(0xAF)]}),
        })
        b = profile["bindings"]
        self.assertEqual(b["k0"]["value"], "ctrl+shift+m")
        self.assertEqual(b["k1"]["value"], [{"type": "hotkey", "value": "alt+a"}, {"type": "hotkey", "value": "volume_up"}])
        self.assertEqual(skipped, [{"title": "Num0", "uuid": "com.elgato.streamdeck.system.hotkey", "reason": "unmappable_key"}])

    def test_routine_becomes_multi_with_delay(self):
        routine = act("com.elgato.streamdeck.multiactions.routine", Actions=[{"Actions": [
            act("com.elgato.streamdeck.system.hotkey", {"Hotkeys": [hk(0x70)]}),
            act("com.elgato.streamdeck.multiactions.delay", {"delay": 2500}),
            act("com.elgato.discord.mute"),
        ]}, {"Actions": []}])
        profile, _ = self.run_convert({"0,0": routine})
        self.assertEqual(profile["bindings"]["k0"]["value"], [
            {"type": "hotkey", "value": "f1"}, {"type": "delay", "value": 2500}, {"type": "discord", "value": "mute"}])

    def test_routine2_becomes_toggle(self):
        routine = act("com.elgato.streamdeck.multiactions.routine2", Actions=[
            {"Actions": [act("com.elgato.discord.mute")]},
            {"Actions": [act("com.elgato.discord.deafen")]},
        ])
        profile, _ = self.run_convert({"0,0": routine})
        b = profile["bindings"]["k0"]
        self.assertEqual(b["type"], "toggle")
        self.assertEqual(b["value"], {"a": {"type": "multi", "value": [{"type": "discord", "value": "mute"}]},
                                      "b": {"type": "multi", "value": [{"type": "discord", "value": "deafen"}]}})

    def test_unsupported_and_inner_unsupported_are_skipped(self):
        routine = act("com.elgato.streamdeck.multiactions.routine", title="R", Actions=[{"Actions": [
            act("com.elgato.discord.mute"), act("com.corsair.icue.sensor")]}])
        profile, skipped = self.run_convert({
            "0,0": act("com.elgato.streamdeck.profile.rotate", title="Rot"),
            "1,0": routine,
            "2,0": act("com.elgato.obsstudio.scene"),
            "3,0": act("com.elgato.discord.mute"),
        })
        self.assertEqual(list(profile["bindings"]), ["k0"])
        self.assertEqual([(s["title"], s["uuid"], s["reason"]) for s in skipped], [
            ("Rot", "com.elgato.streamdeck.profile.rotate", "unsupported"),
            ("R", "com.corsair.icue.sensor", "unsupported"),
            ("scene", "com.elgato.obsstudio.scene", "missing_setting"),
        ])

    def test_slot_overflow_and_reading_order_across_pages(self):
        mute = "com.elgato.discord.mute"
        profile, skipped = self.run_convert({"1,0": act(mute, title="p1 r0c1"), "0,1": act(mute, title="p1 r1c0"),
                                             "0,0": act(mute, title="p1 r0c0")},
                                            slots=["a", "b", "c", "d"],
                                            page2={"0,0": act(mute, title="p2 first"), "1,0": act(mute, title="p2 second")})
        self.assertEqual([(k, v["label"]) for k, v in profile["bindings"].items()],
                         [("a", "p1 r0c0"), ("b", "p1 r0c1"), ("c", "p1 r1c0"), ("d", "p2 first")])
        self.assertEqual(skipped, [{"title": "p2 second", "uuid": mute, "reason": "no_free_key"}])

    def test_find_profiles_and_unknown_id(self):
        self.assertEqual(sd.find_profiles(Path(self.tmp.name) / "missing"), [])
        build(self.tmp.name, {PAGE1: {"0,0": act("com.elgato.discord.mute")}, PAGE2: {"0,0": act("x.y"), "1,0": act("x.z")}})
        self.assertEqual(sd.find_profiles(self.tmp.name),
                         [{"id": PROFILE, "name": "Test", "model": "20GAA9901", "pages": 2, "actions": 3}])
        with self.assertRaises(ActionError) as e:
            sd.convert("nope", ["a"], base=self.tmp.name)
        self.assertEqual(e.exception.code, "sd_profile_not_found")


if __name__ == "__main__":
    unittest.main()
