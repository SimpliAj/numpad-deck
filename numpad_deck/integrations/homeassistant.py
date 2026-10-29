"""Home Assistant: discovery via mDNS, login via HA's own OAuth flow, entity toggling."""
import json
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from .. import paths
from ..errors import ActionError
from . import store

DOMAINS = ("light", "switch", "fan", "scene", "script", "input_boolean", "cover", "media_player", "button", "automation")
SERVICE = {"scene": "turn_on", "script": "turn_on", "button": "press"}
CLIENT_ID = f"http://127.0.0.1:{paths.PORT}/"
REDIRECT = f"http://127.0.0.1:{paths.PORT}/ha/callback"

status = "not_configured"
entities = {}
_pending = {}  # OAuth state -> HA base url


def configured():
    c = store.get("homeassistant")
    return bool(c.get("url") and (c.get("token") or c.get("refresh_token")))


def discover(seconds=2.5):
    """Find Home Assistant instances announcing themselves via zeroconf."""
    from zeroconf import ServiceBrowser, Zeroconf

    found = {}

    class Listener:
        def add_service(self, zc, type_, name):
            info = zc.get_service_info(type_, name, 2000)
            if not info:
                return
            props = {k.decode(): (v.decode() if isinstance(v, bytes) else v) for k, v in info.properties.items()}
            url = props.get("internal_url") or props.get("base_url")
            if not url and info.parsed_addresses():
                url = f"http://{info.parsed_addresses()[0]}:{info.port}"
            if url:
                found[url.rstrip("/")] = {"url": url.rstrip("/"), "name": props.get("location_name") or name.split(".")[0],
                                         "version": props.get("version", "")}

        def update_service(self, *args):
            pass

        def remove_service(self, *args):
            pass

    zc = Zeroconf()
    try:
        ServiceBrowser(zc, "_home-assistant._tcp.local.", Listener())
        time.sleep(seconds)
    finally:
        zc.close()
    return list(found.values())


def login_url(base):
    base = base.strip().rstrip("/")
    state = secrets.token_urlsafe(16)
    _pending[state] = base
    query = urllib.parse.urlencode({"response_type": "code", "client_id": CLIENT_ID, "redirect_uri": REDIRECT, "state": state})
    return f"{base}/auth/authorize?{query}"


def _token_request(base, **form):
    body = urllib.parse.urlencode({"client_id": CLIENT_ID, **form}).encode()
    req = urllib.request.Request(f"{base}/auth/token", data=body, headers={"Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.load(r)


def finish_login(state, code):
    global status
    base = _pending.pop(state, None)
    if not base:
        return False
    tok = _token_request(base, grant_type="authorization_code", code=code)
    store.put("homeassistant", {"url": base, "access_token": tok["access_token"], "refresh_token": tok["refresh_token"],
                                "expires": time.time() + tok.get("expires_in", 1800) - 60})
    status = "connecting"
    threading.Thread(target=refresh, daemon=True).start()
    return True


def save_token(url, token):
    global status
    store.put("homeassistant", {"url": url.strip().rstrip("/"), "token": token.strip()})
    status = "connecting"
    threading.Thread(target=refresh, daemon=True).start()


def _access_token(c):
    if c.get("token"):
        return c["token"]
    if c.get("refresh_token") and time.time() > c.get("expires", 0):
        tok = _token_request(c["url"], grant_type="refresh_token", refresh_token=c["refresh_token"])
        c["access_token"] = tok["access_token"]
        store.update("homeassistant", access_token=tok["access_token"], expires=time.time() + tok.get("expires_in", 1800) - 60)
    return c.get("access_token")


def request(method, path, body=None):
    c = store.get("homeassistant")
    if not c.get("url"):
        raise ActionError("ha_not_configured")
    req = urllib.request.Request(c["url"] + path, method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": f"Bearer {_access_token(c)}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=8) as r:
        return json.load(r)


def toggle(entity):
    domain = entity.split(".")[0]
    try:
        request("POST", f"/api/services/{domain}/{SERVICE.get(domain, 'toggle')}", {"entity_id": entity})
    except urllib.error.HTTPError as e:
        raise ActionError("ha_http", status=e.code)
    except OSError:
        raise ActionError("ha_unreachable")
    refresh()


def refresh():
    global entities, status
    try:
        states = request("GET", "/api/states")
    except ActionError as e:
        status = "not_configured" if e.code == "ha_not_configured" else e.code
        return
    except urllib.error.HTTPError as e:
        status = "bad_token" if e.code in (400, 401, 403) else "error"
        return
    except OSError:
        status = "unreachable"
        return
    entities = {s["entity_id"]: {"name": s["attributes"].get("friendly_name") or s["entity_id"], "state": s["state"]}
                for s in states if s["entity_id"].split(".")[0] in DOMAINS}
    status = "connected"


def watch():
    while True:
        if configured():
            refresh()
        time.sleep(5)


def snapshot():
    c = store.get("homeassistant")
    return {"status": status, "configured": configured(), "url": c.get("url", ""),
            "login": bool(c.get("refresh_token")), "count": len(entities)}
