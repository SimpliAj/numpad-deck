"""Once per start: is there a newer release on GitHub?"""
import json
import re
import urllib.request

from . import REPO, __version__
from .state import state


def _version(text):
    return tuple(int(n) for n in re.findall(r"\d+", text)[:3])


def check():
    if not REPO:
        return
    req = urllib.request.Request(f"https://api.github.com/repos/{REPO}/releases/latest",
                                 headers={"User-Agent": "NumpadDeck", "Accept": "application/vnd.github+json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            release = json.load(r)
    except (OSError, ValueError):
        return
    tag = release.get("tag_name", "")
    if _version(tag) > _version(__version__):
        state["update"] = {"version": tag.lstrip("v"), "url": release.get("html_url", "")}
