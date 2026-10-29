"""Windows audio: playback devices, per-app volume, sound playback."""
import ctypes
import functools
import os
import queue
import threading
import traceback

import comtypes
import psutil
from pycaw.api.audiopolicy import IAudioSessionControl2, IAudioSessionManager2
from pycaw.constants import DEVICE_STATE, EDataFlow, ERole
from pycaw.pycaw import AudioSession, AudioUtilities

from .errors import ActionError

_ole32 = ctypes.WinDLL("ole32")
_ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
_ole32.CoInitializeEx.restype = ctypes.c_long
winmm = ctypes.WinDLL("winmm")
winmm.mciSendStringW.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint, ctypes.c_void_p]
winmm.mciSendStringW.restype = ctypes.c_uint

ROLES = [ERole.eConsole, ERole.eMultimedia, ERole.eCommunications]
SOUND_ALIAS = "numpad_deck_sound"


def _com(fn):
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        hr = _ole32.CoInitializeEx(None, 0x2)  # COINIT_APARTMENTTHREADED; S_FALSE if already initialised
        try:
            return fn(*args, **kwargs)
        except Exception as e:
            # Release COM pointers held by traceback frames before the apartment goes away.
            traceback.clear_frames(e.__traceback__)
            raise
        finally:
            if hr >= 0:
                _ole32.CoUninitialize()
    return wrapper


def _active_renders():
    enum = AudioUtilities.GetDeviceEnumerator()
    coll = enum.EnumAudioEndpoints(EDataFlow.eRender.value, DEVICE_STATE.ACTIVE.value)
    return enum, [coll.Item(i) for i in range(coll.GetCount())]


@_com
def outputs():
    enum, devs = _active_renders()
    if not devs:
        return []
    default = enum.GetDefaultAudioEndpoint(EDataFlow.eRender.value, ERole.eConsole.value).GetId()
    result = []
    for dev in devs:
        d = AudioUtilities.CreateDevice(dev)
        result.append({"id": d.id, "name": d.FriendlyName or d.id, "default": d.id == default})
    return result


@_com
def set_output(device_id):
    if device_id not in [d.GetId() for d in _active_renders()[1]]:
        raise ActionError("audio_device_not_found", id=device_id)
    AudioUtilities.SetDefaultDevice(device_id, ROLES)


def _next_device(devices, device_ids):
    active = {d["id"]: d for d in devices}
    pool = [active[i] for i in device_ids or [] if i in active] or ([] if device_ids else devices)
    if not pool:
        raise ActionError("audio_device_not_found")
    current = next((i for i, d in enumerate(pool) if d["default"]), -1)
    return pool[(current + 1) % len(pool)]


def cycle_output(device_ids=None):
    target = _next_device(outputs(), device_ids)
    set_output(target["id"])
    return target["name"]


def _sessions():
    for dev in _active_renders()[1]:
        mgr = dev.Activate(IAudioSessionManager2._iid_, comtypes.CLSCTX_ALL, None).QueryInterface(IAudioSessionManager2)
        sessions = mgr.GetSessionEnumerator()
        for i in range(sessions.GetCount()):
            session = AudioSession(sessions.GetSession(i).QueryInterface(IAudioSessionControl2))
            try:
                proc = session.Process
                exe = proc and proc.name()
            except psutil.Error:
                exe = None
            if exe:
                yield exe, session


@_com
def sessions():
    found = {}
    for exe, session in _sessions():
        name = session.DisplayName
        if not name or name.startswith("@"):
            name = os.path.splitext(exe)[0]
        found.setdefault(exe.lower(), {"app": exe.lower(), "name": name})
    return list(found.values())


def _apply_volume(volumes, change):
    change = str(change).strip().lower()
    first = volumes[0]
    if change == "mute":
        muted = not first.GetMute()
        for v in volumes:
            v.SetMute(muted, None)
        return {"volume": round(first.GetMasterVolume() * 100), "muted": muted}
    try:
        amount = int(change)
    except ValueError:
        raise ActionError("invalid_volume", value=change)
    level = round(first.GetMasterVolume() * 100) + amount if change[0] in "+-" else amount
    level = min(max(level, 0), 100)
    for v in volumes:
        v.SetMasterVolume(level / 100, None)
    return {"volume": level, "muted": bool(first.GetMute())}


@_com
def app_volume(app, change):
    volumes = [s.SimpleAudioVolume for exe, s in _sessions() if exe.lower() == app.lower()]
    if not volumes:
        raise ActionError("app_not_playing", app=app)
    return _apply_volume(volumes, change)


# MCI aliases belong to the thread that opened them, so every MCI call runs on one worker thread.
_mci_jobs = queue.Queue()
_mci_lock = threading.Lock()
_mci_thread = None


def _mci_worker():
    buf = ctypes.create_unicode_buffer(256)
    while True:
        commands, out = _mci_jobs.get()
        winmm.mciSendStringW(f"close {SOUND_ALIAS}", None, 0, None)
        err = 0
        for cmd in commands:
            err = winmm.mciSendStringW(cmd, buf, 256, None)
            if err:
                winmm.mciSendStringW(f"close {SOUND_ALIAS}", None, 0, None)
                break
        out.put(err)


def _mci(*commands):
    global _mci_thread
    with _mci_lock:
        if _mci_thread is None:
            _mci_thread = threading.Thread(target=_mci_worker, name="mci", daemon=True)
            _mci_thread.start()
    out = queue.Queue()
    _mci_jobs.put((commands, out))
    return out.get()


def play_sound(path):
    if not os.path.isfile(path):
        raise ActionError("sound_failed", path=path)
    if _mci(f'open "{os.path.abspath(path)}" type mpegvideo alias {SOUND_ALIAS}', f"play {SOUND_ALIAS}"):
        raise ActionError("sound_failed", path=path)


def stop_sound():
    _mci()
