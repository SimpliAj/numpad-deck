# Changelog

## 0.0.1 – 2026-10-29

First version.

- Turns any USB keyboard or numpad into a macro deck. Only the chosen device is captured; all other keyboards keep working normally.
- Pick the device by pressing one of its keys. Two arrangements: numpad (with per-key learning for numpads that send unusual codes) and free (for macro pads and other keyboards).
- Actions: hotkey (with recording), multi action (steps and pauses), text, open program or link, webhook (GET/POST), Windows (lock, monitor off), switch profile, command.
- Long press: every key can have a second action.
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
