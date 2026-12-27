# Changelog

## 0.0.2 – 2026-12-28

- Fixed: keyboards could stop working completely after several reconnects (Bluetooth, wireless dongles, standby) until Windows was restarted. The Interception driver has only 10 slots and never frees one. It now sits on your deck device only and no longer touches any other keyboard. Restart Windows once after this update.
- New devices, or the same numpad in another USB port, are set up with one click ("Set up", asks for administrator rights).
- If the deck itself used up all driver slots by reconnecting, the app says that Windows needs a restart. Other keyboards keep working.
- Picking the device by key press no longer needs the driver.
- The dashboard reuses its connection instead of opening several new ones per second.
- Uninstalling removes the driver from the deck device.

## 0.0.1 – 2026-10-29

First version.

- Turns any USB keyboard or numpad into a macro deck. Only the chosen device is captured; all other keyboards keep working normally.
- Pick the device by pressing one of its keys. Two arrangements: numpad (with per-key learning for numpads that send unusual codes) and free (for macro pads and other keyboards).
- Actions: hotkey (with recording), multi action (steps and pauses), text, open program or link, webhook (GET/POST), Windows (lock, monitor off), switch profile, command.
- Long press and double tap: up to three actions per key; "repeat while held" for things like volume.
- Layers: hold a layer key and every other key switches to its layer 2 assignment.
- Two-state actions: each press alternates between A and B, the key lights up while B is active.
- Pad overview: a key shows your whole pad as a picture on screen (colors, icons, labels, real arrangement); it also appears automatically while you hold the layer key, showing layer 2; position (9 spots), size (60–160 %), opacity and duration (1–30 s or until pressed again) are adjustable, with a preview.
- Audio: switch the default output (e.g. headset ↔ speakers), change the volume of single apps (Spotify, Discord, …), play sound files.
- Import from Stream Deck: turns one of your Stream Deck profiles into a Numpad Deck profile, icons included.
- Own app window: opens once, a second start brings it to the front, closing keeps Numpad Deck running in the tray.
- Dark keys like a real deck, and on wide screens the pad, key editor and actions sit side by side.
- Only the Interception keyboard driver is used: the installer removes Interception's mouse filter, which made mice stop working after reconnects until a restart.
- Updates from GitHub releases: checked at start and every 6 hours, the installer downloads in the background (checked against GitHub's size and SHA-256), then one click in the app or the tray installs it and restarts Numpad Deck.
- Key inspector shows the current action as a summary ("Change" opens the action types), library filters by category chips.
- The dashboard font ships with the app, so it looks the same offline.
- Own logo (a tiny numpad with an amber "+" key) for dashboard, tray, exe and installer.
- Settings grouped by feature (device, keys & timing, display, app, data, about) with a side navigation; hold and double-press timing are adjustable; open the data folder, copy diagnostics for bug reports (no credentials).
- Profiles with their own layout, switched automatically by the app in front, by hand, from the tray or with a key. Free keys fall back to the "Standard" profile.
- Integrations:
  - Discord: mute and deafen through Discord's local RPC, no keybinds needed (needs your own Discord application).
  - Home Assistant: found automatically on the network, sign in with Home Assistant's own login page or a long-lived token; keys light up while the device is on.
  - OBS Studio (obs-websocket 5): scenes, recording, streaming, mute sources.
- Deck editor: the device in the middle, an action library on the right (search, categories, every Home Assistant device and OBS scene as its own entry), drag actions onto keys, drag keys onto keys to swap, Ctrl+C / Ctrl+V / Delete.
- Keys can have a color and a custom icon: search over 200,000 free icons and brand logos (Iconify, optionally recolored white), upload an image, or fetch it automatically from the program or website. Icon size slider and icon-only keys.
- "+ For app" creates a profile for a recently used program in one click.
- On-screen display: a small toast shows what a key did (e.g. "Mic muted"), without taking focus.
- Backup and restore of layout, profiles and settings (credentials are not included).
- Safety: picking a new device always makes unassigned keys type normally and offers an undo, so choosing the main keyboard by mistake never locks it.
- Dashboard at http://127.0.0.1:8765: keys, activity log with statistics, profiles, integrations, settings. Light and dark theme, works on narrow windows.
- German and English, chosen automatically or in the settings; also used for the tray menu.
- Tray icon: open dashboard, switch profile, pause, start with Windows, quit.
- Windows installer that also installs the Interception driver.
