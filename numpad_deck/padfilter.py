"""Puts the Interception filter on the deck device only.

Interception normally filters every keyboard. It has 10 slots and never frees one when a device reconnects,
so after enough reconnects all keyboards stop working until a restart. As a filter of the single device it
can't touch any other keyboard.
"""
import ctypes
import os
import re
import subprocess
import sys
import time
import winreg
from ctypes import wintypes
from pathlib import Path

from . import paths

FILTER = "keyboard"
CLASS_GUID = "{4d36e96b-e325-11ce-bfc1-08002be10318}"
CLASS_KEY = rf"SYSTEM\CurrentControlSet\Control\Class\{CLASS_GUID}"
DRIVER_FILE = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "drivers" / "keyboard.sys"

MATCH = re.compile(r"[A-Z0-9_&{}.\-]{1,200}")
LIST_CLASS, LIST_PRESENT, LOCATE_PHANTOM = 0x200, 0x100, 1
PROP_HARDWARE_ID, PROP_UPPER_FILTERS = 0x02, 0x12
REG_MULTI_SZ, DEVPROP_STRING_LIST = 7, 0x2012


class DevPropKey(ctypes.Structure):
    _fields_ = [("guid", ctypes.c_ubyte * 16), ("pid", wintypes.ULONG)]


DEVICE_STACK = DevPropKey((ctypes.c_ubyte * 16)(0x7e, 0x94, 0x0b, 0x54, 0x40, 0x8b, 0xbc, 0x45,
                                              0xa8, 0xa2, 0x6a, 0x0b, 0x89, 0x4c, 0xbd, 0xa2), 14)
cfg = ctypes.WinDLL("cfgmgr32")


def _multi(raw):
    return [s for s in raw.decode("utf-16-le", "ignore").split("\0") if s]


def _instances(present=True):
    flags = LIST_CLASS | (LIST_PRESENT if present else 0)
    size = wintypes.ULONG()
    if cfg.CM_Get_Device_ID_List_SizeW(ctypes.byref(size), CLASS_GUID, flags):
        return []
    buf = ctypes.create_unicode_buffer(size.value + 1)
    if cfg.CM_Get_Device_ID_ListW(CLASS_GUID, buf, size, flags):
        return []
    return [s for s in buf[:].split("\0") if s]


def _node(instance):
    node = wintypes.DWORD()
    return None if cfg.CM_Locate_DevNodeW(ctypes.byref(node), instance, LOCATE_PHANTOM) else node


def _property(node, prop):
    kind, size, buf = wintypes.ULONG(), wintypes.ULONG(8192), ctypes.create_string_buffer(8192)
    if cfg.CM_Get_DevNode_Registry_PropertyW(node, prop, ctypes.byref(kind), buf, ctypes.byref(size), 0):
        return []
    return _multi(buf.raw[:size.value])


def _in_stack(node):
    """Whether the running device really goes through the filter, whatever the registry says."""
    kind, size, buf = wintypes.ULONG(), wintypes.ULONG(8192), ctypes.create_string_buffer(8192)
    if cfg.CM_Get_DevNode_PropertyW(node, ctypes.byref(DEVICE_STACK), ctypes.byref(kind), buf, ctypes.byref(size), 0):
        return False
    return kind.value == DEVPROP_STRING_LIST and rf"\Driver\{FILTER}".lower() in [s.lower() for s in _multi(buf.raw[:size.value])]


def devices(present=True):
    from .engine import device_match
    found = []
    for instance in _instances(present):
        node = _node(instance)
        hwid = next(iter(_property(node, PROP_HARDWARE_ID)), "") if node else ""
        if hwid:
            found.append({"instance": instance, "hwid": hwid, "match": device_match(hwid),
                          "filters": _property(node, PROP_UPPER_FILTERS), "active": _in_stack(node)})
    return found


def class_filters():
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, CLASS_KEY) as k:
        return winreg.QueryValueEx(k, "UpperFilters")[0]


def without(filters):
    return [f for f in filters if f.lower() != FILTER]


def has(filters):
    return len(without(filters)) != len(filters)


def status(found, match, in_class):
    """What the dashboard has to ask for: "bind" (needs admin rights), "restart" or nothing ("ok")."""
    mine = [d for d in found if d["match"] == match]
    if in_class or any(not has(d["filters"]) for d in mine):
        return "bind"
    if any(not d["active"] for d in mine) or any(d["active"] for d in found if d["match"] != match and not has(d["filters"])):
        return "restart"
    return "ok"


def plan(found, match):
    """New filter lists for the devices that need a change."""
    changes = {}
    for d in found:
        new = without(d["filters"]) + ([FILTER] if d["match"] == match else [])
        if new != d["filters"]:
            changes[d["instance"]] = new
    return changes


def _set_filters(instance, filters):
    data = ("".join(f + "\0" for f in filters) + "\0").encode("utf-16-le") if filters else None
    node = _node(instance)
    if node is None or cfg.CM_Set_DevNode_Registry_PropertyW(node, PROP_UPPER_FILTERS, data, len(data or b""), 0):
        raise OSError(f"can't set the filter of {instance}")


