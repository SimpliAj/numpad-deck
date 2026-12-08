# Numpad Deck

Turn a cheap USB numpad, an old keyboard or a macro pad into a Stream Deck–style control surface for Windows.
Mute Discord, switch OBS scenes, toggle your Home Assistant lights or launch apps with a single key, while all your
other keyboards keep working exactly as before.

*Deutsch: weiter unten.*

## Features

- **Only the device you pick is captured.** Choose it by pressing one of its keys; every other keyboard stays untouched.
- **Actions:** hotkeys (with recording), multi actions with pauses, text, open apps or links, webhooks,
  lock screen / monitor off, switch profile, shell command.
- **Deck editor:** drag actions from the library onto keys, swap keys by dragging, copy and paste with Ctrl+C / Ctrl+V.
- **Colors and icons** per key: upload your own, or fetch the program's icon or the website's logo automatically.
- **On-screen display** shows what a key just did, e.g. "Mic muted" – handy since a numpad has no screen.
- **Long press, double tap and repeat** – up to three actions per key; **layers** double every key while you hold a layer key.
- **Two-state keys**, a **cheat sheet** on screen, and **Stream Deck import** of your existing profiles.
- **Audio:** switch headset ↔ speakers, per-app volume (Spotify, Discord, …), soundboard.
- **Profiles** per app: they switch automatically when Photoshop, a game or any other program is in front.
  Free keys fall back to the "Standard" profile, so e.g. Discord mute works everywhere.
- **Integrations**
  - **Discord** – mute / deafen directly, no keybinds needed.
  - **Home Assistant** – found automatically on your network, sign in with Home Assistant's own login page.
    Keys light up in the dashboard while the device is on.
  - **OBS Studio** – scenes, recording, streaming, muting sources (obs-websocket 5).
  - **Webhooks** – call any URL (IFTTT, Zapier, your own server).
- **Dashboard** in your browser with activity log and statistics, light/dark theme, works on narrow windows.
- **German and English**, more languages are easy to add (see below).

## Requirements

- Windows 10 or 11 (64-bit)
- The [Interception](https://github.com/oblitum/Interception) keyboard driver – the installer sets it up for you.
  It needs one restart.

## Install

1. Download `NumpadDeck-Setup-x.y.z.exe` from the releases and run it.
2. Restart Windows when asked (only the first time, for the driver).
3. Numpad Deck starts in the tray. Open the dashboard, click **Pick device by pressing a key** and press any key on
   your numpad.

## Run from source

```powershell
pip install -r requirements.txt
# Interception: download the release, run "install-interception.exe /install" as admin, restart.
# The app only needs the keyboard part. The installer removes the mouse filter; from source do it by hand
# (Mouse class UpperFilters without "mouse"), or mice can stop working after reconnects until a restart.
pythonw run.pyw
```

The dashboard is at <http://127.0.0.1:8765> (only reachable from your own PC).
Settings and credentials are stored in `%APPDATA%\NumpadDeck`.

Tests: `python -m unittest discover -s tests`

Build the exe and the installer (needs [Inno Setup 6](https://jrsoftware.org/isinfo.php) for the installer):

```powershell
powershell -ExecutionPolicy Bypass -File build.ps1
```

## Setting up integrations

**Discord** only lets registered apps control voice settings, so every user creates their own (free) Discord
application once: <https://discord.com/developers/applications> → New Application → OAuth2 → add the redirect
`http://127.0.0.1` → copy Client ID and Client Secret into Numpad Deck → click Authorize in Discord.

**Home Assistant:** Integrations → Home Assistant → Set up. Pick the server that was found (or type its address) and
sign in. A long-lived access token works too.

**OBS:** in OBS open Tools → WebSocket Server Settings, enable it and copy the password into Numpad Deck.

## Your numpad sends odd codes?

Some numpads send unusual codes for single keys (e.g. `Num`). Settings → **Learn all keys** walks you through every
key once. Keys that light up the numpad's own LEDs are handled inside the numpad and never reach Windows – they can't
be assigned.

## Adding a language

Open `numpad_deck/web/i18n.js`, copy the `en` block, translate the values, add it to `LANGUAGES` and the tray menu
texts in `numpad_deck/desktop.py`. Pull requests welcome.

## How it works

`numpad_deck/` is a small Python app: `driver.py` talks to the Interception keyboard driver directly and only filters the chosen device,
`engine.py` turns key presses into actions (tap vs. hold), `actions.py` and `integrations/` run them,
`server.py` serves the dashboard (`web/`), `desktop.py` handles the tray and autostart.

## License

MIT, see `LICENSE`. Third-party components and their licenses are listed in `THIRD_PARTY_NOTICES.md`.
**Interception is free for non-commercial use only.**

---

## Deutsch

Numpad Deck macht aus einem billigen USB-Numpad, einer alten Tastatur oder einem Macro-Pad ein Stream-Deck für Windows:
Discord stummschalten, OBS-Szenen wechseln, Home-Assistant-Lampen schalten oder Programme starten – mit einer Taste.
Alle anderen Tastaturen funktionieren ganz normal weiter.

1. `NumpadDeck-Setup-x.y.z.exe` herunterladen und ausführen.
2. Beim ersten Mal neu starten (für den Treiber).
3. Im Dashboard auf **Gerät per Tastendruck wählen** klicken und eine Taste auf dem Numpad drücken.

Profile pro Programm, Lang-Drücken, Multi-Aktionen sowie Discord, Home Assistant, OBS und Webhooks sind eingebaut.
Die Sprache stellt sich automatisch ein oder lässt sich in den Einstellungen wählen.
