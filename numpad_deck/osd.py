"""On-screen display: a small toast near the bottom of the screen after a key fired.

Runs its own Tk loop on a background thread. The window never takes focus and ignores the mouse,
so it doesn't interrupt games or typing.
"""
import ctypes
import queue
import threading

_queue = queue.Queue()
COLORS = {"on": "#5fc97a", "off": "#ec6f5f", None: "#f2b544"}
TEXT = {
    "de": {"mic_off": "Mikro stumm", "mic_on": "Mikro an", "deaf_on": "Ton aus", "deaf_off": "Ton an", "on": "an", "off": "aus"},
    "en": {"mic_off": "Mic muted", "mic_on": "Mic on", "deaf_on": "Deafened", "deaf_off": "Sound on", "on": "on", "off": "off"},
}


def show(text, state=None, ms=1400):
    _queue.put((text, state, ms))


def _no_activate(widget):
    user32 = ctypes.windll.user32
    hwnd = user32.GetParent(widget.winfo_id())
    style = user32.GetWindowLongW(hwnd, -20)  # GWL_EXSTYLE
    # WS_EX_NOACTIVATE | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_TOPMOST | WS_EX_LAYERED
    user32.SetWindowLongW(hwnd, -20, style | 0x08000000 | 0x20 | 0x80 | 0x8 | 0x80000)


def run():
    import tkinter as tk

    root = tk.Tk()
    root.withdraw()
    win = tk.Toplevel(root)
    win.overrideredirect(True)
    win.attributes("-topmost", True)
    win.attributes("-alpha", 0.0)
    frame = tk.Frame(win, bg="#1a232c", padx=18, pady=11, highlightthickness=1, highlightbackground="#2a3643")
    frame.pack()
    dot = tk.Label(frame, text="●", font=("Segoe UI", 12), bg="#1a232c")
    dot.pack(side="left", padx=(0, 10))
    label = tk.Label(frame, font=("Segoe UI Semibold", 13), fg="#e6ebf0", bg="#1a232c", justify="left")
    label.pack(side="left")
    win.update_idletasks()
    _no_activate(win)
    hide = {"job": None}

    def fade(alpha):
        if alpha <= 0:
            win.attributes("-alpha", 0.0)
            return
        win.attributes("-alpha", alpha)
        hide["job"] = root.after(30, fade, round(alpha - 0.1, 2))

    def poll():
        try:
            while True:
                text, state, ms = _queue.get_nowait()
                multiline = "\n" in text
                label.config(text=text, font=("Consolas", 12) if multiline else ("Segoe UI Semibold", 13))
                dot.config(fg=COLORS.get(state, COLORS[None]))
                dot.pack_configure(anchor="n" if multiline else "center")
                win.update_idletasks()
                w, h = win.winfo_reqwidth(), win.winfo_reqheight()
                x = (win.winfo_screenwidth() - w) // 2
                y = win.winfo_screenheight() - h - 120
                win.geometry(f"+{x}+{y}")
                win.attributes("-alpha", 0.94)
                if hide["job"]:
                    root.after_cancel(hide["job"])
                hide["job"] = root.after(ms, fade, 0.9)
        except queue.Empty:
            pass
        root.after(40, poll)

    poll()
    root.mainloop()


def start():
    threading.Thread(target=run, daemon=True).start()
