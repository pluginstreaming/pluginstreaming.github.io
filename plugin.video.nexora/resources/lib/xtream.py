# -*- coding: utf-8 -*-
"""Acesso Xtream por credenciais individuais mantidas apenas no perfil Kodi local."""
from __future__ import absolute_import, unicode_literals

import base64
import hashlib
import json
import os
import time

from resources.lib.compat import HTTPError, Request, URLError, atomic_replace, json_text, quote, to_bytes, to_unicode, urlencode, urlopen, urlsplit
from resources.lib.storage import profile_dir

USER_AGENT = "NEXORA-Kodi/0.1"
MAX_BODY_BYTES = 18 * 1024 * 1024


class XtreamError(Exception):
    pass


def _cache_path(cache_key):
    digest = hashlib.sha1(to_bytes(cache_key)).hexdigest()
    return os.path.join(profile_dir(), "xtream_" + digest + ".json")


def _read_cache(cache_key, max_age=None, allow_stale=False):
    path = _cache_path(cache_key)
    if not os.path.exists(path):
        return None
    try:
        age = time.time() - os.path.getmtime(path)
        if not allow_stale and (age < 0 or age > max_age):
            return None
        with open(path, "rb") as handle:
            return json_text(handle.read())
    except Exception:
        return None


def _write_cache(cache_key, data):
    path = _cache_path(cache_key)
    temporary = path + ".tmp"
    try:
        payload = json.dumps(data, ensure_ascii=True, separators=(",", ":"))
        with open(temporary, "wb") as handle:
            handle.write(to_bytes(payload))
        try:
            os.chmod(temporary, 0o600)
        except Exception:
            pass
        atomic_replace(temporary, path)
    except Exception:
        try:
            if os.path.exists(temporary):
                os.remove(temporary)
        except Exception:
            pass


def _cache_ttl(action):
    if action in ("get_live_categories", "get_vod_categories", "get_series_categories"):
        return 12 * 60 * 60
    if action in ("get_vod_streams", "get_series", "get_vod_info", "get_series_info"):
        return 6 * 60 * 60
    if action == "get_live_streams":
        return 30 * 60
    if action in ("get_short_epg", "get_simple_data_table"):
        return 5 * 60
    return 5 * 60


def _base(server):
    value = to_unicode(server.get("base_url", "")).strip().rstrip("/")
    try:
        parts = urlsplit(value)
    except ValueError:
        raise XtreamError("Endereço do provedor indisponível.")
    if (parts.scheme.lower() not in ("http", "https") or not parts.hostname or parts.username or parts.password
            or parts.query or parts.fragment or parts.path not in ("", "/")):
        raise XtreamError("Endereço do provedor indisponível.")
    return value


def _api_url(server, credentials, action=None, params=None):
    values = {"username": credentials.get("username", ""), "password": credentials.get("password", "")}
    if action:
        values["action"] = action
    if params:
        values.update(params)
    return _base(server) + "/player_api.php?" + urlencode(values)