def bind(match):
    """Needs admin rights. An empty match removes the filter from every keyboard."""
    if match and not DRIVER_FILE.exists():
        raise OSError("keyboard.sys is not installed")
    in_class = class_filters()
    if has(in_class):
        # Only ever drops our entry: without kbdclass no keyboard would work.
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, CLASS_KEY, 0, winreg.KEY_SET_VALUE) as k:
            winreg.SetValueEx(k, "UpperFilters", 0, winreg.REG_MULTI_SZ, without(in_class))
    for instance, filters in plan(devices(present=False), match).items():
        _set_filters(instance, filters)
    for d in devices():
        if match and d["match"] == match and not d["active"]:
            subprocess.run(["pnputil", "/restart-device", d["instance"]], creationflags=subprocess.CREATE_NO_WINDOW,
                           stdout=subprocess.DEVNULL, timeout=30)


def request_bind(match):
    """Ask Windows for admin rights and let a second process set the filter. False if declined."""
    if not MATCH.fullmatch(match):
        return False
    if paths.FROZEN:
        exe, args = sys.executable, []
    else:
        exe, args = str(Path(sys.executable).with_name("pythonw.exe")), [str(paths.RESOURCES / "run.pyw")]
    try:
        os.startfile(exe, "runas", subprocess.list2cmdline(args + ["--bind-device", match]))
    except OSError:
        return False
    return True


# ---------- pick the device by pressing one of its keys (Raw Input, works without the driver) ----------

class RawDevice(ctypes.Structure):
    _fields_ = [("page", wintypes.USHORT), ("usage", wintypes.USHORT), ("flags", wintypes.DWORD), ("hwnd", wintypes.HWND)]


class RawKeyboard(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("size", wintypes.DWORD), ("device", wintypes.HANDLE), ("wparam", wintypes.WPARAM),
                ("make", wintypes.USHORT), ("flags", wintypes.USHORT), ("reserved", wintypes.USHORT), ("vkey", wintypes.USHORT),
                ("message", wintypes.UINT), ("extra", wintypes.ULONG)]


def instance_from_raw(name):
    r"""\\?\HID#VID_20A0&PID_422D&MI_00#7&1&0&0000#{guid} -> HID\VID_20A0&PID_422D&MI_00\7&1&0&0000"""
    return "\\".join(name[4:].split("#")[:3]) if name.startswith("\\\\?\\") else ""


def wait_for_key(active):
    """Match of the keyboard whose key is pressed next, or None once active() turns false."""
    user32 = ctypes.WinDLL("user32")
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD] + [ctypes.c_int] * 4 + \
                                      [wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
    user32.GetRawInputData.argtypes = [wintypes.HANDLE, wintypes.UINT, wintypes.LPVOID, ctypes.POINTER(wintypes.UINT), wintypes.UINT]
    user32.GetRawInputDeviceInfoW.argtypes = [wintypes.HANDLE, wintypes.UINT, wintypes.LPVOID, ctypes.POINTER(wintypes.UINT)]
    user32.DestroyWindow.argtypes = [wintypes.HWND]
    user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
    hwnd = user32.CreateWindowExW(0, "STATIC", None, 0, 0, 0, 0, 0, wintypes.HWND(-3), None, None, None)  # HWND_MESSAGE

    def register(flags, target):
        # Generic desktop page: 6 = keyboard, 7 = keypad.
        items = (RawDevice * 2)(*(RawDevice(1, usage, flags, target) for usage in (6, 7)))
        return user32.RegisterRawInputDevices(items, 2, ctypes.sizeof(RawDevice))

    try:
        if not hwnd or not register(0x100, hwnd):  # RIDEV_INPUTSINK: also while another window has the focus
            return None
        msg = wintypes.MSG()
        while active():
            if not user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                time.sleep(0.02)
                continue
            if msg.message == 0xFF:  # WM_INPUT
                raw, size = RawKeyboard(), wintypes.UINT(ctypes.sizeof(RawKeyboard))
                got = user32.GetRawInputData(msg.lParam, 0x10000003, ctypes.byref(raw), ctypes.byref(size), 24)
                if got not in (0, 0xFFFFFFFF, -1) and raw.type == 1 and raw.device and not raw.flags & 1:
                    name, length = ctypes.create_unicode_buffer(512), wintypes.UINT(512)
                    user32.GetRawInputDeviceInfoW(raw.device, 0x20000007, name, ctypes.byref(length))
                    instance = instance_from_raw(name.value).upper()
                    match = next((d["match"] for d in devices() if d["instance"].upper() == instance), None)
                    if match:
                        return match
            user32.DispatchMessageW(ctypes.byref(msg))
        return None
    finally:
        register(1, None)  # RIDEV_REMOVE
        if hwnd:
            user32.DestroyWindow(hwnd)
