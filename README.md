<p align="center">
  <img src="numpad_deck/web/logo.png" width="96" alt="Numpad Deck logo">
</p>

<h1 align="center">Numpad Deck</h1>

<p align="center">
  <b>Turn a cheap USB numpad into a Stream Deck.</b><br>
  Mute Discord, switch OBS scenes, toggle your lights or launch apps with one key,<br>
  while every other keyboard keeps working exactly as before.
</p>

<p align="center">
  <a href="../../releases/latest"><img src="https://img.shields.io/github/v/release/SimpliAj/numpad-deck?label=download&color=f2b544" alt="Download"></a>
  <img src="https://img.shields.io/badge/Windows-10%20%7C%2011-0090ff" alt="Windows 10 and 11">
  <img src="https://img.shields.io/badge/license-MIT-12a594" alt="MIT license">
  <img src="https://img.shields.io/badge/English%20%7C%20Deutsch-6e56cf" alt="English and German">
</p>

<p align="center">
  <img src="docs/screenshots/editor.png" alt="The deck editor: numpad keys with icons and colors, the key editor and the action library side by side">
</p>

*Deutsch: weiter unten.*

## What it looks like

<table>
  <tr>
    <td width="50%"><img src="docs/screenshots/deck.png" alt="The numpad as a deck of colored keys"></td>
    <td width="50%"><img src="docs/screenshots/profiles.png" alt="Profiles that switch automatically per app"></td>
  </tr>
  <tr>
    <td><b>Your deck.</b> Every key gets an action, a label, a color and an icon. Drag actions from the library onto a key.</td>
    <td><b>Profiles per app.</b> Photoshop in front? Your Photoshop keys take over. Free keys fall back to "Standard".</td>
  </tr>
  <tr>
    <td><img src="docs/screenshots/settings.png" alt="Settings: pick the device by pressing one of its keys"></td>
    <td align="center"><img src="docs/screenshots/overlay.png" width="250" alt="On-screen overview of all keys"></td>
  </tr>
  <tr>
    <td><b>Only your numpad is captured.</b> Pick it by pressing one of its keys. Your main keyboard is never touched.</td>
    <td><b>A numpad has no screen,</b> so one key shows an overlay with what every key does.</td>
  </tr>
</table>

## Install

1. Download `NumpadDeck-Setup-x.y.z.exe` from the [latest release](../../releases/latest) and run it.
2. Restart Windows when asked (only the first time, for the keyboard driver).
3. Numpad Deck starts in the tray. Open it, click **Pick device by pressing a key** and press any key on your numpad.
4. Click **Set up** and confirm the administrator prompt. This puts the driver on that one device only.
   Windows ties it to the USB port, so plug the numpad into another port and Numpad Deck offers **Set up** again.

