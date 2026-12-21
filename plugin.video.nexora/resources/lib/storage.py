# -*- coding: utf-8 -*-
"""Armazenamento local do perfil deste Kodi; nunca faz chamadas remotas."""
from __future__ import absolute_import, unicode_literals

import io
import json
import os
import time

from resources.lib.compat import atomic_replace, binary_type, text_type, to_bytes, to_unicode

STATE_FILENAME = "nexora_local.json"


def profile_dir():
    raw = ""
    try:
        import xbmcaddon
        raw = xbmcaddon.Addon().getAddonInfo("profile")
    except Exception:
        raw = ""
    path = raw
    try:
        import xbmcvfs
        path = xbmcvfs.translatePath(raw)
    except Exception:
        try:
            import xbmc
            path = xbmc.translatePath(raw)
        except Exception:
            path = raw
    path = path or os.path.join(os.path.expanduser("~"), ".nexora")
    path = to_unicode(path)
    if not os.path.isdir(path):
        try:
            os.makedirs(path)
        except OSError:
            if not os.path.isdir(path):
                raise
    try:
        os.chmod(path, 0o700)
    except Exception:
        pass
    return path


def state_path():
    return os.path.join(profile_dir(), STATE_FILENAME)


def load_state():
    path = state_path()
    try:
        with io.open(path, "rb") as handle:
            raw = handle.read()
        data = json.loads(raw.decode("utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_state(data):
    path = state_path()
    temporary = path + ".tmp"
    payload = json.dumps(data or {}, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
    try:
        with open(temporary, "wb") as handle:
            handle.write(to_bytes(payload))
        try:
            os.chmod(temporary, 0o600)
        except Exception:
            pass
        atomic_replace(temporary, path)
        try:
            os.chmod(path, 0o600)
        except Exception:
            pass
    finally:
        try:
            if os.path.exists(temporary):
                os.remove(temporary)
        except Exception:
            pass


def get_cached_session(state, now=None):
    session = state.get("session") if isinstance(state, dict) else None
    if not isinstance(session, dict):
        return None
    now = time.time() if now is None else now
    if session.get("expires_at", 0) <= now + 15:
        return None
    token = session.get("access_token")
    return token if isinstance(token, (text_type, binary_type)) and len(token) >= 40 else None


def put_session(state, access_token, expires_in):
    state["session"] = {
        "access_token": access_token,
        "expires_at": time.time() + max(60, int(expires_in or 0)) - 30,
    }


def clear_session(state):
    state.pop("session", None)


def get_iptv_credentials(state, server_id):
    accounts = state.get("iptv_accounts", {})
    value = accounts.get(server_id) if isinstance(accounts, dict) else None
    if not isinstance(value, dict):
        return None
    if not value.get("username") or not value.get("password"):
        return None
    return {"username": value["username"], "password": value["password"]}


def put_iptv_credentials(state, server_id, username, password):
    accounts = state.setdefault("iptv_accounts", {})
    accounts[server_id] = {"username": username, "password": password}


def clear_iptv_credentials(state, server_id):
    accounts = state.get("iptv_accounts", {})
    if isinstance(accounts, dict):
        accounts.pop(server_id, None)


def favorites(state):
    value = state.get("favorites", [])
    return value if isinstance(value, list) else []
