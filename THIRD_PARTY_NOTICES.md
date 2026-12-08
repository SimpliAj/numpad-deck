# Third-party software

Numpad Deck itself is MIT licensed (see `LICENSE`). It ships with or depends on:

| Component | Used for | License |
|---|---|---|
| [Interception](https://github.com/oblitum/Interception) by Francisco Lopes da Silva | Keyboard filter driver (bundled installer `install-interception.exe`) | LGPL-3.0 for non-commercial use; commercial use needs a license from the author |
| [pystray](https://github.com/moses-palmer/pystray) | Tray icon | LGPL-3.0 |
| [Pillow](https://python-pillow.org) | Tray icon image | MIT-CMU (HPND) |
| [websocket-client](https://github.com/websocket-client/websocket-client) | OBS connection | Apache-2.0 |
| [python-zeroconf](https://github.com/python-zeroconf/python-zeroconf) | Finding Home Assistant on the network | LGPL-2.1 |
| [Iconify API](https://iconify.design) | Icon search; icons are downloaded only when you pick one, each icon set has its own license (shown on iconify.design) | Service by Iconify OÜ |
| [Manrope](https://github.com/googlefonts/manrope) (bundled in `numpad_deck/web/fonts`) | Dashboard font | OFL-1.1 (`fonts/OFL.txt`) |

**Interception is free for non-commercial use only.** Numpad Deck is a free, non-commercial project.
If you build something commercial on top of it, you need your own Interception license.

Discord, Home Assistant, OBS Studio and Stream Deck are trademarks of their respective owners.
Numpad Deck is not affiliated with any of them.
