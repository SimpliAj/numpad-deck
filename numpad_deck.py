import base64
import ctypes
import hashlib
import json
import os
import struct
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import webbrowser
import winreg
from ctypes import wintypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pystray
import websocket
from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
CONFIG_PATH = HERE / "config.json"
PORT = 8765

DEFAULT_CONFIG = {
    "device": "VID_20A0&PID_422D",
    "passthrough_unbound": True,
    "bindings": {
        "e035": {"label": "Mute", "type": "discord", "value": "mute"},
        "37": {"label": "Deafen", "type": "discord", "value": "deafen"},
        "4a": {"label": "Leiser", "type": "hotkey", "value": "volume_down"},
        "4e": {"label": "Lauter", "type": "hotkey", "value": "volume_up"},
        "e01c": {"label": "Play/Pause", "type": "hotkey", "value": "media_play_pause"},
    },
}

# --- Interception ---------------------------------------------------------

KEY_UP, KEY_E0, KEY_E1 = 0x01, 0x02, 0x04
FILTER_ALL = 0xFFFF
MAX_KEYBOARD = 10


class KeyStroke(ctypes.Structure):
    _fields_ = [("code", ctypes.c_ushort), ("state", ctypes.c_ushort), ("information", ctypes.c_uint)]


class Stroke(ctypes.Union):
    # sizeof(InterceptionStroke) == sizeof(InterceptionMouseStroke) == 20
    _fields_ = [("key", KeyStroke), ("raw", ctypes.c_char * 20)]


Predicate = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_int)

ic = ctypes.CDLL(str(HERE / "interception.dll"))
ic.interception_create_context.restype = ctypes.c_void_p
ic.interception_set_filter.argtypes = [ctypes.c_void_p, Predicate, ctypes.c_ushort]
ic.interception_wait_with_timeout.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
ic.interception_receive.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.POINTER(Stroke), ctypes.c_uint]
ic.interception_send.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.POINTER(Stroke), ctypes.c_uint]
ic.interception_get_hardware_id.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint]
ic.interception_get_hardware_id.restype = ctypes.c_uint


driver = {"ctx": None, "device": None}


def hardware_id(ctx, device):
    buf = ctypes.create_unicode_buffer(500)
    n = ic.interception_get_hardware_id(ctx, device, buf, ctypes.sizeof(buf))
    return buf.value if n else ""


# --- Key sending ----------------------------------------------------------

ULONG_PTR = ctypes.c_size_t


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class INPUT(ctypes.Structure):
    class _U(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _U)]


user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
user32.MapVirtualKeyW.argtypes = [wintypes.UINT, wintypes.UINT]

KEYEVENTF_EXTENDEDKEY, KEYEVENTF_KEYUP, KEYEVENTF_UNICODE = 0x1, 0x2, 0x4

VK = {
    "ctrl": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B,
    "enter": 0x0D, "esc": 0x1B, "tab": 0x09, "space": 0x20, "backspace": 0x08,
    "delete": 0x2E, "insert": 0x2D, "home": 0x24, "end": 0x23, "pgup": 0x21, "pgdn": 0x22,
    "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28, "printscreen": 0x2C,
    "volume_mute": 0xAD, "volume_down": 0xAE, "volume_up": 0xAF,
    "media_next": 0xB0, "media_prev": 0xB1, "media_stop": 0xB2, "media_play_pause": 0xB3,
}
VK.update({f"f{i}": 0x6F + i for i in range(1, 25)})
VK.update({c: ord(c.upper()) for c in "abcdefghijklmnopqrstuvwxyz0123456789"})
EXTENDED_VK = {0x5B, 0x2E, 0x2D, 0x24, 0x23, 0x21, 0x22, 0x25, 0x26, 0x27, 0x28, 0x2C,
               0xAD, 0xAE, 0xAF, 0xB0, 0xB1, 0xB2, 0xB3}


def _key_input(vk, up):
    flags = (KEYEVENTF_KEYUP if up else 0) | (KEYEVENTF_EXTENDEDKEY if vk in EXTENDED_VK else 0)
    i = INPUT(type=1)
    i.ki = KEYBDINPUT(vk, user32.MapVirtualKeyW(vk, 0), flags, 0, 0)
    return i


def _send(inputs):
    arr = (INPUT * len(inputs))(*inputs)
    user32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT))


