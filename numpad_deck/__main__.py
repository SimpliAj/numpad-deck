import sys
import threading
import urllib.request
from http.server import ThreadingHTTPServer

from . import paths


class Server(ThreadingHTTPServer):
    # On Windows SO_REUSEADDR lets a second instance bind the same port, so it would never notice the first one.
    allow_reuse_address = False


def filter_command(args):
    import json

    from . import padfilter
    match = ""
    if args[0] == "--bind-device":
        match = args[1] if len(args) > 1 else ""
        if not padfilter.MATCH.fullmatch(match):
            sys.exit(2)
    elif args[0] == "--setup-filter":
        try:
            match = json.loads(paths.CONFIG.read_text(encoding="utf-8")).get("device") or ""
        except (OSError, ValueError):
            pass
    try:
        padfilter.bind(match)
    except OSError:
        sys.exit(1)


def main():
    paths.migrate_legacy()

    # Run with admin rights, by the installer or after the UAC prompt; they only change the keyboard filter.
    if {"--bind-device", "--setup-filter", "--unbind"} & set(sys.argv):
        return filter_command(sys.argv[1:])

    from . import desktop, engine, osd, server, state

    # Used by the installer and uninstaller, which must not start the app itself.
    if "--autostart" in sys.argv or "--no-autostart" in sys.argv:
        desktop.set_autostart("--autostart" in sys.argv)
        return
    from .integrations import homeassistant, obs
    from .integrations.discord import client as discord

    state.init()
    from . import icons
    icons.lighten_old_icons()
    try:
        httpd = Server(("127.0.0.1", paths.PORT), server.Handler)
    except OSError:
        # Already running: ask that instance to bring its window to the front.
        if "--tray" not in sys.argv:
            # This process was started by the user, so it may hand its right to take the foreground to the first one.
            import ctypes
            ctypes.windll.user32.AllowSetForegroundWindow(-1)  # ASFW_ANY
            try:
                req = urllib.request.Request(f"{desktop.DASHBOARD}/api/show", b"{}", {"Content-Type": "application/json"})
                urllib.request.urlopen(req, timeout=3)
            except OSError:
                desktop.open_dashboard()
        sys.exit()

    # Older autostart entries: the prototype's startup shortcut, and Run keys without --tray.
    if desktop.STARTUP_LNK.exists():
        desktop.STARTUP_LNK.unlink()
        desktop.set_autostart(True)
    elif desktop.autostart_enabled():
        desktop.set_autostart(True)

    if obs.configured():
        obs.status = "configured"
    osd.start()
    from . import updates
    for target in (engine.capture_loop, state.watch_foreground, homeassistant.watch, httpd.serve_forever, updates.check):
        threading.Thread(target=target, daemon=True).start()
    if discord.configured():
        threading.Thread(target=discord.connect, daemon=True).start()
    if desktop.create_window(visible="--tray" not in sys.argv):
        threading.Thread(target=desktop.run_tray, daemon=True).start()
        desktop.run_window()
    else:
        desktop.run_tray()


if __name__ == "__main__":
    main()
