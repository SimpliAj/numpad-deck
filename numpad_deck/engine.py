"""Reads the deck device, decides tap vs. hold and runs actions."""
import json
import re
import subprocess
import threading
import time

from . import actions, driver, icons, osd, padfilter
from .errors import describe
from .state import NUMPAD_SLOTS, active_profile, find_binding, has_action, legend, lock, save_config, state

HOLD_SECONDS = 0.45
DOUBLE_SECONDS = 0.3


def _seconds(key, default):
    """Timing from the settings (milliseconds), falling back to the defaults above."""
    ms = state["config"].get(key)
    return min(max(ms, 100), 2000) / 1000 if isinstance(ms, (int, float)) else default
REPEAT_DELAY, REPEAT_EVERY = 0.4, 0.12
_names = {}


def device_match(hwid):
    """The stable part of a hardware id that identifies one device model."""
    m = re.search(r"VID_([0-9A-F]{4})&PID_([0-9A-F]{4})", hwid, re.I)
    return f"VID_{m.group(1)}&PID_{m.group(2)}".upper() if m else hwid.split("\\")[-1].upper()


def device_name(match):
    """Friendly USB name ("2.4G Dongle", "ps2avrGB"); looked up once in the background."""
    if match not in _names:
        _names[match] = ""

        def lookup():
            if not match.startswith("VID_"):
                return
            ps =("Get-PnpDevice -PresentOnly | Where-Object InstanceId -like 'USB\\" + match + "*' | "
                  "ForEach-Object { (Get-PnpDeviceProperty -InstanceId $_.InstanceId -KeyName DEVPKEY_Device_BusReportedDeviceDesc).Data } | "
                  "Where-Object { $_ } | Select-Object -First 1")
            try:
                out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True,
                                     timeout=15, creationflags=subprocess.CREATE_NO_WINDOW).stdout.strip()
                _names[match] = out
            except (OSError, subprocess.SubprocessError):
                pass

        threading.Thread(target=lookup, daemon=True).start()
    return _names[match]


def osd_message(action):
    """Text and on/off state for the on-screen toast after an action ran."""
    from .desktop import language
    from .integrations import homeassistant
    from .integrations.discord import client as discord

    words = osd.TEXT[language()]
    kind, value, label = action.get("type"), action.get("value"), action.get("label")
    if kind == "discord":
        if value == "deafen":
            deaf = discord.voice.get("deaf")
            return words["deaf_on" if deaf else "deaf_off"], "off" if deaf else "on"
        muted = discord.voice.get("mute")
        return words["mic_off" if muted else "mic_on"], "off" if muted else "on"
    if kind == "homeassistant" and value in homeassistant.entities:
        e = homeassistant.entities[value]
        on = e["state"] == "on"
        return f"{label or e['name']}: {words['on' if on else 'off']}", "on" if on else "off"
    if kind == "profile":
        cfg = state["config"]
        return next((p["name"] for p in cfg["profiles"] if p["id"] == state["manual_profile"]), label or ""), None
    return label or (value if isinstance(value, str) else ""), None


toggles = set()  # identities of two-state keys currently in their second state


# Grid position (x, y, w, h) of every numpad slot, the same arrangement the dashboard draws.
PAD_GRID = {"num": (0, 0, 1, 1), "div": (1, 0, 1, 1), "mul": (2, 0, 1, 1), "sub": (3, 0, 1, 1),
            "7": (0, 1, 1, 1), "8": (1, 1, 1, 1), "9": (2, 1, 1, 1), "add": (3, 1, 1, 2),
            "4": (0, 2, 1, 1), "5": (1, 2, 1, 1), "6": (2, 2, 1, 1),
            "1": (0, 3, 1, 1), "2": (1, 3, 1, 1), "3": (2, 3, 1, 1), "enter": (3, 3, 1, 2),
            "0": (0, 4, 2, 1), "dot": (2, 4, 1, 1)}


def _icon_file(name):
    if not name:
        return ""
    path = icons.DIR / name
    if name.endswith(".svg"):
        path = icons.DIR / (name + ".png")  # Tk can't draw SVG; the dashboard rasterizes a twin
    return str(path) if path.exists() else ""