def send_hotkey(combo):
    vks = []
    for part in combo.lower().replace(" ", "").split("+"):
        if part not in VK:
            raise ValueError(f"Unbekannte Taste: {part}")
        vks.append(VK[part])
    ctx, device = driver["ctx"], driver["device"]
    if not device:
        _send([_key_input(v, False) for v in vks] + [_key_input(v, True) for v in reversed(vks)])
        return
    # Through the driver the keys look like real hardware; Discord ignores injected SendInput keys.
    strokes = []
    for vk, up in [(v, False) for v in vks] + [(v, True) for v in reversed(vks)]:
        sc = user32.MapVirtualKeyW(vk, 4)  # MAPVK_VK_TO_VSC_EX
        s = Stroke()
        s.key.code = sc & 0xFF
        s.key.state = (KEY_UP if up else 0) | (KEY_E0 if sc >> 8 == 0xE0 else 0)
        strokes.append(s)
    for s in strokes:
        ic.interception_send(ctx, device, ctypes.byref(s), 1)


def send_text(text):
    inputs = []
    for ch in text:
        for up in (False, True):
            i = INPUT(type=1)
            i.ki = KEYBDINPUT(0, ord(ch), KEYEVENTF_UNICODE | (KEYEVENTF_KEYUP if up else 0), 0, 0)
            inputs.append(i)
    _send(inputs)


SYSTEM_ACTIONS = {
    "lock": lambda: user32.LockWorkStation(),
    "monitor_off": lambda: user32.PostMessageW(0xFFFF, 0x0112, 0xF170, 2),
}

# --- Discord RPC (local IPC pipe, needs an own Discord application) --------

DISCORD_PATH = HERE / "discord.json"
DISCORD_SCOPES = ["rpc", "rpc.voice.read", "rpc.voice.write"]
DISCORD_REDIRECT = "http://127.0.0.1"
DISCORD_FIELDS = {"mute": "mute", "deafen": "deaf"}


class DiscordRPC:
    def __init__(self):
        self.pipe = None
        self.lock = threading.Lock()
        self.status = "nicht eingerichtet" if not self.creds().get("client_id") else "nicht verbunden"
        self.voice = {}

    def creds(self):
        return json.loads(DISCORD_PATH.read_text(encoding="utf-8")) if DISCORD_PATH.exists() else {}

    def save_creds(self, creds):
        DISCORD_PATH.write_text(json.dumps(creds, indent=2), encoding="utf-8")

    def _write(self, op, payload):
        data = json.dumps(payload).encode()
        self.pipe.write(struct.pack("<II", op, len(data)) + data)

    def _read(self):
        op, n = struct.unpack("<II", self.pipe.read(8))
        msg = json.loads(self.pipe.read(n))
        if op == 2:
            raise ConnectionError(msg.get("message"))
        return msg

    def _cmd(self, cmd, args):
        nonce = str(uuid.uuid4())
        self._write(1, {"cmd": cmd, "args": args, "nonce": nonce})
        while True:
            msg = self._read()
            if msg.get("nonce") == nonce:
                if msg.get("evt") == "ERROR":
                    raise RuntimeError(msg["data"].get("message"))
                return msg["data"]

    def _token(self, creds, **grant):
        body = urllib.parse.urlencode({"client_id": creds["client_id"], "client_secret": creds["client_secret"], **grant})
        req = urllib.request.Request("https://discord.com/api/oauth2/token", data=body.encode(), headers={
            "Content-Type": "application/x-www-form-urlencoded", "User-Agent": "NumpadDeck (local, 1.0)"})
        with urllib.request.urlopen(req, timeout=15) as r:
            tok = json.load(r)
        creds.update(access_token=tok["access_token"], refresh_token=tok["refresh_token"])
        self.save_creds(creds)

    def _close(self):
        if self.pipe:
            try:
                self.pipe.close()
            except OSError:
                pass
        self.pipe = None

    def _connect(self):
        creds = self.creds()
        if not creds.get("client_id") or not creds.get("client_secret"):
            self.status = "nicht eingerichtet"
            raise RuntimeError("Discord ist noch nicht eingerichtet")
        for i in range(10):
            try:
                self.pipe = open(rf"\\.\pipe\discord-ipc-{i}", "r+b", buffering=0)
                break
            except OSError:
                pass
        else:
            self.status = "Discord läuft nicht"
            raise RuntimeError("Discord läuft nicht")
        self._write(0, {"v": 1, "client_id": creds["client_id"]})
        self._read()
        if creds.get("access_token"):
            try:
                self._cmd("AUTHENTICATE", {"access_token": creds["access_token"]})
                return
            except RuntimeError:
                pass
            try:
                self._token(creds, grant_type="refresh_token", refresh_token=creds["refresh_token"])
                self._cmd("AUTHENTICATE", {"access_token": creds["access_token"]})
                return
            except (RuntimeError, urllib.error.HTTPError):
                pass
        self.status = "In Discord auf „Autorisieren“ klicken"
        code = self._cmd("AUTHORIZE", {"client_id": creds["client_id"], "scopes": DISCORD_SCOPES})["code"]
        self._token(creds, grant_type="authorization_code", code=code, redirect_uri=DISCORD_REDIRECT)
        self._cmd("AUTHENTICATE", {"access_token": creds["access_token"]})

    def run(self, fn):
        with self.lock:
            for attempt in range(2):
                try:
                    if not self.pipe:
                        self._connect()
                    result = fn()
                    self.voice = self._cmd("GET_VOICE_SETTINGS", {})
                    self.status = "verbunden"
                    return result
                except urllib.error.HTTPError as e:
                    self._close()
                    self.status = f"Anmeldung fehlgeschlagen ({e.code}): Client-ID, Secret und Redirect {DISCORD_REDIRECT} prüfen"
                    raise RuntimeError(self.status)
                except RuntimeError as e:
                    self._close()
                    self.status = str(e)
                    raise
                except (OSError, struct.error, ConnectionError, json.JSONDecodeError):
                    self._close()
                    if attempt:
                        self.status = "Verbindung zu Discord verloren"
                        raise RuntimeError(self.status)

    def toggle(self, what):
        field = DISCORD_FIELDS[what]
        self.run(lambda: self._cmd("SET_VOICE_SETTINGS", {field: not self._cmd("GET_VOICE_SETTINGS", {})[field]}))

    def connect(self):
        try:
            self.run(lambda: None)
        except Exception:
            pass


