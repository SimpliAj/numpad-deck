"""Import Elgato Stream Deck profiles (ProfilesV2) as Numpad Deck profiles."""
import base64
import json
import os
import uuid
from pathlib import Path

from . import icons, keys
from .errors import ActionError

BASE = Path(os.environ.get("APPDATA", "")) / "Elgato" / "StreamDeck" / "ProfilesV2"
VK_NAMES = {**{vk: name for name, vk in keys.VK.items()},
            0xA0: "shift", 0xA1: "shift", 0xA2: "ctrl", 0xA3: "ctrl", 0xA4: "alt", 0xA5: "alt", 0x5C: "win"}
MODIFIERS = (("KeyCtrl", "ctrl"), ("KeyShift", "shift"), ("KeyOption", "alt"), ("KeyCmd", "win"))
IMAGE_EXT = {"png": "png", "jpg": "jpg", "jpeg": "jpg", "gif": "gif", "webp": "webp", "svg": "svg", "ico": "ico"}


class Skip(Exception):
    def __init__(self, reason, uuid=""):
        super().__init__(reason)
        self.reason, self.uuid = reason, uuid


def _folder(page_id):
    # Page folders are the page UUID in base32hex with "U" skipped, plus a trailing "Z".
    raw = base64.b32hexencode(uuid.UUID(page_id).bytes).decode().rstrip("=")
    return raw.translate(str.maketrans("UV", "VW")) + "Z"


def _read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _actions(page):
    out = []
    for c in page.get("Controllers") or []:
        acts = c.get("Actions") or {}
        for pos in sorted(acts, key=lambda p: tuple(int(n) for n in reversed(p.split(",")))):
            out.append(acts[pos])
    return out


def _pages(profile_dir):
    """Page folders with their actions: default page, the other pages, then child folders they open."""
    pages = _read(profile_dir / "manifest.json").get("Pages") or {}
    ids = [pages.get("Default")] + [p for p in pages.get("Pages") or [] if p != pages.get("Default")]
    queue = [_folder(i) for i in ids if i]
    out, seen = [], set()
    while queue:
        name = queue.pop(0)
        path = profile_dir / "Profiles" / name / "manifest.json"
        if name in seen or not path.exists():
            continue
        seen.add(name)
        acts = _actions(_read(path))
        out.append((path.parent, acts))
        for a in acts:
            if a.get("UUID") == "com.elgato.streamdeck.profile.openchild":
                try:
                    queue.append(_folder((a.get("Settings") or {}).get("ProfileUUID", "")))
                except ValueError:
                    pass
    return out


def find_profiles(base=None):
    base = Path(base) if base else BASE
    if not base.is_dir():
        return []
    out = []
    for d in sorted(base.glob("*.sdProfile")):
        try:
            m = _read(d / "manifest.json")
            pages = _pages(d)
        except (OSError, ValueError):
            continue
        out.append({"id": d.name[:-len(".sdProfile")], "name": m.get("Name", ""), "model": (m.get("Device") or {}).get("Model", ""),
                    "pages": len(pages), "actions": sum(len(a) for _, a in pages)})
    return out


def _hotkey(settings, uid):
    combos = []
    for h in settings.get("Hotkeys") or []:
        mods = [name for field, name in MODIFIERS if h.get(field)]
        vk = h.get("VKeyCode", -1)
        if vk == -1 and not mods:
            continue
        if vk not in VK_NAMES:
            raise Skip("unmappable_key", uid)
        combos.append("+".join(dict.fromkeys(mods + [VK_NAMES[vk]])))
    if not combos:
        raise Skip("unmappable_key", uid)
    steps = [{"type": "hotkey", "value": c} for c in combos]
    return steps[0] if len(steps) == 1 else {"type": "multi", "value": steps}