def _request_json(url, cache_key, ttl, timeout=15):
    cached = _read_cache(cache_key, ttl)
    if cached is not None:
        return cached
    request = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json,text/plain,*/*"})
    response = None
    try:
        response = urlopen(request, timeout=max(5, min(30, int(timeout))))
        raw = response.read(MAX_BODY_BYTES + 1)
        if len(raw) > MAX_BODY_BYTES:
            raise XtreamError("Resposta muito grande do provedor.")
        data = json_text(raw)
        _write_cache(cache_key, data)
        return data
    except HTTPError:
        stale = _read_cache(cache_key, ttl, allow_stale=True)
        if stale is not None:
            return stale
        raise XtreamError("O provedor recusou a solicitação. Confira suas credenciais IPTV.")
    except (URLError, IOError, OSError, ValueError, TypeError):
        stale = _read_cache(cache_key, ttl, allow_stale=True)
        if stale is not None:
            return stale
        raise XtreamError("Não foi possível consultar o provedor. Verifique a conexão e as credenciais IPTV.")
    finally:
        if response is not None:
            try:
                response.close()
            except Exception:
                pass


def request(server, credentials, action=None, params=None, silent=False, timeout=15):
    url = _api_url(server, credentials, action, params)
    # A chave é um hash do URL, portanto nome de usuário e senha não entram no nome do cache.
    key = "xtream:" + hashlib.sha256(to_bytes(url)).hexdigest()
    try:
        return _request_json(url, key, _cache_ttl(action or "account"), timeout)
    except XtreamError:
        if silent:
            return None
        raise


def account_valid(server, credentials):
    data = request(server, credentials, silent=True)
    if not isinstance(data, dict):
        return False
    try:
        user = data.get("user_info", {})
        return str(user.get("auth")) == "1" and str(user.get("status", "Active")).lower() == "active"
    except Exception:
        return False


def categories(server, credentials, kind):
    action = {"live": "get_live_categories", "movie": "get_vod_categories", "series": "get_series_categories"}.get(kind)
    data = request(server, credentials, action)
    return data if isinstance(data, list) else []


def streams(server, credentials, kind, category_id=None):
    action = {"live": "get_live_streams", "movie": "get_vod_streams", "series": "get_series"}.get(kind)
    params = {"category_id": category_id} if category_id not in (None, "", "all") else None
    data = request(server, credentials, action, params)
    return data if isinstance(data, list) else []


def details(server, credentials, kind, item_id):
    action = {"movie": "get_vod_info", "series": "get_series_info"}.get(kind)
    key = "vod_id" if kind == "movie" else "series_id"
    data = request(server, credentials, action, {key: item_id})
    return data if isinstance(data, dict) else {}


def episode_extension(episode):
    ext = to_unicode(episode.get("container_extension", "mp4") or "mp4").lower()
    ext = "".join(ch for ch in ext if ch.isalnum())
    return ext or "mp4"


def stream_url(server, credentials, kind, item_id, extension=None):
    kind_path = {"live": "live", "movie": "movie", "series": "series", "episode": "series"}.get(kind)
    if not kind_path:
        raise XtreamError("Tipo de conteúdo inválido.")
    ext = to_unicode(extension or ("ts" if kind == "live" else "mp4")).lower()
    ext = "".join(ch for ch in ext if ch.isalnum()) or ("ts" if kind == "live" else "mp4")
    username = quote(credentials.get("username", ""))
    password = quote(credentials.get("password", ""))
    stream_id = quote(to_unicode(item_id))
    return "%s/%s/%s/%s/%s.%s" % (_base(server), kind_path, username, password, stream_id, ext)


def _decode_epg(value):
    value = to_unicode(value or "")
    if not value:
        return ""
    try:
        raw = base64.b64decode(to_bytes(value))
        decoded = to_unicode(raw).strip()
        if decoded and any(ch.isalnum() for ch in decoded):
            return decoded
    except Exception:
        pass
    return value


def epg(server, credentials, stream_id, limit=8):
    limit = max(1, min(20, int(limit or 8)))
    data = request(server, credentials, "get_short_epg", {"stream_id": stream_id, "limit": limit}, silent=True)
    entries = data if isinstance(data, list) else []
    if isinstance(data, dict):
        for key in ("epg_listings", "listings", "programs", "data"):
            if isinstance(data.get(key), list):
                entries = data[key]
                break
    result = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        start_ts = entry.get("start_timestamp") or entry.get("start_ts")
        end_ts = entry.get("stop_timestamp") or entry.get("end_timestamp") or entry.get("stop_ts")
        start, end = entry.get("start", ""), entry.get("end", "")
        try:
            if start_ts:
                start = time.strftime("%H:%M", time.localtime(int(float(start_ts))))
        except Exception:
            pass
        try:
            if end_ts:
                end = time.strftime("%H:%M", time.localtime(int(float(end_ts))))
        except Exception:
            pass
        result.append({
            "title": _decode_epg(entry.get("title") or entry.get("name") or "Programa"),
            "description": _decode_epg(entry.get("description") or entry.get("plot") or ""),
            "start": to_unicode(start),
            "end": to_unicode(end),
        })
        if len(result) >= limit:
            break
    return result


XMLTV_MAX_BYTES = 24 * 1024 * 1024
XMLTV_TTL_SECONDS = 15 * 60


def _xmltv_timestamp(value):
    import calendar
    import re
    match = re.match(r"^(\d{14})(?:\s*([+-])(\d{2})(\d{2}))?", to_unicode(value or "").strip())
    if not match:
        return None
    try:
        parts = time.strptime(match.group(1), "%Y%m%d%H%M%S")
        stamp = calendar.timegm(parts)
        if match.group(2):
            offset = int(match.group(3)) * 3600 + int(match.group(4)) * 60
            stamp += -offset if match.group(2) == "+" else offset
        return stamp
    except Exception:
        return None


def _xml_child_text(element, name):
    for child in list(element):
        if child.tag.split("}")[-1].lower() == name.lower():
            return to_unicode(child.text or "").strip()
    return ""


def _epg_channel_id(item):
    for key in ("epg_channel_id", "epg_id", "channel_id"):
        value = item.get(key)
        if value:
            return to_unicode(value)
    return ""


def current_epg_by_channel(server, credentials, timeout=15):
    """Fetch one XMLTV document and cache currently airing titles by channel id."""
    import xml.etree.ElementTree as ET
    epg_path = to_unicode(server.get("epg_path") or "/xmltv.php").strip()
    if not epg_path.startswith("/") or "?" in epg_path or "#" in epg_path:
        epg_path = "/xmltv.php"
    params = {"username": credentials.get("username", ""), "password": credentials.get("password", "")}
    url = _base(server) + epg_path + "?" + urlencode(params)
    cache_key = "xmltv:" + hashlib.sha256(to_bytes(url)).hexdigest()
    cached = _read_cache(cache_key, XMLTV_TTL_SECONDS)
    if isinstance(cached, dict):
        return cached
    request_obj = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/xml,text/xml,*/*"})
    response = None
    try:
        response = urlopen(request_obj, timeout=max(5, min(30, int(timeout))))
        raw = response.read(XMLTV_MAX_BYTES + 1)
        if len(raw) > XMLTV_MAX_BYTES:
            raise XtreamError("O guia de programação do provedor excedeu o limite de segurança.")
        upper_xml = raw.replace(b"\x00", b"").upper()
        if b"<!DOCTYPE" in upper_xml or b"<!ENTITY" in upper_xml:
            raise XtreamError("O guia XMLTV contém declarações XML não permitidas.")
        root = ET.fromstring(raw)
    except HTTPError:
        raise XtreamError("O provedor recusou o guia EPG XMLTV.")
    except (URLError, IOError, OSError, ValueError, ET.ParseError):
        raise XtreamError("Não foi possível consultar o guia EPG XMLTV.")
    finally:
        if response is not None:
            try:
                response.close()
            except Exception:
                pass
    now = time.time()
    result = {}
    for programme in root.iter():
        if programme.tag.split("}")[-1].lower() != "programme":
            continue
        channel = to_unicode(programme.get("channel") or "")
        if not channel or not (programme.get("start") and programme.get("stop")):
            continue
        start = _xmltv_timestamp(programme.get("start"))
        stop = _xmltv_timestamp(programme.get("stop"))
        if start is None or stop is None:
            continue
        if start <= now < stop:
            title = _xml_child_text(programme, "title")
            desc = _xml_child_text(programme, "desc")
            result[channel] = {"title": title or "Programa atual", "description": desc,
                               "start": time.strftime("%H:%M", time.localtime(start)),
                               "end": time.strftime("%H:%M", time.localtime(stop))}
    _write_cache(cache_key, result)
    return result