discord = DiscordRPC()


# --- Home Assistant, OBS, webhooks ----------------------------------------

INTEG_PATH = HERE / "integrations.json"
HA_DOMAINS = ("light", "switch", "fan", "scene", "script", "input_boolean", "cover", "media_player", "button", "automation")
HA_SERVICE = {"scene": "turn_on", "script": "turn_on", "button": "press"}
integ_status = {"homeassistant": "nicht eingerichtet", "obs": "nicht eingerichtet"}
ha_entities = {}


def integ():
    return json.loads(INTEG_PATH.read_text(encoding="utf-8")) if INTEG_PATH.exists() else {}


def save_integ(name, values):
    data = integ()
    data[name] = values
    INTEG_PATH.write_text(json.dumps(data, indent=2), encoding="utf-8")


def ha_request(method, path, body=None):
    c = integ().get("homeassistant") or {}
    if not c.get("url") or not c.get("token"):
        raise RuntimeError("Home Assistant ist nicht eingerichtet")
    req = urllib.request.Request(c["url"].rstrip("/") + path, method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": f"Bearer {c['token']}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=8) as r:
        return json.load(r)


def ha_action(entity):
    domain = entity.split(".")[0]
    ha_request("POST", f"/api/services/{domain}/{HA_SERVICE.get(domain, 'toggle')}", {"entity_id": entity})
    ha_refresh()


def ha_refresh():
    global ha_entities
    try:
        states = ha_request("GET", "/api/states")
    except RuntimeError as e:
        integ_status["homeassistant"] = str(e)
        return
    except urllib.error.HTTPError as e:
        integ_status["homeassistant"] = "Token ungültig" if e.code == 401 else f"Fehler {e.code}"
        return
    except OSError:
        integ_status["homeassistant"] = "nicht erreichbar"
        return
    ha_entities = {s["entity_id"]: {"name": s["attributes"].get("friendly_name") or s["entity_id"], "state": s["state"]}
                   for s in states if s["entity_id"].split(".")[0] in HA_DOMAINS}
    integ_status["homeassistant"] = "verbunden"


def watch_ha():
    while True:
        if (integ().get("homeassistant") or {}).get("token"):
            ha_refresh()
        time.sleep(5)


