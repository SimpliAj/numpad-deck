"""Discord local RPC over the discord-ipc named pipe. Needs the user's own Discord application."""
import json
import struct
import threading
import urllib.error
import urllib.parse
import urllib.request
import uuid

from .. import paths
from ..errors import ActionError

SCOPES = ["rpc", "rpc.voice.read", "rpc.voice.write"]
REDIRECT = "http://127.0.0.1"
FIELDS = {"mute": "mute", "deafen": "deaf"}


class DiscordRPC:
    def __init__(self):
        self.pipe = None
        self.lock = threading.Lock()
        self.status = "disconnected" if self.configured() else "not_configured"
        self.voice = {}

    def creds(self):
        return json.loads(paths.DISCORD.read_text(encoding="utf-8")) if paths.DISCORD.exists() else {}

    def configured(self):
        return bool(self.creds().get("client_id"))

    def save_creds(self, creds):
        paths.DISCORD.write_text(json.dumps(creds, indent=2), encoding="utf-8")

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
                    raise ActionError("discord_error", message=msg["data"].get("message", ""))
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
            raise ActionError("not_configured")
        for i in range(10):
            try:
                self.pipe = open(rf"\\.\pipe\discord-ipc-{i}", "r+b", buffering=0)
                break
            except OSError:
                pass
        else:
            raise ActionError("not_running")
        self._write(0, {"v": 1, "client_id": creds["client_id"]})
        self._read()
        if creds.get("access_token"):
            try:
                self._cmd("AUTHENTICATE", {"access_token": creds["access_token"]})
                return
            except ActionError:
                pass
            try:
                self._token(creds, grant_type="refresh_token", refresh_token=creds["refresh_token"])
                self._cmd("AUTHENTICATE", {"access_token": creds["access_token"]})
                return
            except (ActionError, urllib.error.HTTPError):
                pass
        self.status = "authorize"
        code = self._cmd("AUTHORIZE", {"client_id": creds["client_id"], "scopes": SCOPES})["code"]
        self._token(creds, grant_type="authorization_code", code=code, redirect_uri=REDIRECT)
        self._cmd("AUTHENTICATE", {"access_token": creds["access_token"]})

    def run(self, fn):
        with self.lock:
            for attempt in range(2):
                try:
                    if not self.pipe:
                        self._connect()
                    result = fn()
                    self.voice = self._cmd("GET_VOICE_SETTINGS", {})
                    self.status = "connected"
                    return result
                except urllib.error.HTTPError as e:
                    self._close()
                    self.status = "auth_failed"
                    raise ActionError("auth_failed", status=e.code)
                except ActionError as e:
                    self._close()
                    self.status = e.code
                    raise
                except (OSError, struct.error, ConnectionError, json.JSONDecodeError):
                    self._close()
                    if attempt:
                        self.status = "lost"
                        raise ActionError("lost")

    def toggle(self, what):
        field = FIELDS[what]
        self.run(lambda: self._cmd("SET_VOICE_SETTINGS", {field: not self._cmd("GET_VOICE_SETTINGS", {})[field]}))

    def connect(self):
        try:
            self.run(lambda: None)
        except Exception:
            pass

    def snapshot(self):
        return {"status": self.status, "configured": self.configured(),
                "mute": self.voice.get("mute"), "deaf": self.voice.get("deaf")}


client = DiscordRPC()
