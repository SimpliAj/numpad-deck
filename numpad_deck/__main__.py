import sys
import threading
from http.server import ThreadingHTTPServer

from . import paths


def main():
    paths.migrate_legacy()

    from . import desktop, engine, server, state
    from .integrations import homeassistant, obs
    from .integrations.discord import client as discord

    state.init()
    try:
        httpd = ThreadingHTTPServer(("127.0.0.1", paths.PORT), server.Handler)
    except OSError:
        # Already running: just bring up the dashboard.
        desktop.open_dashboard()
        sys.exit()

    # Prototype autostart pointed at a script that no longer exists.
    if desktop.STARTUP_LNK.exists():
        desktop.STARTUP_LNK.unlink()
        desktop.set_autostart(True)

    if obs.configured():
        obs.status = "configured"
    for target in (engine.capture_loop, state.watch_foreground, homeassistant.watch, httpd.serve_forever):
        threading.Thread(target=target, daemon=True).start()
    if discord.configured():
        threading.Thread(target=discord.connect, daemon=True).start()
    desktop.run_tray()


if __name__ == "__main__":
    main()