def obs_call(*requests):
    c = integ().get("obs") or {}
    try:
        ws = websocket.create_connection(c.get("url") or "ws://127.0.0.1:4455", timeout=3)
    except OSError:
        integ_status["obs"] = "OBS läuft nicht oder WebSocket ist aus"
        raise RuntimeError(integ_status["obs"])
    try:
        hello = json.loads(ws.recv())["d"]
        ident = {"rpcVersion": 1}
        auth = hello.get("authentication")
        if auth:
            secret = base64.b64encode(hashlib.sha256((c.get("password", "") + auth["salt"]).encode()).digest()).decode()
            ident["authentication"] = base64.b64encode(hashlib.sha256((secret + auth["challenge"]).encode()).digest()).decode()
        ws.send(json.dumps({"op": 1, "d": ident}))
        try:
            json.loads(ws.recv())
        except websocket.WebSocketException:
            integ_status["obs"] = "Passwort falsch"
            raise RuntimeError("OBS: Passwort falsch")
        results = []
        for kind, data in requests:
            rid = str(uuid.uuid4())
            ws.send(json.dumps({"op": 6, "d": {"requestType": kind, "requestId": rid, "requestData": data}}))
            while True:
                m = json.loads(ws.recv())
                if m["op"] == 7 and m["d"]["requestId"] == rid:
                    break
            status = m["d"]["requestStatus"]
            if not status["result"]:
                raise RuntimeError(f"OBS: {status.get('comment') or kind}")
            results.append(m["d"].get("responseData") or {})
        integ_status["obs"] = "verbunden"
        return results
    finally:
        ws.close()


def obs_action(value):
    kind, _, arg = value.partition(":")
    if kind == "scene":
        obs_call(("SetCurrentProgramScene", {"sceneName": arg}))
    elif kind == "mute":
        obs_call(("ToggleInputMute", {"inputName": arg}))
    elif kind == "record":
        obs_call(("ToggleRecord", {}))
    elif kind == "stream":
        obs_call(("ToggleStream", {}))


def obs_info():
    scenes, inputs = obs_call(("GetSceneList", {}), ("GetInputList", {}))
    return {"scenes": [s["sceneName"] for s in reversed(scenes["scenes"])],
            "inputs": [i["inputName"] for i in inputs["inputs"]]}


def obs_check():
    try:
        obs_info()
    except Exception as e:
        if integ_status["obs"] in ("verbinde…", "verbunden"):
            integ_status["obs"] = str(e)


def webhook(value):
    method, _, url = value.partition(" ") if value.split(" ", 1)[0] in ("GET", "POST") else ("GET", "", value)
    req = urllib.request.Request(url.strip(), method=method, data=b"" if method == "POST" else None,
                                 headers={"User-Agent": "NumpadDeck/1.0"})
    urllib.request.urlopen(req, timeout=8).close()


def run_action(action):
    kind, value = action.get("type"), action.get("value", "")
    if kind == "hotkey":
        send_hotkey(value)
    elif kind == "text":
        send_text(value)
    elif kind == "run":
        os.startfile(value)
    elif kind == "system":
        SYSTEM_ACTIONS[value]()
    elif kind == "discord":
        discord.toggle(value)
    elif kind == "cmd":
        subprocess.Popen(value, shell=True, creationflags=subprocess.CREATE_NO_WINDOW)
    elif kind == "profile":
        switch_profile(value)
    elif kind == "homeassistant":
        ha_action(value)
    elif kind == "obs":
        obs_action(value)
    elif kind == "webhook":
        webhook(value)


# --- App state ------------------------------------------------------------

def migrate(cfg):
    if "profiles" not in cfg:
        cfg["profiles"] = [{"id": "standard", "name": "Standard", "apps": [], "bindings": cfg.pop("bindings", {})}]
    return cfg


def load_config():
    if CONFIG_PATH.exists():
        return migrate(json.loads(CONFIG_PATH.read_text(encoding="utf-8")))
    cfg = migrate(json.loads(json.dumps(DEFAULT_CONFIG)))
    save_config(cfg)
    return cfg


def save_config(cfg):
    CONFIG_PATH.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")


state = {"config": load_config(), "connected": False, "hwid": "", "last_key": None,
         "last_seq": 0, "recent": [], "down": [], "error": None, "paused": False,
         "app": "", "recent_apps": [], "manual_profile": "standard", "active_profile": "standard"}
lock = threading.Lock()


# --- Profiles -------------------------------------------------------------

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


