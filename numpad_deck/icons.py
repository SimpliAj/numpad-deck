"""Custom key icons: uploads, website favicons and program icons, stored in the user's data folder."""
import base64
import hashlib
import json
import os
import re
import subprocess
import urllib.parse
import urllib.request

from . import paths
from .errors import ActionError

DIR = paths.DATA / "icons"
MAX_BYTES = 1024 * 1024
PNG_SIGNATURE = bytes([0x89]) + b"PNG"
TYPES = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp", "image/gif": "gif",
         "image/svg+xml": "svg", "image/x-icon": "ico", "image/vnd.microsoft.icon": "ico"}
CONTENT_TYPES = {ext: mime for mime, ext in TYPES.items()}
NAME = re.compile(r"^[0-9a-f]{20}\.(png|jpg|webp|gif|svg|ico)$")


def _store(data, ext):
    if not data or len(data) > MAX_BYTES:
        raise ActionError("icon_invalid")
    DIR.mkdir(parents=True, exist_ok=True)
    name = f"{hashlib.sha1(data).hexdigest()[:20]}.{ext}"
    (DIR / name).write_bytes(data)
    return name


def save_data_url(data_url):
    m = re.match(r"^data:([\w/+.-]+);base64,(.+)$", data_url, re.S)
    if not m or m.group(1) not in TYPES:
        raise ActionError("icon_invalid")
    return _store(base64.b64decode(m.group(2)), TYPES[m.group(1)])


def from_website(target):
    host = urllib.parse.urlparse(target if "://" in target else "https://" + target).hostname
    if not host:
        raise ActionError("icon_not_found")
    req = urllib.request.Request(f"https://icons.duckduckgo.com/ip3/{host}.ico", headers={"User-Agent": "NumpadDeck"})
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            return _store(r.read(), "ico")
    except OSError:
        raise ActionError("icon_not_found")


def from_program(path):
    # System.Drawing extracts the icon Explorer shows for a file (exe, lnk, documents).
    ps = ("Add-Type -AssemblyName System.Drawing; $i = [System.Drawing.Icon]::ExtractAssociatedIcon($env:ND_ICON_PATH); "
          "$m = New-Object System.IO.MemoryStream; $i.ToBitmap().Save($m, [System.Drawing.Imaging.ImageFormat]::Png); "
          "[Convert]::ToBase64String($m.ToArray())")
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, timeout=20,
                             env={**os.environ, "ND_ICON_PATH": path}, creationflags=subprocess.CREATE_NO_WINDOW)
        data = base64.b64decode(out.stdout.strip()) if out.returncode == 0 and out.stdout.strip() else b""
    except (OSError, subprocess.SubprocessError, ValueError):
        data = b""
    if not data:
        raise ActionError("icon_not_found")
    return _store(data, "png")


ICONIFY_ID = re.compile(r"^([a-z0-9-]+):([a-z0-9-]+)$")
HEX_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
# Keys are dark, so catalog icons default to a light ink. OLD_INK was the default for the earlier light keys.
INK, OLD_INK = "#e8edf2", "#26303a"


def lighten_old_icons():
    """Recolor catalog icons made for the old light keys so they stay visible on the dark ones."""
    if not DIR.exists():
        return
    for svg in DIR.glob("*.svg"):
        text = svg.read_text(encoding="utf-8", errors="ignore")
        if OLD_INK in text:
            svg.write_text(text.replace(OLD_INK, INK), encoding="utf-8")
            (DIR / (svg.name + ".png")).unlink(missing_ok=True)


def from_iconify(icon_id, color=""):
    """Download one icon from the Iconify catalog (iconify.design), optionally recolored."""
    m = ICONIFY_ID.match(icon_id or "")
    if not m or (color and not HEX_COLOR.match(color)):
        raise ActionError("icon_invalid")
    prefix, name = m.groups()
    # The JSON endpoint is far less rate limited than the per-icon SVG endpoint.
    req = urllib.request.Request(f"https://api.iconify.design/{prefix}.json?icons={name}", headers={"User-Agent": "NumpadDeck"})
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            data = json.load(r)
    except (OSError, ValueError):
        raise ActionError("icon_not_found")
    icon = data.get("icons", {}).get(name)
    alias = data.get("aliases", {}).get(name)
    if not icon and alias:
        icon = {**data.get("icons", {}).get(alias.get("parent"), {}), **{k: v for k, v in alias.items() if k != "parent"}}
    if not icon or "body" not in icon:
        raise ActionError("icon_not_found")
    left, top = icon.get("left", data.get("left", 0)), icon.get("top", data.get("top", 0))
    width, height = icon.get("width", data.get("width", 16)), icon.get("height", data.get("height", 16))
    body = icon["body"].replace("currentColor", color or INK)
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="128" height="128" viewBox="{left} {top} {width} {height}">'
           f"{body}</svg>")
    return _store(svg.encode(), "svg")


def fetch(target):
    """Icon for an "open" action: a program's own icon, or the favicon of a website."""
    target = target.strip().strip('"')
    if re.match(r"^https?://", target, re.I) or re.match(r"^[\w-]+(\.[\w-]+)+(/|$)", target):
        return from_website(target)
    return from_program(target)


def save_raster(name, data_url):
    """PNG twin of an SVG icon for places that can't draw SVG (the pad overlay). The dashboard renders it."""
    if not NAME.match(name or "") or not name.endswith(".svg") or not (DIR / name).exists():
        raise ActionError("icon_invalid")
    m = re.match(r"^data:image/png;base64,(.+)$", data_url or "", re.S)
    data = base64.b64decode(m.group(1)) if m else b""
    if not data.startswith(PNG_SIGNATURE) or len(data) > MAX_BYTES:
        raise ActionError("icon_invalid")
    (DIR / (name + ".png")).write_bytes(data)


def missing_rasters(cfg):
    names = set()
    for p in cfg["profiles"]:
        for layer in [p["bindings"], *p.get("layers", {}).values()]:
            for b in layer.values():
                icon = (b or {}).get("icon", "")
                if icon.endswith(".svg") and (DIR / icon).exists() and not (DIR / (icon + ".png")).exists():
                    names.add(icon)
    return sorted(names)


def read(name):
    if not NAME.match(name) or not (DIR / name).exists():
        return None, None
    return (DIR / name).read_bytes(), CONTENT_TYPES[name.rsplit(".", 1)[1]]
