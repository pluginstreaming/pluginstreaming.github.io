# -*- coding: utf-8 -*-
"""Testes para a classificação de disponibilidade dos servidores FILMOM."""

from __future__ import absolute_import, unicode_literals

import base64
import os
import sys
import time
import types
import unittest
import urllib.error
from unittest import mock


ADDON_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "plugin.video.filmom"))
sys.path.insert(0, ADDON_ROOT)


class StubAddon(object):
    def __init__(self, _addon_id):
        pass


sys.modules.setdefault("xbmc", types.ModuleType("xbmc"))
sys.modules["xbmc"].LOGWARNING = 2
sys.modules["xbmc"].LOGDEBUG = 0
sys.modules["xbmc"].LOGERROR = 4
sys.modules["xbmc"].log = lambda *_args, **_kwargs: None

xbmcaddon = types.ModuleType("xbmcaddon")
xbmcaddon.Addon = StubAddon
sys.modules.setdefault("xbmcaddon", xbmcaddon)
sys.modules.setdefault("xbmcgui", types.ModuleType("xbmcgui"))
sys.modules.setdefault("xbmcvfs", types.ModuleType("xbmcvfs"))

from resources.lib import auth, updater, xtream  # noqa: E402


class FakeResponse(object):
    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self):
        return self.body


def server(password="secret", username="filmom"):
    encoded_password = "b64:" + base64.urlsafe_b64encode(password.encode("utf-8")).decode("ascii") if password else ""
    return {
        "name": "Servidor 1",
        "number": "1",
        "url": "http://media.example.test",
        "username": username,
        "password": encoded_password,
    }


