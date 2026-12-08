"""Windows integration: autostart, dashboard window, tray icon."""
import ctypes
import os
import subprocess
import sys
import webbrowser
import winreg
from pathlib import Path

import pystray

from . import logo, paths, updates
from .state import state, switch_profile

DASHBOARD = f"http://127.0.0.1:{paths.PORT}"
EDGE = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "Numpad Deck"
STARTUP_LNK = Path(os.environ["APPDATA"]) / r"Microsoft\Windows\Start Menu\Programs\Startup\Numpad Deck.lnk"

TRAY_TEXT = {
    "de": {"open": "Dashboard öffnen", "profile": "Profil", "pause": "Pausieren", "autostart": "Mit Windows starten",
           "quit": "Beenden", "paused": "pausiert", "update": "Update {v} installieren"},
    "en": {"open": "Open dashboard", "profile": "Profile", "pause": "Pause", "autostart": "Start with Windows",
           "quit": "Quit", "paused": "paused", "update": "Install update {v}"},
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


# The app's own dashboard window (pywebview / WebView2). There is only ever one; closing it hides it to the tray.
window = {"win": None, "quitting": False, "icon": None}


def create_window(visible):
    try:
        import webview
    except ImportError:
        return None
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("NumpadDeck.App")
    webview.settings["ALLOW_DOWNLOADS"] = True
    win = webview.create_window("Numpad Deck", f"{DASHBOARD}/?app=1", width=1440, height=900, min_size=(960, 640),
                                hidden=not visible, background_color="#10151b")

    def closing():
        if window["quitting"]:
            return True
        win.hide()
        return False

    win.events.closing += closing
    window["win"] = win
    return win


def run_window():
    """Blocks on the main thread until the app quits."""
    import webview
    storage = paths.DATA / "webview"
    storage.mkdir(parents=True, exist_ok=True)
    webview.start(private_mode=False, storage_path=str(storage))


def _own_window():
    """Handle of this process's visible "Numpad Deck" window (WinForms forbids reading it from other threads)."""
    from ctypes import wintypes
    u, found = ctypes.windll.user32, []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def check(hwnd, _):
        pid, title = wintypes.DWORD(), ctypes.create_unicode_buffer(64)
        u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        u.GetWindowTextW(hwnd, title, 64)
        if pid.value == os.getpid() and title.value == "Numpad Deck" and u.IsWindowVisible(hwnd):
            found.append(hwnd)
            return False
        return True

    u.EnumWindows(check, 0)
    return found[0] if found else None


def show_window():
    win = window["win"]
    if win is None:
        return open_dashboard()
    win.show()
    hwnd = _own_window()
    if hwnd:
        u = ctypes.windll.user32
        if u.IsIconic(hwnd):
            u.ShowWindow(hwnd, 9)  # SW_RESTORE
        # Windows only lets the foreground thread hand over focus, so share its input state for a moment.
        fg_thread = u.GetWindowThreadProcessId(u.GetForegroundWindow(), None)
        me = ctypes.windll.kernel32.GetCurrentThreadId()
        attached = fg_thread != me and u.AttachThreadInput(me, fg_thread, True)
        u.BringWindowToTop(hwnd)
        u.SetForegroundWindow(hwnd)
        if attached:
            u.AttachThreadInput(me, fg_thread, False)


def quit_app(icon=None):
    icon = icon or window["icon"]
    if icon:
        icon.stop()
    if window["win"]:
        window["quitting"] = True
        window["win"].destroy()


def launch_command(tray=True):
    flag = " --tray" if tray else ""
    if paths.FROZEN:
        return f'"{sys.executable}"{flag}'
    return f'"{Path(sys.executable).with_name("pythonw.exe")}" "{paths.RESOURCES / "run.pyw"}"{flag}'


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
    return logo.image(64)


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
        pystray.MenuItem(lambda item: t("open"), lambda icon, item: show_window(), default=True),
        pystray.MenuItem(lambda item: t("profile"), pystray.Menu(lambda: [profile_item(p) for p in state["config"]["profiles"]])),
        pystray.MenuItem(lambda item: t("pause"), toggle_pause, checked=lambda item: state["paused"]),
        pystray.MenuItem(lambda item: t("autostart"), lambda icon, item: set_autostart(not autostart_enabled()),
                         checked=lambda item: autostart_enabled()),
        pystray.MenuItem(lambda item: t("update").format(v=(state["update"] or {}).get("version", "")),
                         lambda icon, item: updates.install(), visible=lambda item: bool((state["update"] or {}).get("ready"))),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem(lambda item: t("quit"), lambda icon, item: quit_app(icon)),
    )
    window["icon"] = pystray.Icon("numpad-deck", tray_image(), "Numpad Deck", menu)
    window["icon"].run()
