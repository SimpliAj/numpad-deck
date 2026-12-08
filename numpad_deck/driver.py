"""Talks to the Interception keyboard driver directly via DeviceIoControl.

Only the keyboard devices (\\\\.\\interception00-09) are opened, so the app works
without the Interception mouse filter, which breaks mice after reconnects.
"""
import ctypes
from ctypes import wintypes

KEY_UP, KEY_E0, KEY_E1 = 0x01, 0x02, 0x04
FILTER_ALL = 0xFFFF
MAX_KEYBOARD = 10

IOCTL_SET_FILTER = 0x222010
IOCTL_SET_EVENT = 0x222040
IOCTL_WRITE = 0x222080
IOCTL_READ = 0x222100
IOCTL_GET_HARDWARE_ID = 0x222200
GENERIC_READ, OPEN_EXISTING = 0x80000000, 3
INVALID_HANDLE = wintypes.HANDLE(-1).value
WAIT_TIMEOUT, WAIT_FAILED = 0x102, 0xFFFFFFFF


class KeyStroke(ctypes.Structure):
    _fields_ = [("code", ctypes.c_ushort), ("state", ctypes.c_ushort), ("information", ctypes.c_uint)]


class Stroke(ctypes.Union):
    _fields_ = [("key", KeyStroke), ("raw", ctypes.c_char * 20)]


class KeyboardInputData(ctypes.Structure):
    _fields_ = [("unit_id", ctypes.c_ushort), ("make_code", ctypes.c_ushort), ("flags", ctypes.c_ushort),
                ("reserved", ctypes.c_ushort), ("extra", ctypes.c_ulong)]


try:
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
except (OSError, AttributeError):
    k32 = None
else:
    k32.CreateFileW.restype = wintypes.HANDLE
    k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                                wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    k32.CreateEventW.restype = wintypes.HANDLE
    k32.CreateEventW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
    k32.DeviceIoControl.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD,
                                    wintypes.LPVOID, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID]
    k32.WaitForMultipleObjects.restype = wintypes.DWORD
    k32.WaitForMultipleObjects.argtypes = [wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE), wintypes.BOOL,
                                           wintypes.DWORD]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]

# The context and the deck device, shared with keys.py for sending synthetic strokes.
current = {"ctx": None, "device": None}


def _ioctl(handle, code, inbuf=None, insize=0, outbuf=None, outsize=0):
    done = wintypes.DWORD()
    ok = k32.DeviceIoControl(handle, code, inbuf, insize, outbuf, outsize, ctypes.byref(done), None)
    return done.value if ok else -1


def create_context():
    """Map device number (1-10) -> (handle, event) for every keyboard slot the driver offers."""
    if not k32:
        return None
    ctx = {}
    for i in range(MAX_KEYBOARD):
        h = k32.CreateFileW(r"\\.\interception%02d" % i, GENERIC_READ, 0, None, OPEN_EXISTING, 0, None)
        if h in (None, INVALID_HANDLE):
            continue
        ev = k32.CreateEventW(None, True, False, None)
        pad = (wintypes.HANDLE * 2)(ev, None)
        if not ev or _ioctl(h, IOCTL_SET_EVENT, pad, ctypes.sizeof(pad)) < 0:
            k32.CloseHandle(h)
            if ev:
                k32.CloseHandle(ev)
            continue
        ctx[i + 1] = (h, ev)
    return ctx or None


def hardware_id(ctx, device):
    if device not in ctx:
        return ""
    buf = ctypes.create_unicode_buffer(500)
    n = _ioctl(ctx[device][0], IOCTL_GET_HARDWARE_ID, None, 0, buf, ctypes.sizeof(buf))
    return buf.value if n > 0 else ""


def keyboards(ctx):
    return {d: hardware_id(ctx, d) for d in range(1, MAX_KEYBOARD + 1)}


def _set_filter(ctx, device, value):
    f = ctypes.c_ushort(value)
    _ioctl(ctx[device][0], IOCTL_SET_FILTER, ctypes.byref(f), ctypes.sizeof(f))


def set_filters(ctx, capture):
    """Capture every key of the devices in `capture`, leave all other keyboards untouched."""
    for d in ctx:
        _set_filter(ctx, d, FILTER_ALL if d in capture else 0)


def wait(ctx, stroke, timeout_ms=500):
    devices = list(ctx)
    events = (wintypes.HANDLE * len(devices))(*(ctx[d][1] for d in devices))
    r = k32.WaitForMultipleObjects(len(devices), events, False, timeout_ms)
    if r in (WAIT_TIMEOUT, WAIT_FAILED) or r >= len(devices):
        return 0
    device = devices[r]
    raw = KeyboardInputData()
    if _ioctl(ctx[device][0], IOCTL_READ, None, 0, ctypes.byref(raw), ctypes.sizeof(raw)) < ctypes.sizeof(raw):
        return 0
    stroke.key.code, stroke.key.state, stroke.key.information = raw.make_code, raw.flags, raw.extra
    return device


def send(ctx, device, stroke):
    if device not in ctx:
        return
    raw = KeyboardInputData(0, stroke.key.code, stroke.key.state, 0, stroke.key.information)
    _ioctl(ctx[device][0], IOCTL_WRITE, ctypes.byref(raw), ctypes.sizeof(raw))


def key_id(stroke):
    k = stroke.key
    return ("e0" if k.state & KEY_E0 else "e1" if k.state & KEY_E1 else "") + f"{k.code:02x}"


def is_up(stroke):
    return bool(stroke.key.state & KEY_UP)
