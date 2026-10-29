"""Everything a key can do."""
import os
import subprocess
import time
import urllib.request

from . import keys
from .errors import ActionError
from .integrations import homeassistant, obs
from .integrations.discord import client as discord
from .state import switch_profile

SYSTEM = {"lock": keys.lock_workstation, "monitor_off": keys.monitor_off}
MAX_DELAY_MS = 10000


def webhook(value):
    method, _, url = value.partition(" ") if value.split(" ", 1)[0] in ("GET", "POST") else ("GET", "", value)
    req = urllib.request.Request(url.strip(), method=method, data=b"" if method == "POST" else None,
                                 headers={"User-Agent": "NumpadDeck"})
    try:
        urllib.request.urlopen(req, timeout=8).close()
    except OSError as e:
        raise ActionError("webhook_failed", message=str(getattr(e, "reason", e)))


def multi(steps):
    for step in steps:
        if step.get("type") == "delay":
            time.sleep(min(max(int(step.get("value") or 0), 0), MAX_DELAY_MS) / 1000)
        elif step.get("type") != "multi":
            run(step)


def run(action):
    kind, value = action.get("type"), action.get("value", "")
    if kind == "hotkey":
        keys.send_hotkey(value)
    elif kind == "text":
        keys.send_text(value)
    elif kind == "run":
        try:
            os.startfile(value)
        except OSError:
            raise ActionError("open_failed", target=value)
    elif kind == "system":
        SYSTEM[value]()
    elif kind == "discord":
        discord.toggle(value)
    elif kind == "cmd":
        subprocess.Popen(value, shell=True, creationflags=subprocess.CREATE_NO_WINDOW)
    elif kind == "profile":
        switch_profile(value)
    elif kind == "homeassistant":
        homeassistant.toggle(value)
    elif kind == "obs":
        obs.action(value)
    elif kind == "webhook":
        webhook(value)
    elif kind == "multi":
        multi(value or [])