Needs Windows 10 or 11 (64-bit). The installer sets up the [Interception](https://github.com/oblitum/Interception)
keyboard driver for you.

## Features

- **Only the device you pick is captured.** Every other keyboard stays untouched.
- **Actions:** hotkeys (with recording), multi actions with pauses, text, open apps or links, webhooks,
  lock screen / monitor off, switch profile, shell command.
- **Deck editor:** drag actions onto keys, swap keys by dragging, copy and paste with Ctrl+C / Ctrl+V.
- **Colors and icons** per key: search thousands of icons, upload your own, or take the program's icon or the website's logo automatically.
- **On-screen display** shows what a key just did, e.g. "Mic muted".
- **Long press, double tap and repeat:** up to three actions per key. **Layers** double every key while you hold a layer key.
- **Two-state keys**, an on-screen **cheat sheet**, and **Stream Deck import** of your existing profiles.
- **Audio:** switch headset ↔ speakers, per-app volume (Spotify, Discord, …), soundboard.
- **Profiles per app** that switch automatically when Photoshop, a game or any other program is in front.
- **Integrations**
  - **Discord**: mute / deafen directly, no keybinds needed.
  - **Home Assistant**: found automatically on your network, sign in with Home Assistant's own login page.
    Keys light up while the device is on.
  - **OBS Studio**: scenes, recording, streaming, muting sources (obs-websocket 5).
  - **Webhooks**: call any URL (IFTTT, Zapier, your own server).
- **Its own app window** with activity log and statistics, light and dark theme. Runs once, lives in the tray.
- **Updates itself** from GitHub releases: downloads in the background, one click installs.
- **German and English**, more languages are easy to add (see below).

## Setting up integrations

**Discord** only lets registered apps control voice settings, so every user creates their own (free) Discord
application once: <https://discord.com/developers/applications> → New Application → OAuth2 → add the redirect
`http://127.0.0.1` → copy Client ID and Client Secret into Numpad Deck → click Authorize in Discord.

**Home Assistant:** Integrations → Home Assistant → Set up. Pick the server that was found (or type its address) and
sign in. A long-lived access token works too.

**OBS:** in OBS open Tools → WebSocket Server Settings, enable it and copy the password into Numpad Deck.

## Your numpad sends odd codes?

Some numpads send unusual codes for single keys (e.g. `Num`). Settings → **Learn all keys** walks you through every
key once. Keys that light up the numpad's own LEDs are handled inside the numpad and never reach Windows, so they
can't be assigned.

## Run from source

```powershell
pip install -r requirements.txt
# Interception: download the release, run "install-interception.exe /install" as admin, restart.
# Interception then filters all keyboards and mice, which can stop them after reconnects until a restart.
# "Set up" in the app limits it to your deck device (keyboards). For mice remove "mouse" from the Mouse class
# UpperFilters by hand (the installer does that for you).
pythonw run.pyw
```

The dashboard is also at <http://127.0.0.1:8765> (only reachable from your own PC).
Settings and credentials are stored in `%APPDATA%\NumpadDeck`.

Tests: `python -m unittest discover -s tests`

Build the exe and the installer (needs [Inno Setup 6](https://jrsoftware.org/isinfo.php) for the installer):

```powershell
powershell -ExecutionPolicy Bypass -File build.ps1
```

## Adding a language

Open `numpad_deck/web/i18n.js`, copy the `en` block, translate the values, add it to `LANGUAGES` and the tray menu
texts in `numpad_deck/desktop.py`. Pull requests welcome.

## How it works

`numpad_deck/` is a small Python app: `driver.py` talks to the Interception keyboard driver directly and only filters
the chosen device, `engine.py` turns key presses into actions (tap vs. hold), `actions.py` and `integrations/` run
them, `server.py` serves the dashboard (`web/`), `desktop.py` handles the window, tray and autostart.

## License

MIT, see `LICENSE`. Third-party components and their licenses are listed in `THIRD_PARTY_NOTICES.md`.
**Interception is free for non-commercial use only.**

---

## Deutsch

Numpad Deck macht aus einem billigen USB-Numpad, einer alten Tastatur oder einem Macro-Pad ein Stream Deck für Windows:
Discord stummschalten, OBS-Szenen wechseln, Home-Assistant-Lampen schalten oder Programme starten, mit einer Taste.
Alle anderen Tastaturen funktionieren ganz normal weiter.

1. `NumpadDeck-Setup-x.y.z.exe` aus dem [neuesten Release](../../releases/latest) herunterladen und ausführen.
2. Beim ersten Mal neu starten (für den Tastaturtreiber).
3. In Numpad Deck auf **Gerät per Tastendruck wählen** klicken und eine Taste auf dem Numpad drücken.

Profile pro Programm, Lang-Drücken, Doppel-Tippen, Ebenen, Multi-Aktionen, Icons sowie Discord, Home Assistant, OBS
und Webhooks sind eingebaut. Die Sprache stellt sich automatisch ein oder lässt sich in den Einstellungen wählen.
