"""Config on disk, live app state and profile resolution."""
import ctypes
import json
import os
import threading
import time
from ctypes import wintypes

from . import paths

# Standard numpad slots and the scancode most numpads send for them.
NUMPAD_SLOTS = {
    "num": "45", "div": "e035", "mul": "37", "sub": "4a",
    "7": "47", "8": "48", "9": "49", "add": "4e",
    "4": "4b", "5": "4c", "6": "4d",
    "1": "4f", "2": "50", "3": "51", "enter": "e01c",
    "0": "52", "dot": "53",
}

DEFAULT_CONFIG = {
    "device": "",
    "layout": "numpad",
    "keymap": {},
    "keys": [],
    "key_names": {},
    "language": "",
    "passthrough_unbound": True,
    "osd": True,
    "layer_overlay": True,
    "overlay_position": "bottom",
    "overlay_scale": 1.0,
    "overlay_seconds": 8,
    "overlay_opacity": 1.0,
    "profiles": [{"id": "standard", "name": "Standard", "apps": [], "bindings": {}}],
}


def migrate(cfg):
    if "profiles" not in cfg:
        cfg["profiles"] = [{"id": "standard", "name": "Standard", "apps": [], "bindings": cfg.pop("bindings", {})}]
    for key, value in DEFAULT_CONFIG.items():
        cfg.setdefault(key, json.loads(json.dumps(value)))
    # The old prototype collected unknown keys here.
    for code in cfg.pop("extra_keys", []):
        if code not in cfg["keys"]:
            cfg["keys"].append(code)
    return cfg


def load_config():
    if paths.CONFIG.exists():
        return migrate(json.loads(paths.CONFIG.read_text(encoding="utf-8")))
    cfg = migrate({})
    save_config(cfg)
    return cfg


def save_config(cfg):
    paths.CONFIG.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")


state = {
    "config": None,
    "connected": False, "hwid": "", "driver": "ok", "filter": "ok", "keyboards": [],
    "last_key": None, "last_seq": 0, "recent": [], "down": [], "last_error": None,
    "paused": False, "identify": False, "learn": None, "device_changed": None, "layer": None, "layer_key": None, "toggles": [],
    "update": None,
    "app": "", "recent_apps": [], "manual_profile": "standard", "active_profile": "standard",
}
lock = threading.Lock()


def init():
    state["config"] = load_config()


def set_config(cfg):
    with lock:
        state["config"] = migrate(cfg)
    save_config(state["config"])


# --- Profiles -------------------------------------------------------------

user32 = ctypes.WinDLL("user32")
kernel32 = ctypes.WinDLL("kernel32")
kernel32.OpenProcess.restype = ctypes.c_void_p
kernel32.QueryFullProcessImageNameW.argtypes = [ctypes.c_void_p, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]


def foreground_exe():
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), ctypes.byref(pid))
    h = kernel32.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        buf, n = ctypes.create_unicode_buffer(260), wintypes.DWORD(260)
        return os.path.basename(buf.value).lower() if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)) else ""
    finally:
        kernel32.CloseHandle(h)


def active_profile(cfg):
    profiles = cfg["profiles"]
    for p in profiles:
        if state["app"] and state["app"] in [a.lower() for a in p.get("apps", [])]:
            return p
    return next((p for p in profiles if p["id"] == state["manual_profile"]), profiles[0])


def has_action(binding):
    return bool(binding and (binding.get("type") or (binding.get("hold") or {}).get("type")
                             or (binding.get("double") or {}).get("type")))


def find_binding(cfg, key_id):
    active, standard = active_profile(cfg), cfg["profiles"][0]
    layer = state.get("layer")
    if layer:
        # A held layer key: its layer wins, free keys fall through to the normal layout.
        for p in (active, standard):
            b = p.get("layers", {}).get(layer, {}).get(key_id)
            if has_action(b):
                return b
    b = active["bindings"].get(key_id)
    return b if has_action(b) else standard["bindings"].get(key_id)


SLOT_LEGENDS = {"num": "Num", "div": "/", "mul": "*", "sub": "-", "add": "+", "enter": "Enter", "dot": ","}


def legend(cfg, key_id):
    if cfg.get("layout") == "free":
        return cfg.get("key_names", {}).get(key_id) or "#" + key_id
    for slot, code in NUMPAD_SLOTS.items():
        if cfg.get("keymap", {}).get(slot, code) == key_id:
            return SLOT_LEGENDS.get(slot, slot)
    return "#" + key_id


def switch_profile(value):
    ids = [p["id"] for p in state["config"]["profiles"]]
    if value == "_next":
        cur = state["manual_profile"] if state["manual_profile"] in ids else ids[0]
        value = ids[(ids.index(cur) + 1) % len(ids)]
    if value in ids:
        state["manual_profile"] = value


def watch_foreground():
    while True:
        exe = foreground_exe()
        with lock:
            if exe and exe != state["app"]:
                state["app"] = exe
                state["recent_apps"] = ([exe] + [a for a in state["recent_apps"] if a != exe])[:12]
            state["active_profile"] = active_profile(state["config"])["id"]
        time.sleep(0.3)
