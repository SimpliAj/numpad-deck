import os
import shutil
import sys
from pathlib import Path

FROZEN = getattr(sys, "frozen", False)

# Bundled, read-only files (web UI, interception.dll).
RESOURCES = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
WEB = RESOURCES / "numpad_deck" / "web"

# User data: settings and secrets. Program Files is not writable, so never next to the exe.
DATA = Path(os.environ["APPDATA"]) / "NumpadDeck"
CONFIG = DATA / "config.json"
DISCORD = DATA / "discord.json"
INTEGRATIONS = DATA / "integrations.json"

PORT = 8765


def interception_dll():
    for candidate in (RESOURCES / "interception.dll", Path(sys.executable).parent / "interception.dll"):
        if candidate.exists():
            return candidate
    return RESOURCES / "interception.dll"


def migrate_legacy():
    """Prototype versions kept their data next to the script; move it to DATA once."""
    DATA.mkdir(parents=True, exist_ok=True)
    legacy = RESOURCES
    for target in (CONFIG, DISCORD, INTEGRATIONS):
        old = legacy / target.name
        if old.exists() and not target.exists():
            shutil.copy2(old, target)
