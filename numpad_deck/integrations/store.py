"""Credentials of the HTTP-style integrations, kept in the user's data folder."""
import json
import threading

from .. import paths

_lock = threading.Lock()


def load():
    return json.loads(paths.INTEGRATIONS.read_text(encoding="utf-8")) if paths.INTEGRATIONS.exists() else {}


def get(name):
    return load().get(name) or {}


def put(name, values):
    with _lock:
        data = load()
        data[name] = values
        paths.INTEGRATIONS.write_text(json.dumps(data, indent=2), encoding="utf-8")


def update(name, **values):
    with _lock:
        data = load()
        data.setdefault(name, {}).update(values)
        paths.INTEGRATIONS.write_text(json.dumps(data, indent=2), encoding="utf-8")
