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


def _round_corners(widget):
    # DWMWA_WINDOW_CORNER_PREFERENCE = 33, DWMWCP_ROUND = 2 (Windows 11; ignored elsewhere).
    try:
        hwnd = ctypes.windll.user32.GetParent(widget.winfo_id())
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(ctypes.c_int(2)), 4)
    except (AttributeError, OSError):
        pass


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

    # Pad overlay: shows an image rendered by pad_render; Windows 11 rounds the window corners.
    pad = overlay_window()
    pad.configure(bg="#1a232c")
    picture = tk.Label(pad, bd=0, bg="#1a232c")
    picture.pack()
    pad.update_idletasks()
    _no_activate(pad)
    _round_corners(pad)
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
        from PIL import ImageTk
        from . import pad_render

        image = ImageTk.PhotoImage(pad_render.render(data, data.get("scale")))
        images[:] = [image]
        picture.config(image=image)
        W, H = image.width(), image.height()
        sw, sh = pad.winfo_screenwidth(), pad.winfo_screenheight()
        vertical, _, horizontal = (data.get("position") or "bottom").partition("-")
        if vertical in ("left", "right", "center"):
            vertical, horizontal = "middle", vertical
        margin = 40
        sx = {"left": margin, "right": sw - W - margin}.get(horizontal, (sw - W) // 2)
        bottom_gap = 180 if horizontal not in ("left", "right") else margin  # room for the toast at the bottom centre
        sy = {"top": margin, "middle": (sh - H) // 2}.get(vertical, sh - H - bottom_gap)
        pad.geometry(f"{W}x{H}+{max(sx, 0)}+{max(sy, 0)}")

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
                    pad.attributes("-alpha", min(max(float(payload.get("opacity") or 1), 0.3), 1.0))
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
