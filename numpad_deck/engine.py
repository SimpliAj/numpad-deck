"""Reads the deck device, decides tap vs. hold and runs actions."""
import re
import subprocess
import threading
import time

from . import actions, driver
from .errors import describe
from .state import active_profile, find_binding, lock, save_config, state

HOLD_SECONDS = 0.45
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


def fire(action, entry=None, kind="tap"):
    if entry is not None:
        entry.update(action=action.get("label") or (action.get("value") if isinstance(action.get("value"), str) else ""),
                     type=action.get("type"), kind=kind, ok=True)
    try:
        actions.run(action)
    except Exception as e:
        err = describe(e)
        if entry is not None:
            entry.update(ok=False, error=err)
        with lock:
            state["last_error"] = {**err, "action": action.get("label") or action.get("type"), "t": time.time()}


class Press:
    """A key with a long-press action: decide tap vs. hold on release or after HOLD_SECONDS."""

    def __init__(self, binding, entry):
        self.binding, self.entry, self.fired = binding, entry, False
        self.timer = threading.Timer(HOLD_SECONDS, self.hold)
        self.timer.start()

    def hold(self):
        self.fired = True
        fire(self.binding["hold"], self.entry, "hold")

    def release(self):
        self.timer.cancel()
        if not self.fired and self.binding.get("type"):
            threading.Thread(target=fire, args=(self.binding, self.entry), daemon=True).start()


def _learn(cfg, slot, key_id):
    if slot == "_new":
        if key_id not in cfg["keys"]:
            cfg["keys"].append(key_id)
    else:
        cfg["keymap"][slot] = key_id
    save_config(cfg)


def capture_loop():
    ctx = driver.create_context()
    if not ctx:
        state["driver"] = "missing"
        return
    targets, filtered, last_scan, held, presses = set(), None, 0.0, set(), {}
    stroke = driver.Stroke()
    while True:
        if time.monotonic() - last_scan > 2:
            last_scan = time.monotonic()
            ids = driver.keyboards(ctx)
            match = (state["config"].get("device") or "").upper()
            targets = {d for d, h in ids.items() if match and h and device_match(h) == match}
            want = {d for d, h in ids.items() if h} if state["identify"] else targets
            if want != filtered:
                driver.set_filters(ctx, want)
                filtered = want
            driver.current["ctx"], driver.current["device"] = ctx, min(targets, default=None)
            with lock:
                state["connected"] = bool(targets)
                state["hwid"] = next((ids[d] for d in targets), "")
                # One entry per device model; composite devices show up as several keyboards.
                listed = {}
                for d, h in sorted(ids.items()):
                    if h:
                        entry = listed.setdefault(device_match(h), {"match": device_match(h), "hwid": h,
                                                                    "name": device_name(device_match(h)), "selected": False})
                        entry["selected"] |= d in targets
                state["keyboards"] = list(listed.values())

        device = driver.wait(ctx, stroke)
        if not device:
            continue
        key_id, up = driver.key_id(stroke), driver.is_up(stroke)

        if state["identify"] and device not in targets:
            driver.send(ctx, device, stroke)
            if not up:
                cfg = state["config"]
                cfg["device"] = device_match(driver.hardware_id(ctx, device))
                save_config(cfg)
                state["identify"] = False
                last_scan = 0
            continue
        if device not in targets or state["paused"]:
            driver.send(ctx, device, stroke)
            continue

        cfg = state["config"]
        if state["learn"] and not up:
            _learn(cfg, state["learn"], key_id)
            state["learn"] = None
            held.add(key_id)
            continue

        binding = find_binding(cfg, key_id)
        with lock:
            if up:
                held.discard(key_id)
                if key_id in presses:
                    presses.pop(key_id).release()
            elif key_id not in held:
                held.add(key_id)
                state["last_key"] = key_id
                state["last_seq"] += 1
                entry = {"key": key_id, "t": time.time(), "profile": active_profile(cfg)["name"]}
                state["recent"] = (state["recent"] + [entry])[-200:]
                if binding and (binding.get("hold") or {}).get("type"):
                    presses[key_id] = Press(binding, entry)
                elif binding and binding.get("type"):
                    threading.Thread(target=fire, args=(binding, entry), daemon=True).start()
            state["down"] = sorted(held)
        if not binding and cfg.get("passthrough_unbound", True):
            driver.send(ctx, device, stroke)
