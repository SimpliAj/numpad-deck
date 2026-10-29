"""OBS Studio via obs-websocket v5."""
import base64
import hashlib
import json
import uuid

import websocket

from ..errors import ActionError
from . import store

DEFAULT_URL = "ws://127.0.0.1:4455"
status = "not_configured"


def configured():
    return bool(store.load().get("obs"))


def save(url, password):
    global status
    store.put("obs", {"url": url.strip() or DEFAULT_URL, "password": password})
    status = "connecting"


def call(*requests):
    global status
    c = store.get("obs")
    try:
        ws = websocket.create_connection(c.get("url") or DEFAULT_URL, timeout=3)
    except OSError:
        status = "obs_not_running"
        raise ActionError("obs_not_running")
    try:
        hello = json.loads(ws.recv())["d"]
        ident = {"rpcVersion": 1}
        auth = hello.get("authentication")
        if auth:
            secret = base64.b64encode(hashlib.sha256((c.get("password", "") + auth["salt"]).encode()).digest()).decode()
            ident["authentication"] = base64.b64encode(hashlib.sha256((secret + auth["challenge"]).encode()).digest()).decode()
        ws.send(json.dumps({"op": 1, "d": ident}))
        try:
            json.loads(ws.recv())
        except websocket.WebSocketException:
            status = "wrong_password"
            raise ActionError("wrong_password")
        results = []
        for kind, data in requests:
            rid = str(uuid.uuid4())
            ws.send(json.dumps({"op": 6, "d": {"requestType": kind, "requestId": rid, "requestData": data}}))
            while True:
                m = json.loads(ws.recv())
                if m["op"] == 7 and m["d"]["requestId"] == rid:
                    break
            result = m["d"]["requestStatus"]
            if not result["result"]:
                raise ActionError("obs_request", message=result.get("comment") or kind)
            results.append(m["d"].get("responseData") or {})
        status = "connected"
        return results
    finally:
        ws.close()


def action(value):
    kind, _, arg = value.partition(":")
    if kind == "scene":
        call(("SetCurrentProgramScene", {"sceneName": arg}))
    elif kind == "mute":
        call(("ToggleInputMute", {"inputName": arg}))
    elif kind == "record":
        call(("ToggleRecord", {}))
    elif kind == "stream":
        call(("ToggleStream", {}))


def info():
    scenes, inputs = call(("GetSceneList", {}), ("GetInputList", {}))
    return {"scenes": [s["sceneName"] for s in reversed(scenes["scenes"])],
            "inputs": [i["inputName"] for i in inputs["inputs"]]}


def check():
    try:
        info()
    except Exception:
        pass


def snapshot():
    c = store.get("obs")
    return {"status": status if configured() else "not_configured", "configured": configured(), "url": c.get("url", "")}
