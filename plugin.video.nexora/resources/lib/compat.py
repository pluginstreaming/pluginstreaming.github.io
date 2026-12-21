# -*- coding: utf-8 -*-
"""Compatibilidade Python 2.7 (Kodi 18) e Python 3 (Kodi 19+)."""
from __future__ import absolute_import, unicode_literals

import os
import sys

PY2 = sys.version_info[0] == 2
try:
    text_type = unicode
    binary_type = str
except NameError:
    text_type = str
    binary_type = bytes

if PY2:
    import urllib
    import urllib2
    import urlparse
    Request = urllib2.Request
    urlopen = urllib2.urlopen
    HTTPError = urllib2.HTTPError
    URLError = urllib2.URLError
    urlsplit = urlparse.urlsplit
    urlunsplit = urlparse.urlunsplit
    urljoin = urlparse.urljoin
    parse_qs_raw = urlparse.parse_qs
    _urlencode = urllib.urlencode
    _quote = urllib.quote
    _unquote = urllib.unquote
else:
    import urllib.error
    import urllib.parse
    import urllib.request
    Request = urllib.request.Request
    urlopen = urllib.request.urlopen
    HTTPError = urllib.error.HTTPError
    URLError = urllib.error.URLError
    urlsplit = urllib.parse.urlsplit
    urlunsplit = urllib.parse.urlunsplit
    urljoin = urllib.parse.urljoin
    parse_qs_raw = urllib.parse.parse_qs
    _urlencode = urllib.parse.urlencode
    _quote = urllib.parse.quote
    _unquote = urllib.parse.unquote


def to_unicode(value):
    if isinstance(value, text_type):
        return value
    if isinstance(value, binary_type):
        try:
            return value.decode("utf-8", "replace")
        except Exception:
            return text_type(value)
    return text_type(value)


def to_bytes(value):
    if isinstance(value, binary_type):
        return value
    return to_unicode(value).encode("utf-8")


def urlencode(values):
    pairs = []
    for key, value in values.items():
        if value is None:
            continue
        if isinstance(value, (list, tuple)):
            for item in value:
                pairs.append((to_unicode(key), to_unicode(item)))
        else:
            pairs.append((to_unicode(key), to_unicode(value)))
    if PY2:
        pairs = [(to_bytes(key), to_bytes(value)) for key, value in pairs]
        return _urlencode(pairs)
    return _urlencode(pairs, doseq=True)


def quote(value):
    value = to_bytes(value) if PY2 else to_unicode(value)
    return _quote(value, safe="")


def unquote(value):
    value = to_bytes(value) if PY2 else to_unicode(value)
    result = _unquote(value)
    return to_unicode(result)


def parse_qs(query):
    query = to_unicode(query or "")
    values = parse_qs_raw(query, keep_blank_values=True)
    return dict((to_unicode(key), [to_unicode(item) for item in items]) for key, items in values.items())


def json_body(value):
    import json
    rendered = json.dumps(value, ensure_ascii=True, separators=(",", ":"))
    return to_bytes(rendered)


def json_text(raw):
    import json
    return json.loads(to_unicode(raw))


def atomic_replace(source, destination):
    """Replace one local file atomically where supported, including legacy Windows Python."""
    replace = getattr(os, "replace", None)
    if replace is not None:
        replace(source, destination)
        return
    if os.name != "nt":
        os.rename(source, destination)
        return
    backup = destination + ".nexora-backup"
    try:
        if os.path.exists(backup):
            os.remove(backup)
        if os.path.exists(destination):
            os.rename(destination, backup)
        try:
            os.rename(source, destination)
        except Exception:
            if os.path.exists(backup):
                os.rename(backup, destination)
            raise
        if os.path.exists(backup):
            os.remove(backup)
    except Exception:
        if os.path.exists(backup) and not os.path.exists(destination):
            try:
                os.rename(backup, destination)
            except Exception:
                pass
        raise
