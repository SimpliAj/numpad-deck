"""Thin ctypes wrapper around the Interception keyboard driver."""
import ctypes

from . import paths

KEY_UP, KEY_E0, KEY_E1 = 0x01, 0x02, 0x04
FILTER_ALL = 0xFFFF
MAX_KEYBOARD = 10


class KeyStroke(ctypes.Structure):
    _fields_ = [("code", ctypes.c_ushort), ("state", ctypes.c_ushort), ("information", ctypes.c_uint)]


class Stroke(ctypes.Union):
    # sizeof(InterceptionStroke) == sizeof(InterceptionMouseStroke) == 20
    _fields_ = [("key", KeyStroke), ("raw", ctypes.c_char * 20)]


Predicate = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_int)

try:
    ic = ctypes.CDLL(str(paths.interception_dll()))
except OSError:
    ic = None
else:
    ic.interception_create_context.restype = ctypes.c_void_p
    ic.interception_set_filter.argtypes = [ctypes.c_void_p, Predicate, ctypes.c_ushort]
    ic.interception_wait_with_timeout.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
    ic.interception_receive.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.POINTER(Stroke), ctypes.c_uint]
    ic.interception_send.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.POINTER(Stroke), ctypes.c_uint]
    ic.interception_get_hardware_id.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint]
    ic.interception_get_hardware_id.restype = ctypes.c_uint

# The context and the deck device, shared with keys.py for sending synthetic strokes.
current = {"ctx": None, "device": None}


def create_context():
    return ic.interception_create_context() if ic else None


def hardware_id(ctx, device):
    buf = ctypes.create_unicode_buffer(500)
    n = ic.interception_get_hardware_id(ctx, device, buf, ctypes.sizeof(buf))
    return buf.value if n else ""


def keyboards(ctx):
    return {d: hardware_id(ctx, d) for d in range(1, MAX_KEYBOARD + 1)}


def set_filters(ctx, capture):
    """Capture every key of the devices in `capture`, leave all other keyboards untouched."""
    ic.interception_set_filter(ctx, Predicate(lambda d: int(1 <= d <= MAX_KEYBOARD and d not in capture)), 0)
    ic.interception_set_filter(ctx, Predicate(lambda d: int(d in capture)), FILTER_ALL)


def wait(ctx, stroke, timeout_ms=500):
    device = ic.interception_wait_with_timeout(ctx, timeout_ms)
    if device <= 0 or ic.interception_receive(ctx, device, ctypes.byref(stroke), 1) <= 0:
        return 0
    return device


def send(ctx, device, stroke):
    ic.interception_send(ctx, device, ctypes.byref(stroke), 1)


def key_id(stroke):
    k = stroke.key
    return ("e0" if k.state & KEY_E0 else "e1" if k.state & KEY_E1 else "") + f"{k.code:02x}"


def is_up(stroke):
    return bool(stroke.key.state & KEY_UP)
