"""Windows integration: autostart, dashboard window, tray icon."""
import os
import subprocess
import sys
import webbrowser
import winreg
from pathlib import Path

import pystray
from PIL import Image, ImageDraw

from . import paths
from .state import state, switch_profile

DASHBOARD = f"http://127.0.0.1:{paths.PORT}"
EDGE = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "Numpad Deck"
STARTUP_LNK = Path(os.environ["APPDATA"]) / r"Microsoft\Windows\Start Menu\Programs\Startup\Numpad Deck.lnk"

TRAY_TEXT = {
    "de": {"open": "Dashboard öffnen", "profile": "Profil", "pause": "Pausieren", "autostart": "Mit Windows starten",
           "quit": "Beenden", "paused": "pausiert"},
    "en": {"open": "Open dashboard", "profile": "Profile", "pause": "Pause", "autostart": "Start with Windows",
           "quit": "Quit", "paused": "paused"},
}


def language():
    lang = state["config"].get("language")
    if lang in TRAY_TEXT:
        return lang
    import ctypes
    return "de" if ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 0x07 else "en"


def open_dashboard():
    if EDGE.exists():
        subprocess.Popen([str(EDGE), f"--app={DASHBOARD}", "--window-size=1100,800"])
    else:
        webbrowser.open(DASHBOARD)


def launch_command():
    if paths.FROZEN:
        return f'"{sys.executable}"'
    return f'"{Path(sys.executable).with_name("pythonw.exe")}" "{paths.RESOURCES / "run.pyw"}"'


def autostart_enabled():
    if STARTUP_LNK.exists():
        return True
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, RUN_NAME)
            return True
    except OSError:
        return False


def set_autostart(on):
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            winreg.SetValueEx(k, RUN_NAME, 0, winreg.REG_SZ, launch_command())
        else:
            try:
                winreg.DeleteValue(k, RUN_NAME)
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
    t = lambda key: TRAY_TEXT[language()][key]

    def toggle_pause(icon, item):
        state["paused"] = not state["paused"]
        icon.title = f"Numpad Deck ({t('paused')})" if state["paused"] else "Numpad Deck"

    def profile_item(p):
        pid = p["id"]
        return pystray.MenuItem(p["name"], lambda icon, item: switch_profile(pid),
                                checked=lambda item: state["active_profile"] == pid, radio=True)

    menu = pystray.Menu(
        pystray.MenuItem(lambda item: t("open"), lambda icon, item: open_dashboard(), default=True),
        pystray.MenuItem(lambda item: t("profile"), pystray.Menu(lambda: [profile_item(p) for p in state["config"]["profiles"]])),
        pystray.MenuItem(lambda item: t("pause"), toggle_pause, checked=lambda item: state["paused"]),
        pystray.MenuItem(lambda item: t("autostart"), lambda icon, item: set_autostart(not autostart_enabled()),
                         checked=lambda item: autostart_enabled()),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem(lambda item: t("quit"), lambda icon, item: icon.stop()),
    )
    pystray.Icon("numpad-deck", tray_image(), "Numpad Deck", menu).run()