class ServerStatusTests(unittest.TestCase):
    def test_valid_api_authentication_is_online(self):
        response = FakeResponse(b'{"user_info":{"auth":1}}')
        with mock.patch.object(xtream.urllib.request, "urlopen", return_value=response):
            self.assertEqual(xtream.check_server_status(server()), "online")

    def test_disabled_account_is_offline(self):
        response = FakeResponse(b'{"user_info":{"auth":1,"status":"Disabled"}}')
        with mock.patch.object(xtream.urllib.request, "urlopen", return_value=response):
            self.assertEqual(xtream.check_server_status(server()), "offline")

    def test_expired_account_is_offline(self):
        expired = int(time.time()) - 3600
        response = FakeResponse(("{\"user_info\":{\"auth\":1,\"status\":\"Active\",\"exp_date\":\"%d\"}}" % expired).encode("ascii"))
        with mock.patch.object(xtream.urllib.request, "urlopen", return_value=response):
            self.assertEqual(xtream.check_server_status(server()), "offline")

    def test_invalid_api_authentication_is_offline_for_addon_use(self):
        response = FakeResponse(b'{"user_info":{"auth":0}}')
        with mock.patch.object(xtream.urllib.request, "urlopen", return_value=response):
            self.assertEqual(xtream.check_server_status(server()), "offline")

    def test_auth_http_error_is_offline_for_addon_use(self):
        error = urllib.error.HTTPError("http://media.example.test", 401, "Unauthorized", {}, None)
        with mock.patch.object(xtream.urllib.request, "urlopen", side_effect=error):
            self.assertEqual(xtream.check_server_status(server()), "offline")

    def test_forbidden_http_error_is_offline_for_addon_use(self):
        error = urllib.error.HTTPError("http://media.example.test", 403, "Forbidden", {}, None)
        with mock.patch.object(xtream.urllib.request, "urlopen", side_effect=error):
            self.assertEqual(xtream.check_server_status(server()), "offline")

    def test_missing_api_http_error_is_offline(self):
        error = urllib.error.HTTPError("http://media.example.test", 404, "Not Found", {}, None)
        with mock.patch.object(xtream.urllib.request, "urlopen", side_effect=error):
            self.assertEqual(xtream.check_server_status(server()), "offline")

    def test_server_error_is_offline(self):
        error = urllib.error.HTTPError("http://media.example.test", 503, "Unavailable", {}, None)
        with mock.patch.object(xtream.urllib.request, "urlopen", side_effect=error):
            self.assertEqual(xtream.check_server_status(server()), "offline")

    def test_network_error_is_offline(self):
        with mock.patch.object(xtream.urllib.request, "urlopen", side_effect=urllib.error.URLError("unreachable")):
            self.assertEqual(xtream.check_server_status(server()), "offline")

    def test_incomplete_credentials_are_unknown_without_request(self):
        with mock.patch.object(xtream.urllib.request, "urlopen") as request:
            self.assertEqual(xtream.check_server_status(server(password="")), "unknown")
            request.assert_not_called()

    def test_epg_events_normalizes_common_xtream_payload(self):
        encoded_title = base64.b64encode("Jornal da Noite".encode("utf-8")).decode("ascii")
        encoded_description = base64.b64encode("Resumo do programa".encode("utf-8")).decode("ascii")
        payload = [{"title": encoded_title, "description": encoded_description, "start": "19:30", "end": "20:00"}]
        with mock.patch.object(xtream, "api_url", return_value="https://media.example.test/player_api.php?action=get_short_epg") as api, \
                mock.patch.object(xtream, "request_json", return_value=payload) as request:
            events = xtream.epg_events("77", limit=2)

        self.assertEqual(events, [{"title": "Jornal da Noite", "description": "Resumo do programa",
                                   "start": "19:30", "end": "20:00", "category": ""}])
        api.assert_called_once_with("get_short_epg", stream_id="77", limit=2)
        request.assert_called_once_with("https://media.example.test/player_api.php?action=get_short_epg", silent=True)

    def test_epg_events_tolerates_provider_without_epg(self):
        with mock.patch.object(xtream, "api_url", return_value="https://media.example.test/player_api.php"), \
                mock.patch.object(xtream, "request_json", return_value={"epg_listings": []}):
            self.assertEqual(xtream.epg_events("77"), [])

    def test_epg_events_falls_back_to_simple_data_table(self):
        def endpoint(action, **_kwargs):
            return "https://media.example.test/" + action

        fallback = {"epg_listings": [{"title": "Filme da noite", "start": "20:00", "stop": "22:00"}]}
        with mock.patch.object(xtream, "api_url", side_effect=endpoint), \
                mock.patch.object(xtream, "request_json", side_effect=[[], fallback]) as request:
            events = xtream.epg_events("77")

        self.assertEqual(events[0]["title"], "Filme da noite")
        self.assertEqual(events[0]["start"], "20:00")
        self.assertEqual(events[0]["end"], "22:00")
        self.assertEqual(request.call_count, 2)

    def test_epg_events_without_channel_id_does_not_make_request(self):
        with mock.patch.object(xtream, "request_json") as request:
            self.assertEqual(xtream.epg_events(""), [])
            request.assert_not_called()

    def test_authenticated_navigation_does_not_refresh_servers_before_interval(self):
        last = 1000
        now = last + auth.SERVERS_REFRESH_INTERVAL_SECONDS - 1
        with mock.patch.object(auth, "_save_success"), \
                mock.patch.object(auth.config, "has_credentials", return_value=True), \
                mock.patch.object(auth.config, "get_setting", return_value=str(last)), \
                mock.patch.object(auth.config, "refresh_servers_from_source") as refresh, \
                mock.patch.object(auth.time, "time", return_value=now):
            self.assertTrue(auth._finish_success("cliente", {"id": "1"}, silent=True))
        refresh.assert_not_called()

    def test_authenticated_navigation_refreshes_servers_at_interval_using_cache(self):
        last = 1000
        now = last + auth.SERVERS_REFRESH_INTERVAL_SECONDS
        with mock.patch.object(auth, "_save_success"), \
                mock.patch.object(auth.config, "has_credentials", return_value=True), \
                mock.patch.object(auth.config, "get_setting", return_value=str(last)), \
                mock.patch.object(auth.config, "set_setting") as set_setting, \
                mock.patch.object(auth.config, "refresh_servers_from_source", return_value=True) as refresh, \
                mock.patch.object(auth.time, "time", return_value=now):
            self.assertTrue(auth._finish_success("cliente", {"id": "1"}, silent=True))
        refresh.assert_called_once_with(use_cache=True)
        set_setting.assert_called_once_with(auth.LAST_SERVERS_REFRESH_SETTING, str(now))

    def test_catalog_lists_use_long_cache_and_short_default_timeout(self):
        self.assertEqual(xtream._api_cache_ttl("?action=get_vod_streams"), 6 * 60 * 60)
        self.assertEqual(xtream._api_cache_ttl("?action=get_series"), 6 * 60 * 60)
        self.assertEqual(xtream._api_cache_ttl("?action=get_live_streams"), 30 * 60)
        self.assertEqual(xtream.timeout(), 5)
        with mock.patch.object(auth.config, "get_setting", return_value="20"):
            self.assertEqual(xtream.timeout(), 8)
            self.assertEqual(auth.config._timeout(), 8)

    def test_failed_update_manifest_is_throttled_for_fifteen_minutes(self):
        values = {
            updater.LAST_UPDATE_ATTEMPT_SETTING: "1000",
            updater.LAST_UPDATE_CHECK_SETTING: "900",
        }
        with mock.patch.object(updater.config, "get_setting",
                               side_effect=lambda key, default="": values.get(key, default)), \
                mock.patch.object(updater.time, "time", return_value=1000 + updater.UPDATE_FAILURE_RETRY_SECONDS - 1):
            self.assertFalse(updater._should_check_now())

        with mock.patch.object(updater.config, "get_setting",
                               side_effect=lambda key, default="": values.get(key, default)), \
                mock.patch.object(updater.time, "time", return_value=1000 + updater.UPDATE_FAILURE_RETRY_SECONDS):
            self.assertTrue(updater._should_check_now())


if __name__ == "__main__":
    unittest.main()
