"""On-screen display: a small toast after a key fired, and an overlay that pictures the whole pad.

Runs its own Tk loop on a background thread. The windows never take focus and ignore the mouse,
so they don't interrupt games or typing.
"""
import ctypes
import queue
import threading

_queue = queue.Queue()
COLORS = {"on": "#5fc97a", "off": "#ec6f5f", None: "#f2b544"}
TEXT = {
    "de": {"mic_off": "Mikro stumm", "mic_on": "Mikro an", "deaf_on": "Ton aus", "deaf_off": "Ton an", "on": "an", "off": "aus", "layer": "Ebene"},
    "en": {"mic_off": "Mic muted", "mic_on": "Mic on", "deaf_on": "Deafened", "deaf_off": "Sound on", "on": "on", "off": "off", "layer": "Layer"},
}
# Fallback glyph per action type when a key has no picture icon.
GLYPHS = {"hotkey": "⌨", "multi": "≣", "toggle": "⇄", "discord": "🎙", "homeassistant": "⌂", "obs": "●", "audio": "🔊",
          "appvol": "♪", "sound": "♫", "run": "↗", "text": "T", "webhook": "⛓", "system": "▣", "profile": "⇆", "layer": "⧉", "cmd": ">_"}
pad_visible = False


def show(text, state=None, ms=1400):
    _queue.put(("toast", (text, state), ms))


def show_pad(data, ms=8000):
    """data: {"title", "cols", "rows", "keys": [{x, y, w, h, legend, label, color, icon (file path or ""), type, bound, on}]}.
    ms=0 keeps it open until hide_pad()."""
    global pad_visible
    pad_visible = True
    _queue.put(("pad", data, ms))


def hide_pad():
    global pad_visible
    pad_visible = False
    _queue.put(("hide", None, 0))


def _no_activate(widget):
    user32 = ctypes.windll.user32
    hwnd = user32.GetParent(widget.winfo_id())
    style = user32.GetWindowLongW(hwnd, -20)  # GWL_EXSTYLE
    # WS_EX_NOACTIVATE | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_TOPMOST | WS_EX_LAYERED
    user32.SetWindowLongW(hwnd, -20, style | 0x08000000 | 0x20 | 0x80 | 0x8 | 0x80000)


def _rounded(canvas, x1, y1, x2, y2, r, fill):
    # Two rectangles plus four corner circles: unlike a smoothed polygon this covers the whole area,
    # so nothing behind the overlay shows through the transparent window color.
    d = 2 * r
    canvas.create_rectangle(x1 + r, y1, x2 - r, y2, fill=fill, width=0)
    canvas.create_rectangle(x1, y1 + r, x2, y2 - r, fill=fill, width=0)
    for cx, cy in ((x1, y1), (x2 - d, y1), (x1, y2 - d), (x2 - d, y2 - d)):
        canvas.create_oval(cx, cy, cx + d, cy + d, fill=fill, width=0)


def _icon(path, size):
    from PIL import Image, ImageTk
    try:
        img = Image.open(path).convert("RGBA")
    except OSError:
        return None
    img.thumbnail((size, size), Image.LANCZOS)
    return ImageTk.PhotoImage(img)


