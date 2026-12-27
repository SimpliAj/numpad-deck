"""Local dashboard: static files plus a small JSON API, reachable only from this PC."""
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
from http.server import BaseHTTPRequestHandler

from . import REPO, __version__, audio, desktop, engine, icons, padfilter, paths, streamdeck_import
from .errors import ActionError
from .integrations import homeassistant, obs
from .integrations.discord import client as discord
from .state import NUMPAD_SLOTS, lock, set_config, state, switch_profile

ALLOWED_HOSTS = {f"127.0.0.1:{paths.PORT}", f"localhost:{paths.PORT}"}
STATIC = {"/": ("index.html", "text/html; charset=utf-8"), "/i18n.js": ("i18n.js", "text/javascript; charset=utf-8"),
          "/favicon.ico": ("numpad.ico", "image/x-icon"), "/logo.svg": ("logo.svg", "image/svg+xml")}

CALLBACK_PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>Numpad Deck</title>
<style>body{font:16px system-ui;background:#131a21;color:#e6ebf0;display:grid;place-items:center;height:100vh;margin:0}</style>
</head><body><p>{text}</p><script>setTimeout(()=>window.close(),1500)</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    # Keep-alive: the dashboard polls several times a second and must not open a connection each time.
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def _trusted(self):
        if self.headers.get("Host") not in ALLOWED_HOSTS:
            return False
        origin = self.headers.get("Origin")
        return origin is None or origin.split("//", 1)[-1] in ALLOWED_HOSTS

    def _send(self, body, content_type, code=200):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code=200):
        self._send(json.dumps(obj, ensure_ascii=False).encode(), "application/json; charset=utf-8", code)

    def do_GET(self):
        if not self._trusted():
            return self._json({"error": "forbidden"}, 403)
        path, _, query = self.path.partition("?")
        if path in STATIC:
            name, content_type = STATIC[path]
            self._send((paths.WEB / name).read_bytes(), content_type)
        elif path == "/api/state":
            with lock:
                body = {**state, "now": time.time(), "version": __version__, "repo": REPO, "data_dir": str(paths.DATA), "slots": NUMPAD_SLOTS,
                        "autostart": desktop.autostart_enabled(), "discord": discord.snapshot(),
                        "integrations": {"homeassistant": homeassistant.snapshot(), "obs": obs.snapshot()},
                        "ha": {e: v["state"] for e, v in homeassistant.entities.items()},
                        "icons_missing_png": icons.missing_rasters(state["config"])}
                self._json(body)
        elif re.fullmatch(r"/fonts/[\w-]+\.woff2", path) and (paths.WEB / path.lstrip("/")).exists():
            data = (paths.WEB / path.lstrip("/")).read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "font/woff2")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "max-age=31536000, immutable")
            self.end_headers()
            self.wfile.write(data)
        elif path.startswith("/icons/"):
            data, content_type = icons.read(path[len("/icons/"):])
            if data is None:
                return self._json({"error": "not found"}, 404)
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "max-age=31536000, immutable")
            # Uploaded SVGs must never run scripts on the dashboard's origin.
            self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; img-src data:")
            self.end_headers()
            self.wfile.write(data)
        elif path == "/api/audio":
            try:
                self._json({"outputs": audio.outputs(), "sessions": audio.sessions()})
            except Exception:
                self._json({"outputs": [], "sessions": []})
        elif path == "/api/streamdeck/profiles":
            self._json(streamdeck_import.find_profiles())
        elif path == "/api/ha/entities":
            self._json(homeassistant.entities)
        elif path == "/api/ha/discover":
            try:
                self._json(homeassistant.discover())
            except OSError:
                self._json([])
        elif path == "/api/obs/info":
            try:
                self._json(obs.info())
            except Exception:
                self._json({"error": obs.status}, 502)
        elif path == "/ha/callback":
            params = dict(urllib.parse.parse_qsl(query))
            try:
                ok = homeassistant.finish_login(params.get("state", ""), params.get("code", ""))
            except (OSError, urllib.error.HTTPError, KeyError):
                ok = False
            text = ("Home Assistant connected. You can close this window. / Home Assistant verbunden."
                    if ok else "Login failed. / Anmeldung fehlgeschlagen.")
            self._send(CALLBACK_PAGE.replace("{text}", text).encode(), "text/html; charset=utf-8")
        else:
            self._json({"error": "not found"}, 404)

    def do_POST(self):
        if not self._trusted() or self.headers.get("Content-Type") != "application/json":
            self.close_connection = True  # the body stays unread
            return self._json({"error": "forbidden"}, 403)
        data = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        if self.path == "/api/config":
            new_device = data.get("device", "")
            if new_device != state["config"].get("device"):
                engine.change_device(state["config"], new_device)
                data["device"], data["passthrough_unbound"] = new_device, True
            set_config(data)
            state["last_error"] = None
            self._json({"ok": True})
        elif self.path == "/api/update":
            from . import updates
            self._json({"ok": updates.install()})
        elif self.path == "/api/show":
            desktop.show_window()
            self._json({"ok": True})
        elif self.path == "/api/test":
            threading.Thread(target=engine.fire, args=(data["action"],), daemon=True).start()
            self._json({"ok": True})
        elif self.path == "/api/app":
            if "paused" in data:
                state["paused"] = bool(data["paused"])
            if "autostart" in data:
                desktop.set_autostart(bool(data["autostart"]))
            if "profile" in data:
                switch_profile(data["profile"])
            if "identify" in data:
                start = bool(data["identify"]) and not state["identify"]
                state["identify"] = bool(data["identify"])
                if start:
                    threading.Thread(target=engine.identify, daemon=True).start()
            if data.get("bind"):
                return self._json({"ok": padfilter.request_bind(state["config"].get("device") or "")})
            if "learn" in data:
                state["learn"] = data["learn"] or None
            if data.get("open_data"):
                os.startfile(paths.DATA)
            if "clear_error" in data:
                state["last_error"] = None
            self._json({"ok": True})
        elif self.path == "/api/icon/raster":
            try:
                icons.save_raster(data.get("name", ""), data.get("data", ""))
                self._json({"ok": True})
            except ActionError as e:
                self._json({"error": e.to_dict()}, 400)
        elif self.path in ("/api/icon", "/api/icon/fetch"):
            try:
                if self.path == "/api/icon":
                    name = icons.save_data_url(data["data"])
                elif data.get("iconify"):
                    name = icons.from_iconify(data["iconify"], data.get("color", ""))
                else:
                    name = icons.fetch(data["target"])
                self._json({"name": name})
            except ActionError as e:
                self._json({"error": e.to_dict()}, 400)
        elif self.path == "/api/streamdeck/import":
            cfg = state["config"]
            slots = cfg["keys"] if cfg.get("layout") == "free" else [cfg["keymap"].get(s, c) for s, c in NUMPAD_SLOTS.items()]
            try:
                profile, skipped = streamdeck_import.convert(data["id"], slots)
            except ActionError as e:
                return self._json({"error": e.to_dict()}, 400)
            cfg["profiles"] = [p for p in cfg["profiles"] if p["id"] != profile["id"]] + [profile]
            set_config(cfg)
            self._json({"id": profile["id"], "name": profile["name"], "converted": len(profile["bindings"]), "skipped": skipped})
        elif self.path == "/api/ha/login":
            self._json({"url": homeassistant.login_url(data["url"])})
        elif self.path == "/api/integration":
            name = data.get("name")
            if name == "homeassistant":
                homeassistant.save_token(data["url"], data["token"])
            elif name == "obs":
                obs.save(data.get("url", ""), data.get("password", ""))
                threading.Thread(target=obs.check, daemon=True).start()
            else:
                return self._json({"error": "unknown"}, 400)
            self._json({"ok": True})
        elif self.path == "/api/discord":
            discord.save_creds({"client_id": data["client_id"].strip(), "client_secret": data["client_secret"].strip()})
            discord.status = "connecting"
            threading.Thread(target=discord.connect, daemon=True).start()
            self._json({"ok": True})
        else:
            self._json({"error": "not found"}, 404)
