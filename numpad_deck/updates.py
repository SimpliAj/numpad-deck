"""Updates from GitHub releases: check, download the installer in the background, install on request."""
import hashlib
import json
import os
import re
import time
import urllib.request

from . import REPO, __version__, paths
from .state import state

CHECK_EVERY = 6 * 3600
ASSET = re.compile(r"^NumpadDeck-Setup-[\d.]+\.exe$")
installer = {"path": None}


def _version(text):
    return tuple(int(n) for n in re.findall(r"\d+", text)[:3])


def _get(url, timeout=10):
    req = urllib.request.Request(url, headers={"User-Agent": "NumpadDeck", "Accept": "application/vnd.github+json"})
    return urllib.request.urlopen(req, timeout=timeout)


def _download(asset):
    """Fetch the setup into DATA/updates; only from this project's releases, checked against GitHub's size and digest."""
    url = asset.get("browser_download_url", "")
    if not url.startswith(f"https://github.com/{REPO}/releases/download/"):
        return None
    folder = paths.DATA / "updates"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / asset["name"]
    digest = (asset.get("digest") or "").removeprefix("sha256:")
    if target.exists() and target.stat().st_size == asset.get("size"):
        if not digest or hashlib.sha256(target.read_bytes()).hexdigest() == digest:
            return target
    part = target.with_suffix(".part")
    sha = hashlib.sha256()
    with _get(url, timeout=60) as r, open(part, "wb") as f:
        while chunk := r.read(1 << 16):
            sha.update(chunk)
            f.write(chunk)
    if part.stat().st_size != asset.get("size") or (digest and sha.hexdigest() != digest):
        part.unlink()
        return None
    os.replace(part, target)
    for old in folder.glob("NumpadDeck-Setup-*.exe"):
        if old != target:
            old.unlink(missing_ok=True)
    return target


def check_once():
    try:
        with _get(f"https://api.github.com/repos/{REPO}/releases/latest") as r:
            release = json.load(r)
    except (OSError, ValueError):
        return
    tag = release.get("tag_name", "")
    if _version(tag) <= _version(__version__):
        return
    state["update"] = {"version": tag.lstrip("v"), "url": release.get("html_url", ""), "ready": False}
    asset = next((a for a in release.get("assets", []) if ASSET.match(a.get("name", ""))), None)
    if not (paths.FROZEN and asset):
        return
    try:
        installer["path"] = _download(asset)
    except OSError:
        installer["path"] = None
    state["update"]["ready"] = bool(installer["path"])


def check():
    if not REPO:
        return
    while True:
        check_once()
        time.sleep(CHECK_EVERY)


def install():
    """Start the downloaded setup silently and quit, so it can replace the running exe. It restarts the app."""
    if not installer["path"] or not installer["path"].exists():
        return False
    from . import desktop
    # The setup asks for admin rights (driver); ShellExecute shows the UAC prompt.
    try:
        os.startfile(str(installer["path"]), arguments="/SILENT /SUPPRESSMSGBOXES /NORESTART /CLOSEAPPLICATIONS")
    except OSError:  # UAC prompt declined
        return False
    desktop.quit_app()
    return True