def run():
    import tkinter as tk

    root = tk.Tk()
    root.withdraw()

    def overlay_window():
        w = tk.Toplevel(root)
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        w.attributes("-alpha", 0.0)
        return w

    # Toast
    win = overlay_window()
    frame = tk.Frame(win, bg="#1a232c", padx=18, pady=11, highlightthickness=1, highlightbackground="#2a3643")
    frame.pack()
    dot = tk.Label(frame, text="●", font=("Segoe UI", 12), bg="#1a232c")
    dot.pack(side="left", padx=(0, 10))
    label = tk.Label(frame, font=("Segoe UI Semibold", 13), fg="#e6ebf0", bg="#1a232c", justify="left")
    label.pack(side="left")
    win.update_idletasks()
    _no_activate(win)

    # Pad overlay; the transparent color makes the canvas corners see-through.
    pad = overlay_window()
    pad.configure(bg="#010203")
    pad.attributes("-transparentcolor", "#010203")
    canvas = tk.Canvas(pad, bg="#010203", highlightthickness=0)
    canvas.pack()
    pad.update_idletasks()
    _no_activate(pad)
    images = []
    jobs = {"toast": None, "pad": None}

    def fade(target, key, alpha):
        if alpha <= 0:
            target.attributes("-alpha", 0.0)
            return
        target.attributes("-alpha", alpha)
        jobs[key] = root.after(30, fade, target, key, round(alpha - 0.1, 2))

    def schedule(target, key, ms):
        if jobs[key]:
            root.after_cancel(jobs[key])
            jobs[key] = None
        if ms:
            jobs[key] = root.after(ms, fade, target, key, 0.9)

    def draw_pad(data):
        canvas.delete("all")
        images.clear()
        K, G, P, HEAD = 78, 8, 16, 36
        cols, rows = data["cols"], max(data["rows"], 1)
        W = P * 2 + cols * K + (cols - 1) * G
        H = P * 2 + HEAD + rows * K + (rows - 1) * G
        canvas.config(width=W, height=H)
        _rounded(canvas, 0, 0, W, H, 22, fill="#2a3643")
        _rounded(canvas, 1, 1, W - 1, H - 1, 21, fill="#1a232c")
        canvas.create_text(P + 2, P + 12, anchor="w", text=data["title"], fill="#e6ebf0", font=("Segoe UI Semibold", 13))
        for k in data["keys"]:
            x = P + k["x"] * (K + G)
            y = P + HEAD + k["y"] * (K + G)
            w = k["w"] * K + (k["w"] - 1) * G
            h = k["h"] * K + (k["h"] - 1) * G
            if k["on"]:
                fill, ink, sub = "#f2b544", "#2a2110", "#2a2110"
            elif k["color"]:
                fill, ink, sub = k["color"], "#ffffff", "#ffffff"
            elif k["bound"]:
                fill, ink, sub = "#dfe4ea", "#26303a", "#26303a"
            else:
                fill, ink, sub = "#212c37", "#5f6d7b", "#5f6d7b"
            _rounded(canvas, x, y + 3, x + w, y + h, 12, fill="#0c1116")
            _rounded(canvas, x, y, x + w, y + h - 3, 12, fill=fill)
            canvas.create_text(x + 8, y + 7, anchor="nw", text=k["legend"], fill=ink, font=("Segoe UI Semibold", 9 if k["bound"] else 15))
            if not k["bound"]:
                continue
            cx, cy = x + w / 2, y + (h - 3) / 2 - 2
            img = _icon(k["icon"], 30) if k["icon"] else None
            if img:
                images.append(img)
                canvas.create_image(cx, cy, image=img)
            else:
                canvas.create_text(cx, cy, text=GLYPHS.get(k["type"], "•"), fill=ink, font=("Segoe UI Symbol", 16))
            text = k["label"] if len(k["label"]) <= 13 else k["label"][:12] + "…"
            canvas.create_text(x + 8, y + h - 9, anchor="sw", text=text, fill=sub, font=("Segoe UI Semibold", 9))
        pad.update_idletasks()
        sx = (pad.winfo_screenwidth() - W) // 2
        sy = pad.winfo_screenheight() - H - 180  # leaves room for the toast below it
        pad.geometry(f"{W}x{H}+{sx}+{sy}")

    def poll():
        try:
            while True:
                kind, payload, ms = _queue.get_nowait()
                if kind == "toast":
                    text, state = payload
                    multiline = "\n" in text
                    label.config(text=text, font=("Consolas", 12) if multiline else ("Segoe UI Semibold", 13))
                    dot.config(fg=COLORS.get(state, COLORS[None]))
                    dot.pack_configure(anchor="n" if multiline else "center")
                    win.update_idletasks()
                    w, h = win.winfo_reqwidth(), win.winfo_reqheight()
                    win.geometry(f"+{(win.winfo_screenwidth() - w) // 2}+{win.winfo_screenheight() - h - 120}")
                    win.attributes("-alpha", 0.94)
                    schedule(win, "toast", ms)
                elif kind == "pad":
                    draw_pad(payload)
                    pad.attributes("-alpha", 1.0)
                    schedule(pad, "pad", ms)
                elif kind == "hide":
                    schedule(pad, "pad", 0)
                    fade(pad, "pad", 0.9)
        except queue.Empty:
            pass
        root.after(30, poll)

    poll()
    root.mainloop()


def start():
    threading.Thread(target=run, daemon=True).start()