def pad_data():
    """What the pad overlay shows: every key in its real position with what it does right now."""
    cfg = state["config"]
    profile = active_profile(cfg)
    if cfg.get("layout") == "free":
        cells = [(code, (i % 4, i // 4, 1, 1)) for i, code in enumerate(cfg["keys"])]
    else:
        cells = [(cfg["keymap"].get(slot, code), PAD_GRID[slot]) for slot, code in NUMPAD_SLOTS.items()]
    keys = []
    for code, (x, y, w, h) in cells:
        b = find_binding(cfg, code) or {}
        bound = has_action(b)
        name = b.get("label") or (b.get("value") if isinstance(b.get("value"), str) else "") or b.get("type", "")
        keys.append({"x": x, "y": y, "w": w, "h": h, "legend": legend(cfg, code), "label": name if bound else "",
                     "color": b.get("color", "") if bound else "", "icon": _icon_file(b.get("icon")) if bound else "",
                     "type": b.get("type") or (b.get("hold") or {}).get("type", ""), "bound": bound,
                     "on": bound and b.get("type") == "toggle" and f"{profile['id']}:{code}" in toggles})
    rows = max((k["y"] + k["h"] for k in keys), default=1)
    from .desktop import language
    subtitle = f"{osd.TEXT[language()]['layer']} {state['layer']}" if state.get("layer") else ""
    return {"title": profile["name"], "subtitle": subtitle, "cols": 4, "rows": rows, "keys": keys,
            "scale": cfg.get("overlay_scale", 1), "position": cfg.get("overlay_position", "bottom"),
            "opacity": cfg.get("overlay_opacity", 1)}


def toggle_overview():
    if osd.pad_visible:
        osd.hide_pad()
    else:
        osd.show_pad(pad_data(), int(state["config"].get("overlay_seconds", 8)) * 1000)


def fire(action, entry=None, kind="tap", ident=None):
    if entry is not None:
        entry.update(action=action.get("label") or (action.get("value") if isinstance(action.get("value"), str) else ""),
                     type=action.get("type"), kind=kind, ok=True)
    try:
        shown = action
        if action.get("type") == "toggle":
            ident = ident or json.dumps(action, sort_keys=True)
            second = ident in toggles
            shown = (action.get("value") or {}).get("b" if second else "a") or {}
            actions.run(shown)
            toggles.symmetric_difference_update({ident})
            state["toggles"] = sorted(toggles)
            shown = {**shown, "label": shown.get("label") or action.get("label")}
        elif action.get("type") == "system" and action.get("value") in ("cheatsheet", "overview"):
            toggle_overview()
            return
        else:
            result = actions.run(action)
            if action.get("type") == "audio" and result:
                shown = {**action, "label": result}
            elif action.get("type") == "appvol" and result:
                name = result["app"].removesuffix(".exe")
                shown = {**action, "label": f"{name}: {'🔇' if result['muted'] else str(result['volume']) + ' %'}"}
        if state["config"].get("osd", True):
            text, on = osd_message(shown)
            if text:
                osd.show(text, on)
    except Exception as e:
        err = describe(e)
        if entry is not None:
            entry.update(ok=False, error=err)
        with lock:
            state["last_error"] = {**err, "action": action.get("label") or action.get("type"), "t": time.time()}


def _bg(*args, **kwargs):
    threading.Thread(target=fire, args=args, kwargs=kwargs, daemon=True).start()


class Press:
    """One press of a key with hold, double-tap or repeat behaviour."""

    def __init__(self, binding, entry, ident):
        self.b, self.entry, self.ident = binding, entry, ident
        self.done = self.waiting = self.repeating = False
        self.hold_timer = self.tap_timer = None
        if (binding.get("hold") or {}).get("type"):
            self.hold_timer = threading.Timer(_seconds("hold_ms", HOLD_SECONDS), self.hold)
            self.hold_timer.start()
        elif binding.get("repeat") and binding.get("type"):
            self.repeating = True
            threading.Thread(target=self._repeat, daemon=True).start()

    def _repeat(self):
        fire(self.b, self.entry, ident=self.ident)
        time.sleep(REPEAT_DELAY)
        while self.repeating:
            fire(self.b, ident=self.ident)
            time.sleep(REPEAT_EVERY)

    def hold(self):
        self.done = True
        fire(self.b["hold"], self.entry, "hold", ident=self.ident + ":hold")

    def press_again(self):
        """A second press inside the double-tap window."""
        if not self.waiting:
            return False
        self.tap_timer.cancel()
        self.waiting, self.done = False, True
        _bg(self.b["double"], self.entry, "double", ident=self.ident + ":double")
        return True

    def release(self):
        """True while the press still waits for a possible second tap."""
        if self.hold_timer:
            self.hold_timer.cancel()
        if self.repeating:
            self.repeating = False
            return False
        if self.done:
            return False
        if (self.b.get("double") or {}).get("type"):
            self.waiting = True
            self.tap_timer = threading.Timer(_seconds("double_ms", DOUBLE_SECONDS), self.single)
            self.tap_timer.start()
            return True
        self.single()
        return False

    def single(self):
        self.waiting, self.done = False, True
        if self.b.get("type"):
            _bg(self.b, self.entry, ident=self.ident)


def needs_press(binding):
    return bool((binding.get("hold") or {}).get("type") or (binding.get("double") or {}).get("type")
                or (binding.get("repeat") and binding.get("type")))


def change_device(cfg, match):
    """Switch the deck device. Unassigned keys type normally afterwards, so picking the main keyboard
    by mistake never locks it; the dashboard offers an undo."""
    if match == cfg.get("device"):
        return
    state["device_changed"] = {"previous": cfg.get("device", ""), "t": time.time()}
    cfg["device"] = match
    cfg["passthrough_unbound"] = True
    save_config(cfg)


def _learn(cfg, slot, key_id):
    if slot == "_new":
        if key_id not in cfg["keys"]:
            cfg["keys"].append(key_id)
    else:
        cfg["keymap"][slot] = key_id
    save_config(cfg)


def refresh_devices(slots=()):
    """Connected keyboards and whether the filter sits where it should. `slots`: matches the driver has a slot for."""
    found = padfilter.devices()
    match = (state["config"].get("device") or "").upper()
    # One entry per device model; composite devices show up as several keyboards.
    listed = {}
    for d in found:
        listed.setdefault(d["match"], {"match": d["match"], "hwid": d["hwid"], "name": device_name(d["match"]),
                                       "selected": d["match"] == match})
    status = padfilter.status(found, match, padfilter.has(padfilter.class_filters())) if match else "ok"
    if status == "ok" and match in listed and match not in slots:
        status = "restart"  # all 10 slots used up by reconnects of the deck itself
    with lock:
        state["driver"] = "ok" if padfilter.DRIVER_FILE.exists() else "missing"
        state["filter"] = status
        state["keyboards"] = list(listed.values())


def identify():
    """Make the keyboard whose key is pressed next the deck device."""
    match = padfilter.wait_for_key(lambda: state["identify"])
    if match:
        change_device(state["config"], match)
    state["identify"] = False


def capture_loop():
    # The driver only runs once a device uses it, so keep trying until the deck device is set up.
    ctx = None
    targets, filtered, last_scan, held, presses = set(), None, 0.0, set(), {}
    stroke = driver.Stroke()
    while True:
        if time.monotonic() - last_scan > 2:
            last_scan = time.monotonic()
            ctx = ctx or driver.create_context()
            ids = driver.keyboards(ctx) if ctx else {}
            refresh_devices({device_match(h) for h in ids.values() if h})
            match = (state["config"].get("device") or "").upper()
            targets = {d for d, h in ids.items() if match and h and device_match(h) == match}
            if ctx and targets != filtered:
                driver.set_filters(ctx, targets)
                filtered = targets
            driver.current["ctx"], driver.current["device"] = ctx, min(targets, default=None)
            with lock:
                state["connected"] = bool(targets)
                state["hwid"] = next((ids[d] for d in targets), "")

        if not ctx:
            time.sleep(0.5)
            continue
        device = driver.wait(ctx, stroke)
        if not device:
            continue
        key_id, up = driver.key_id(stroke), driver.is_up(stroke)

        if device not in targets or state["paused"] or state["identify"]:
            driver.send(ctx, device, stroke)
            continue

        cfg = state["config"]
        if state["learn"] and not up:
            _learn(cfg, state["learn"], key_id)
            state["learn"] = None
            held.add(key_id)
            continue

        if up and key_id == state.get("layer_key"):
            state["layer"] = state["layer_key"] = None
            if cfg.get("layer_overlay", True):
                osd.hide_pad()
        binding = find_binding(cfg, key_id)
        with lock:
            if up:
                held.discard(key_id)
                p = presses.get(key_id)
                if p and not p.release():
                    presses.pop(key_id, None)
            elif key_id not in held:
                held.add(key_id)
                state["last_key"] = key_id
                state["last_seq"] += 1
                p = presses.get(key_id)
                if not (p and p.press_again()):
                    ident = f"{active_profile(cfg)['id']}:{key_id}"
                    entry = {"key": key_id, "t": time.time(), "profile": active_profile(cfg)["name"]}
                    state["recent"] = (state["recent"] + [entry])[-200:]
                    if binding and binding.get("type") == "layer":
                        state["layer"], state["layer_key"] = str(binding.get("value") or "2"), key_id
                        entry.update(action=binding.get("label") or "", type="layer", kind="tap", ok=True)
                        if cfg.get("layer_overlay", True):
                            osd.show_pad(pad_data(), 0)
                    elif binding and needs_press(binding):
                        presses[key_id] = Press(binding, entry, ident)
                    elif binding and binding.get("type"):
                        _bg(binding, entry, ident=ident)
            state["down"] = sorted(held)
        if not binding and cfg.get("passthrough_unbound", True):
            driver.send(ctx, device, stroke)
