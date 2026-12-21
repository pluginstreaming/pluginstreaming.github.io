# -*- coding: utf-8 -*-
"""Entrada do plugin.video.nexora; fonte única Python 2.7 e Python 3."""
from __future__ import absolute_import, unicode_literals

import sys
import traceback

import xbmc
import xbmcgui
import xbmcplugin

from resources.lib import ui


def _handle():
    try:
        return int(sys.argv[1])
    except Exception:
        return -1


def main():
    handle = _handle()
    playback = False
    try:
        playback = ui.run(handle)
    except Exception as exc:
        try:
            xbmc.log("[NEXORA] Erro ao abrir o addon (%s)" % type(exc).__name__, xbmc.LOGERROR)
            xbmc.log(traceback.format_exc(), xbmc.LOGDEBUG)
        except Exception:
            pass
        try:
            xbmcgui.Dialog().ok("NEXORA", "Não foi possível abrir a interface. Confira a instalação e o log do Kodi.")
        except Exception:
            pass
    finally:
        # O WindowXML substitui a listagem padrão, mas o ponto de entrada do
        # plugin precisa finalizar o handle ao retornar para o Kodi.
        if handle >= 0:
            try:
                xbmcplugin.endOfDirectory(handle, succeeded=True, updateListing=False, cacheToDisc=False)
            except TypeError:
                try:
                    xbmcplugin.endOfDirectory(handle, True, False, False)
                except Exception:
                    pass
            except Exception:
                pass
    return playback


if __name__ == "__main__":
    main()