def find_binding(cfg, key_id):
    b = active_profile(cfg)["bindings"].get(key_id)
    return b if b and b.get("type") else cfg["profiles"][0]["bindings"].get(key_id)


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


HOLD_SECONDS = 0.45


def fire(action, entry=None, kind="tap"):
    if entry is not None:
        entry.update(action=action.get("label") or action.get("value"), type=action.get("type"), kind=kind, ok=True)
    try:
        run_action(action)
    except Exception as e:
        if entry is not None:
            entry.update(ok=False, error=str(e))
        with lock:
            state["error"] = f"{action.get('label') or action.get('value')}: {e}"


class Press:
    """A key with a long-press action: decide tap vs hold on release or after HOLD_SECONDS."""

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


def capture_loop():
    ctx = ic.interception_create_context()
    if not ctx:
        state["error"] = "Interception-Treiber nicht geladen (installiert + neu gestartet?)"
        return
    targets, last_scan, held, presses = set(), 0.0, set(), {}
    stroke = Stroke()
    while True:
        if time.monotonic() - last_scan > 3:
            last_scan = time.monotonic()
            match = state["config"]["device"].upper()
            ids = {d: hardware_id(ctx, d) for d in range(1, MAX_KEYBOARD + 1)}
            new = {d for d, h in ids.items() if match in h.upper()}
            if new != targets:
                ic.interception_set_filter(ctx, Predicate(lambda d: int(1 <= d <= MAX_KEYBOARD and d not in new)), 0)
                ic.interception_set_filter(ctx, Predicate(lambda d: int(d in new)), FILTER_ALL)
                targets = new
            driver["ctx"], driver["device"] = ctx, min(targets, default=None)
            with lock:
                state["connected"] = bool(targets)
                state["hwid"] = next((ids[d] for d in targets), "")
        device = ic.interception_wait_with_timeout(ctx, 500)
        if device <= 0 or ic.interception_receive(ctx, device, ctypes.byref(stroke), 1) <= 0:
            continue
        if device not in targets or state["paused"]:
            ic.interception_send(ctx, device, ctypes.byref(stroke), 1)
            continue
        k = stroke.key
        key_id = ("e0" if k.state & KEY_E0 else "e1" if k.state & KEY_E1 else "") + f"{k.code:02x}"
        is_up = bool(k.state & KEY_UP)
        cfg = state["config"]
        binding = find_binding(cfg, key_id)
        with lock:
            if is_up:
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
            ic.interception_send(ctx, device, ctypes.byref(stroke), 1)


# --- Web UI ---------------------------------------------------------------

ALLOWED_HOSTS = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _trusted(self):
        if self.headers.get("Host") not in ALLOWED_HOSTS:
            return False
        origin = self.headers.get("Origin")
        return origin is None or origin.split("//", 1)[-1] in ALLOWED_HOSTS

    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if not self._trusted():
            return self._json({"error": "forbidden"}, 403)
        if self.path == "/":
            body = (HERE / "ui.html").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/api/state":
            with lock:
                cfg_integ = integ()
                self._json({**state, "now": time.time(), "autostart": autostart_enabled(), "discord": {"status": discord.status, "configured": bool(discord.creds().get("client_id")),
                                                 "mute": discord.voice.get("mute"), "deaf": discord.voice.get("deaf")},
                            "integrations": {name: {"status": integ_status[name], "configured": name in cfg_integ,
                                                    "url": (cfg_integ.get(name) or {}).get("url", "")} for name in integ_status},
                            "ha": {e: v["state"] for e, v in ha_entities.items()}})
        elif self.path == "/api/ha/entities":
            self._json(ha_entities)
        elif self.path == "/api/obs/info":
            try:
                self._json(obs_info())
            except Exception as e:
                self._json({"error": str(e)}, 502)
        else:
            self._json({"error": "not found"}, 404)

    def do_POST(self):
        if not self._trusted() or self.headers.get("Content-Type") != "application/json":
            return self._json({"error": "forbidden"}, 403)
        data = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        if self.path == "/api/config":
            with lock:
                state["config"] = data
                state["error"] = None
            save_config(data)
            self._json({"ok": True})
        elif self.path == "/api/test":
            threading.Timer(float(data.get("delay", 0)), fire, args=(data["action"],)).start()
            self._json({"ok": True})
        elif self.path == "/api/app":
            if "paused" in data:
                state["paused"] = bool(data["paused"])
            if "autostart" in data:
                set_autostart(bool(data["autostart"]))
            if "profile" in data:
                switch_profile(data["profile"])
            self._json({"ok": True})
        elif self.path == "/api/integration":
            name = data.get("name")
            if name == "homeassistant":
                save_integ(name, {"url": data["url"].strip().rstrip("/"), "token": data["token"].strip()})
                integ_status[name] = "verbinde…"
                threading.Thread(target=ha_refresh, daemon=True).start()
            elif name == "obs":
                save_integ(name, {"url": data["url"].strip() or "ws://127.0.0.1:4455", "password": data.get("password", "")})
                integ_status[name] = "verbinde…"
                threading.Thread(target=obs_check, daemon=True).start()
            else:
                return self._json({"error": "unknown"}, 400)
            self._json({"ok": True})
        elif self.path == "/api/discord":
            discord.save_creds({"client_id": data["client_id"].strip(), "client_secret": data["client_secret"].strip()})
            discord.status = "verbinde…"
            threading.Thread(target=discord.connect, daemon=True).start()
            self._json({"ok": True})
        else:
            self._json({"error": "not found"}, 404)