def _steps(block):
    steps = []
    for inner in block.get("Actions") or []:
        if inner.get("UUID") == "com.elgato.streamdeck.multiactions.delay":
            steps.append({"type": "delay", "value": int((inner.get("Settings") or {}).get("delay") or 0)})
            continue
        step = _action(inner)
        steps += step["value"] if step["type"] == "multi" else [step]
    if not steps:
        raise Skip("missing_setting")
    return {"type": "multi", "value": steps}


def _action(a):
    uid, s = a.get("UUID", ""), a.get("Settings") or {}

    def need(value):
        if not value:
            raise Skip("missing_setting", uid)
        return value

    if uid == "com.elgato.streamdeck.system.openapp":
        exe, args = need(s.get("exec")).strip('"'), (s.get("args") or "").strip()
        return {"type": "cmd", "value": f'"{exe}" {args}'} if args else {"type": "run", "value": exe}
    if uid in ("com.elgato.streamdeck.system.website", "com.elgato.streamdeck.system.open"):
        return {"type": "run", "value": need(s.get("path"))}
    if uid == "com.elgato.streamdeck.system.hotkey":
        return _hotkey(s, uid)
    if uid == "com.elgato.streamdeck.system.text":
        text = {"type": "text", "value": need(s.get("pastedText") or s.get("text"))}
        return {"type": "multi", "value": [text, {"type": "hotkey", "value": "enter"}]} if s.get("isSendingEnter") else text
    if uid == "com.elgato.discord.mute":
        return {"type": "discord", "value": "mute"}
    if uid == "com.elgato.discord.deafen":
        return {"type": "discord", "value": "deafen"}
    if uid == "com.elgato.obsstudio.scene":
        return {"type": "obs", "value": "scene:" + need(s.get("sceneName") or s.get("scene"))}
    if uid in ("de.perdoctus.streamdeck.homeassistant.entity", "de.perdoctus.streamdeck.homeassistant.dual-state-entity"):
        entity = ((s.get("button") or {}).get("serviceShortPress") or {}).get("entityId") or (s.get("display") or {}).get("entityId")
        return {"type": "homeassistant", "value": need(entity)}
    if uid == "com.elgato.streamdeck.multiactions.routine":
        return _steps(need(a.get("Actions"))[0])
    if uid == "com.elgato.streamdeck.multiactions.routine2":
        blocks = need(a.get("Actions"))
        if len(blocks) < 2:
            raise Skip("missing_setting", uid)
        return {"type": "toggle", "value": {"a": _steps(blocks[0]), "b": _steps(blocks[1])}}
    raise Skip("unsupported", uid)


def _icon(page_dir, image):
    path = page_dir / image if image else None
    ext = IMAGE_EXT.get(path.suffix.lower().lstrip(".")) if path else None
    if not ext or not path.is_file():
        return None
    try:
        return icons._store(path.read_bytes(), ext)
    except (ActionError, OSError):
        return None


def convert(profile_id, slots, base=None):
    base = Path(base) if base else BASE
    profile_dir = base / f"{profile_id}.sdProfile"
    if not profile_id or "/" in profile_id or "\\" in profile_id or not (profile_dir / "manifest.json").exists():
        raise ActionError("sd_profile_not_found")
    manifest = _read(profile_dir / "manifest.json")
    free, bindings, skipped = list(slots), {}, []
    for page_dir, acts in _pages(profile_dir):
        for a in acts:
            state = (a.get("States") or [{}])[0]
            label = state.get("Title") or a.get("Name") or ""
            try:
                binding = _action(a)
            except Skip as e:
                skipped.append({"title": label, "uuid": e.uuid or a.get("UUID", ""), "reason": e.reason})
                continue
            if not free:
                skipped.append({"title": label, "uuid": a.get("UUID", ""), "reason": "no_free_key"})
                continue
            binding["label"] = label
            icon = _icon(page_dir, state.get("Image"))
            if icon:
                binding["icon"] = icon
            bindings[free.pop(0)] = binding
    profile = {"id": "sd-" + profile_id[:8].lower(), "name": manifest.get("Name", ""), "apps": [], "bindings": bindings}
    return profile, skipped
