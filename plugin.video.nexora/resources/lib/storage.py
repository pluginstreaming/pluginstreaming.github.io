# -*- coding: utf-8 -*-
"""Armazenamento local restrito do perfil deste Kodi; nunca faz chamadas remotas."""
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
        if not isinstance(data, dict):
            return {}
        # Never return pre-0.2.0 provider accounts/server-list caches to the UI.
        data.pop("iptv_accounts", None)
        data.pop("servers_cache", None)
        data.pop("servers_cache_at", None)
        data.pop("nexora_code", None)
        result = dict((key, data[key]) for key in ("active_server", "favorites") if key in data)
        session = data.get("session")
        if isinstance(session, dict):
            safe_session = {field: session[field] for field in
                            ("access_token", "expires_at", "refresh_token", "refresh_expires_at", "code")
                            if field in session}
            if safe_session:
                result["session"] = safe_session
        metadata = data.get("server_metadata")
        if isinstance(metadata, list):
            result["server_metadata"] = [
                {field: server[field] for field in ("id", "name", "api_type", "base_url", "epg_path")
                 if field in server and isinstance(server[field], (text_type, binary_type))}
                for server in metadata if isinstance(server, dict)
            ]
        return result
    except Exception:
        return {}


def save_state(data):
    path = state_path()
    temporary = path + ".tmp"
    data = data if isinstance(data, dict) else {}
    # Fail closed on old/local secrets and server lists: only this allow-list reaches disk.
    payload_data = {}
    active = data.get("active_server")
    if isinstance(active, (text_type, binary_type)):
        payload_data["active_server"] = active
    favorite_fields = ("server_id", "kind", "item_id", "title", "art", "plot", "extension")
    saved_favorites = data.get("favorites")
    if isinstance(saved_favorites, list):
        payload_data["favorites"] = [
            {field: favorite[field] for field in favorite_fields
             if field in favorite and isinstance(favorite[field], (text_type, binary_type))}
            for favorite in saved_favorites if isinstance(favorite, dict)
        ]
    session = data.get("session")
    if isinstance(session, dict):
        payload_data["session"] = {field: session[field] for field in
            ("access_token", "expires_at", "refresh_token", "refresh_expires_at", "code") if field in session}
    metadata = data.get("server_metadata")
    if isinstance(metadata, list):
        payload_data["server_metadata"] = [
            {field: server[field] for field in ("id", "name", "api_type", "base_url", "epg_path")
             if field in server and isinstance(server[field], (text_type, binary_type))}
            for server in metadata if isinstance(server, dict)
        ]
    payload = json.dumps(payload_data, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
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
    try:
        if float(session.get("expires_at", 0)) <= now + 15:
            return None
    except (TypeError, ValueError):
        return None
    token = session.get("access_token")
    return token if isinstance(token, (text_type, binary_type)) and len(token) >= 40 else None


def get_refresh_token(state, now=None):
    session = state.get("session") if isinstance(state, dict) else None
    if not isinstance(session, dict):
        return None
    now = time.time() if now is None else now
    token = session.get("refresh_token")
    if not isinstance(token, (text_type, binary_type)) or len(token) < 40:
        return None
    try:
        if float(session.get("refresh_expires_at", 0)) <= now + 15:
            return None
    except (TypeError, ValueError):
        return None
    return token


def get_session_code(state):
    session = state.get("session") if isinstance(state, dict) else None
    code = session.get("code") if isinstance(session, dict) else None
    return to_unicode(code) if isinstance(code, (text_type, binary_type)) else ""


def put_session(state, access_token, expires_in, refresh_token=None, refresh_expires_in=None, now=None, code=None):
    now = time.time() if now is None else now
    access_lifetime = max(60, min(900, int(expires_in or 0)))
    session = {"access_token": access_token, "expires_at": now + access_lifetime - 15}
    if isinstance(code, (text_type, binary_type)):
        session["code"] = to_unicode(code)
    if isinstance(refresh_token, (text_type, binary_type)) and len(refresh_token) >= 40:
        refresh_lifetime = max(60, min(315360000, int(refresh_expires_in or 315360000)))
        session["refresh_token"] = refresh_token
        session["refresh_expires_at"] = now + refresh_lifetime
    state["session"] = session


def clear_session(state):
    if isinstance(state, dict):
        state.pop("session", None)


def favorites(state):
    value = state.get("favorites", [])
    return value if isinstance(value, list) else []
