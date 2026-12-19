# -*- coding: utf-8 -*-
"""Testes da lista visual de servidores OFF/ON do FILMOM."""

from __future__ import absolute_import, unicode_literals

import os
import sys
import types
import unittest
from unittest import mock

ADDON_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "plugin.video.filmom"))
sys.path.insert(0, ADDON_ROOT)


class StubAddon(object):
    def __init__(self, _addon_id):
        pass

    def getAddonInfo(self, key):
        return "/tmp/filmom" if key == "path" else "/tmp/filmom-profile"

    def getSetting(self, _key):
        return ""

    def setSetting(self, *_args):
        pass


class FakeListItem(object):
    def __init__(self, label=""):
        self.label = label

    def setArt(self, *_args, **_kwargs):
        pass

    def setInfo(self, *_args, **_kwargs):
        pass

    def setProperty(self, *_args, **_kwargs):
        pass


class FakeProgress(object):
    def create(self, *_args, **_kwargs):
        pass

    def update(self, *_args, **_kwargs):
        pass

    def iscanceled(self):
        return False

    def close(self):
        pass


xbmc = sys.modules.setdefault("xbmc", types.ModuleType("xbmc"))
xbmc.LOGWARNING = 2
xbmc.LOGDEBUG = 0
xbmc.LOGERROR = 4
xbmc.LOGINFO = 1
xbmc.NOTIFICATION_INFO = 0
xbmc.NOTIFICATION_WARNING = 1
xbmc.log = lambda *_args, **_kwargs: None
xbmc.translatePath = lambda path: path
xbmc.executebuiltin = lambda *_args, **_kwargs: None

xbmcaddon = sys.modules.setdefault("xbmcaddon", types.ModuleType("xbmcaddon"))
xbmcaddon.Addon = StubAddon
xbmcvfs = sys.modules.setdefault("xbmcvfs", types.ModuleType("xbmcvfs"))
xbmcvfs.translatePath = lambda path: path
xbmcvfs.exists = lambda _path: False
xbmcvfs.mkdirs = lambda _path: True
xbmcvfs.delete = lambda _path: None
xbmcgui = sys.modules.setdefault("xbmcgui", types.ModuleType("xbmcgui"))
xbmcgui.ListItem = FakeListItem
xbmcgui.DialogProgress = FakeProgress
xbmcgui.Dialog = lambda: mock.Mock()
xbmcplugin = sys.modules.setdefault("xbmcplugin", types.ModuleType("xbmcplugin"))

from resources.lib import config, xtream  # noqa: E402

ADDON = config.ADDON
ADDON.getAddonInfo = lambda key: "/tmp/filmom" if key == "path" else "/tmp/filmom-profile"
xbmcplugin.addDirectoryItem = lambda _handle, _url, item, isFolder=True: _DIRECTORY_ITEMS.append(item.label)
xbmcplugin.setContent = lambda *_args, **_kwargs: None
_DIRECTORY_ITEMS = []

_original_argv = list(sys.argv)
sys.argv = [sys.argv[0], "1", ""]
from resources.lib import ui  # noqa: E402
sys.argv = _original_argv
import default as addon_entry  # noqa: E402


class OfflineServerListTests(unittest.TestCase):
    def setUp(self):
        _DIRECTORY_ITEMS[:] = []
        self.servers = [
            {"name": "Servidor 1", "number": "1"},
            {"name": "Servidor 2", "number": "2"},
            {"name": "Servidor 3", "number": "3"},
            {"name": "Servidor 4", "number": "4"},
        ]
        self.statuses = {"1": "offline", "2": "reachable", "3": "online", "4": "offline"}

    def test_off_and_on_headers_and_numbers_have_requested_colors(self):
        with mock.patch.object(config, "refresh_servers_from_source"), \
                mock.patch.object(config, "load_config", return_value={}), \
                mock.patch.object(config, "get_servers", return_value=self.servers), \
                mock.patch.object(config, "server_has_credentials", return_value=True), \
                mock.patch.object(xtream, "check_server_status", side_effect=lambda server: self.statuses[server["number"]]):
            ui.find_offline_servers()

        self.assertEqual(_DIRECTORY_ITEMS, [
            "[COLOR red][B]SERVIDORES OFF[/B][/COLOR]",
            "[COLOR red][B]1[/B][/COLOR]",
            "[COLOR red][B]2[/B][/COLOR]",
            "[COLOR red][B]4[/B][/COLOR]",
            "[COLOR green][B]SERVIDORES ON[/B][/COLOR]",
            "[COLOR green][B]3[/B][/COLOR]",
        ])

    def test_context_commands_use_kodi_navigation_and_playback_operations(self):
        navigate = ui._plugin_command("series_seasons", series_id="12")
        play = ui._plugin_command("play", "PlayMedia", url="https://media.test/movie/1.mp4")
        self.assertTrue(navigate.startswith("Container.Update("))
        self.assertIn("action=series_seasons", navigate)
        self.assertTrue(play.startswith("PlayMedia("))
        self.assertIn("action=play", play)

    def test_home_omits_update_and_settings_icons(self):
        with mock.patch.object(config, "get_active_credentials", return_value={"number": "3"}):
            ui.home()
        self.assertIn("TV AO VIVO", _DIRECTORY_ITEMS)
        self.assertIn("FILMES", _DIRECTORY_ITEMS)
        self.assertIn("SÉRIES", _DIRECTORY_ITEMS)
        self.assertFalse(any("ATUALIZAR" in label or "AJUSTES" in label for label in _DIRECTORY_ITEMS))

    def test_catalog_lists_are_split_into_sixty_item_pages(self):
        values = list(range(137))
        first, page, total = ui._page_window(values, 0)
        second, page_two, total_two = ui._page_window(values, 1)
        last, page_last, total_last = ui._page_window(values, 99)
        self.assertEqual((len(first), page, total), (60, 0, 137))
        self.assertEqual((second[0], second[-1], page_two, total_two), (60, 119, 1, 137))
        self.assertEqual((last, page_last, total_last), (values[120:], 2, 137))

    def test_catalog_sections_use_common_list_profile_without_forcing_skin_mode(self):
        with mock.patch.object(ui.xbmcplugin, "setContent") as set_content, \
                mock.patch.object(ui.xbmc, "executebuiltin") as builtin:
            for content in ("videos", "tvshows", "episodes", "movies"):
                ui.set_view(content, 500)
        self.assertEqual(set_content.call_args_list, [mock.call(ui.HANDLE, "movies")] * 4)
        builtin.assert_not_called()

    def test_playback_route_skips_directory_finalization(self):
        with mock.patch.object(addon_entry.xbmcplugin, "endOfDirectory", create=True) as end_directory:
            addon_entry._end_directory_if_needed("12", True)
            end_directory.assert_not_called()
            addon_entry._end_directory_if_needed("12", False)
            end_directory.assert_called_once_with(12)


if __name__ == "__main__":
    unittest.main()