# --- Tray -----------------------------------------------------------------

DASHBOARD = f"http://127.0.0.1:{PORT}"
EDGE = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
STARTUP_LNK = Path(os.environ["APPDATA"]) / r"Microsoft\Windows\Start Menu\Programs\Startup\Numpad Deck.lnk"


def open_dashboard():
    if EDGE.exists():
        subprocess.Popen([str(EDGE), f"--app={DASHBOARD}", "--window-size=1000,760"])
    else:
        webbrowser.open(DASHBOARD)


def autostart_enabled():
    if STARTUP_LNK.exists():
        return True
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, "Numpad Deck")
            return True
    except OSError:
        return False


def set_autostart(on):
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            pythonw = Path(sys.executable).with_name("pythonw.exe")
            winreg.SetValueEx(k, "Numpad Deck", 0, winreg.REG_SZ, f'"{pythonw}" "{Path(__file__).resolve()}"')
        else:
            try:
                winreg.DeleteValue(k, "Numpad Deck")
            except OSError:
                pass
    if not on:
        STARTUP_LNK.unlink(missing_ok=True)


def tray_image():
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((4, 4, 60, 60), 12, fill=(35, 48, 61))
    for x in range(3):
        for y in range(3):
            fill = (242, 181, 68) if (x, y) == (0, 0) else (217, 222, 229)
            d.rounded_rectangle((10 + x * 16, 10 + y * 16, 22 + x * 16, 22 + y * 16), 3, fill=fill)
    return img


def run_tray():
    def toggle_pause(icon, item):
        state["paused"] = not state["paused"]
        icon.title = "Numpad Deck (pausiert)" if state["paused"] else "Numpad Deck"

    def quit_app(icon, item):
        icon.stop()

    def profile_item(p):
        pid = p["id"]
        return pystray.MenuItem(p["name"], lambda icon, item: switch_profile(pid),
                                checked=lambda item: state["active_profile"] == pid, radio=True)

    def profile_items():
        return [profile_item(p) for p in state["config"]["profiles"]]

    menu = pystray.Menu(
        pystray.MenuItem("Dashboard öffnen", lambda icon, item: open_dashboard(), default=True),
        pystray.MenuItem("Profil", pystray.Menu(profile_items)),
        pystray.MenuItem("Numpad pausieren", toggle_pause, checked=lambda item: state["paused"]),
        pystray.MenuItem("Mit Windows starten", lambda icon, item: set_autostart(not autostart_enabled()),
                         checked=lambda item: autostart_enabled()),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Beenden", quit_app),
    )
    pystray.Icon("numpad-deck", tray_image(), "Numpad Deck", menu).run()


if __name__ == "__main__":
    try:
        server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    except OSError:
        # Already running: just bring up the dashboard.
        open_dashboard()
        sys.exit()
    threading.Thread(target=capture_loop, daemon=True).start()
    threading.Thread(target=watch_foreground, daemon=True).start()
    threading.Thread(target=watch_ha, daemon=True).start()
    if "obs" in integ():
        integ_status["obs"] = "eingerichtet"
    if discord.creds().get("client_id"):
        threading.Thread(target=discord.connect, daemon=True).start()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    run_tray()
