# -*- coding: utf-8 -*-
"""Interface Kodi do FILMOM, com catálogo visual e programação sob demanda."""

from __future__ import absolute_import, unicode_literals

import sys
import urllib.parse

import xbmc
import xbmcgui
import xbmcplugin

from resources.lib import config, player, xtream

HANDLE = int(sys.argv[1])
BASE_URL = sys.argv[0]
ADDON_PATH = config.ADDON.getAddonInfo("path")
MEDIA = ADDON_PATH + "/resources/media/"
FANART = ADDON_PATH + "/fanart.jpg"
DEFAULT_THUMB = MEDIA + "default_thumb.png"
LOGO = MEDIA + "logo.png"
PAGE_SIZE = 60


def media(name):
    return MEDIA + name


def build_url(action, **kwargs):
    params = {"action": action}
    params.update(kwargs)
    return BASE_URL + "?" + urllib.parse.urlencode(params)


def _plugin_command(action, operation="Container.Update", **kwargs):
    """Executa navegação Kodi para uma rota de plugin em menu de contexto."""
    return "%s(%s)" % (operation, build_url(action, **kwargs))


def set_view(content="videos", _legacy_view_mode=None):
    """Usa o perfil de catálogo que abre em lista na skin Kodi do usuário.

    Nesta instalação, ``movies`` abre em lista e ``tvshows``/``videos`` em grade.
    Sem forçar Container.SetViewMode, o usuário segue livre para trocar a view.
    """
    kodi_content = "videos" if content == "home" else "movies"
    xbmcplugin.setContent(HANDLE, kodi_content)


def _safe_info(label, plot="", mediatype="video", info=None):
    result = {"title": clean_label(label), "plot": plot or "Informações não enviadas pelo servidor.", "mediatype": mediatype}
    for key in ("year", "genre", "rating", "duration", "director", "cast", "tagline", "season", "episode", "mpaa"):
        value = (info or {}).get(key)
        if value in (None, "", [], {}):
            continue
        if key == "year":
            try:
                value = int(value)
            except (TypeError, ValueError):
                continue
        elif key == "rating":
            try:
                value = float(value)
            except (TypeError, ValueError):
                continue
        elif key == "duration":
            try:
                value = int(value)
            except (TypeError, ValueError):
                continue
        elif key == "cast" and isinstance(value, str):
            value = [name.strip() for name in value.split(",") if name.strip()]
        result[key] = value
    return result


def add_item(label, action=None, icon=None, fanart=None, plot="", folder=True, playable=False,
             poster=None, landscape=None, info=None, mediatype="video", context_items=None, **params):
    """Cria um item com arte e metadados para a view escolhida pela skin Kodi."""
    url = build_url(action, **params) if action else ""
    list_item = xbmcgui.ListItem(label=label)
    art = icon or DEFAULT_THUMB
    backdrop = fanart or FANART
    list_item.setArt({
        "icon": art,
        "thumb": art,
        "poster": poster or art,
        "landscape": landscape or art,
        "fanart": backdrop,
        "clearart": LOGO,
    })
    list_item.setInfo("video", _safe_info(label, plot, mediatype, info))
    if playable:
        list_item.setProperty("IsPlayable", "true")
        player.add_context_play_properties(list_item, params.get("url", ""))
    if context_items:
        try:
            list_item.addContextMenuItems(context_items)
        except (AttributeError, TypeError):
            pass
    xbmcplugin.addDirectoryItem(HANDLE, url, list_item, isFolder=folder)
    return list_item


def clean_label(label):
    text = label or ""
    for token in ("[COLOR gold]", "[COLOR red]", "[COLOR green]", "[B]", "[/B]", "[/COLOR]"):
        text = text.replace(token, "")
    return text


def active_server_number():
    credentials = config.get_active_credentials()
    return str(credentials.get("number") or "1")


def require_credentials():
    if config.has_credentials():
        return True
    xbmcgui.Dialog().notification("FILMOM", "Configure URL, usuário e senha em TROCA DE SERVIDOR.", xbmcgui.NOTIFICATION_WARNING, 5000)
    config.server_wizard()
    return config.has_credentials()


def _first_art(value, fallback):
    if isinstance(value, (list, tuple)):
        value = next((entry for entry in value if entry), None)
    return value or fallback


def _item_backdrop(item, fallback=None):
    return _first_art(item.get("backdrop_path") or item.get("backdrop") or item.get("backdrop_image"), fallback or FANART)


def _detail_sources(payload):
    """Retorna os blocos info/data conhecidos sem presumir um schema Xtream fixo."""
    if not isinstance(payload, dict):
        return []
    sources = []
    for key in ("info", "movie_data", "series_data", "data"):
        value = payload.get(key)
        if isinstance(value, dict):
            sources.append(value)
    sources.append(payload)
    return sources


def _first_value(sources, *keys):
    for source in sources:
        for key in keys:
            value = source.get(key)
            if value not in (None, "", [], {}):
                return value
    return None


def _catalog_info(sources):
    info = {}
    aliases = {
        "year": ("year", "releasedate", "release_date"),
        "genre": ("genre",),
        "rating": ("rating", "rating_5based"),
        "duration": ("duration_secs", "duration"),
        "director": ("director",),
        "cast": ("cast", "actors"),
        "tagline": ("tagline",),
        "mpaa": ("mpaa", "certificate"),
    }
    for target, keys in aliases.items():
        value = _first_value(sources, *keys)
        if value is not None:
            info[target] = value
    return info


def _page_window(items, page=0):
    """Limita o número de cartões renderizados para abrir listas grandes rápido."""
    all_items = list(items or [])
    total = len(all_items)
    try:
        page = max(0, int(page))
    except (TypeError, ValueError):
        page = 0
    page_count = (total + PAGE_SIZE - 1) // PAGE_SIZE
    if page_count:
        page = min(page, page_count - 1)
    else:
        page = 0
    start = page * PAGE_SIZE
    return all_items[start:start + PAGE_SIZE], page, total


def _add_page_links(action, page, total, icon, category_id=""):
    page_count = (total + PAGE_SIZE - 1) // PAGE_SIZE
    route = {"category_id": category_id} if category_id else {}
    if page > 0:
        add_item("PÁGINA ANTERIOR", action, icon, plot="Voltar aos itens anteriores do catálogo.",
                 page=page - 1, **route)
    if page + 1 < page_count:
        first = page * PAGE_SIZE + 1
        last = min((page + 1) * PAGE_SIZE, total)
        add_item("PRÓXIMA PÁGINA  (%d–%d de %d)" % (first, last, total), action, icon,
                 plot="Abrir o próximo grupo de itens do catálogo.", page=page + 1, **route)


def home():
    active_server = active_server_number()
    add_item("FILMOM", icon=LOGO, fanart=FANART, plot="Seu cinema e sua TV em um só lugar. Escolha uma área para começar.", folder=False)
    add_item("[COLOR gold][B]TROCAR SERVIDOR[/B][/COLOR]  •  ATIVO: %s" % active_server,
             "servers", media("icon_server.png"), plot="Selecione outro servidor cadastrado. O servidor ativo aparece nesta tela.")
    add_item("TV AO VIVO", "live_categories", media("hero_live.jpg"), FANART,
             "Canais ao vivo organizados por categoria. Consulte a programação EPG de cada canal quando disponível.",
             landscape=media("hero_live.jpg"))
    add_item("FILMES", "vod_categories", media("hero_movies.jpg"), FANART,
             "Explore os filmes do servidor com capas, sinopses e informações adicionais quando fornecidas.",
             landscape=media("hero_movies.jpg"))
    add_item("SÉRIES", "series_categories", media("hero_series.jpg"), FANART,
             "Encontre séries, temporadas e episódios com capas e sinopses quando fornecidas.",
             landscape=media("hero_series.jpg"))
    add_item("GUIA EPG", "epg_categories", media("icon_live.png"), plot="Abra a programação por canal; o guia consulta o servidor apenas quando você escolhe um canal.")
    add_item("FAVORITOS", "favorites", media("icon_movies.png"), plot="Abrir os favoritos do Kodi.")
    add_item("BUSCAR", "search", media("icon_search.png"), plot="Pesquise em TV ao vivo, filmes e séries.")
    add_item("BUSCAR SERVIDORES OFFLINE", "offline_servers", media("icon_server.png"), plot="Verificar quais servidores habilitados estão indisponíveis.")
    set_view("home", 500)


def server_menu():
    config.select_server_dialog()
    home()


def find_offline_servers():
    # Atualiza a lista remota antes da varredura; em caso de falha, a configuração
    # preserva os servidores válidos já instalados localmente.
    config.refresh_servers_from_source(use_cache=False)
    data = config.load_config()
    servers = [server for server in config.get_servers(data) if config.server_has_credentials(server)]
    if not servers:
        xbmcgui.Dialog().ok("FILMOM", "Nenhum servidor habilitado com credenciais completas foi encontrado.")
        return

    progress = xbmcgui.DialogProgress()
    progress.create("FILMOM", "Verificando %d servidores..." % len(servers))
    results = []
    cancelled = False
    try:
        for index, server in enumerate(servers, start=1):
            name = server.get("name") or "Servidor %s" % (server.get("number") or "?")
            progress.update(int(index * 100 / len(servers)), "Verificando %s..." % name)
            if progress.iscanceled():
                cancelled = True
                break
            status = xtream.check_server_status(server)
            results.append((server, status))
    finally:
        progress.close()

    if not results:
        xbmcgui.Dialog().notification("FILMOM", "Verificação cancelada.", xbmcgui.NOTIFICATION_INFO, 3000)
        return

    offline = [server for server, status in results if status != "online"]
    online = [(server, status) for server, status in results if status == "online"]
    add_item("[COLOR red][B]SERVIDORES OFF[/B][/COLOR]", icon=media("icon_server.png"), plot="Lista dos números de servidores cuja API Xtream está indisponível.", folder=False)
    if offline:
        for server in offline:
            number = str(server.get("number") or config._server_number(server.get("name") or "1"))
            add_item("[COLOR red][B]%s[/B][/COLOR]" % number, icon=media("icon_server.png"), plot="Servidor %s: API Xtream indisponível." % number, folder=False)
    else:
        add_item("Nenhum", icon=media("icon_server.png"), plot="Nenhum servidor offline foi encontrado nesta verificação.", folder=False)
    add_item("[COLOR green][B]SERVIDORES ON[/B][/COLOR]", icon=media("icon_server.png"), plot="Lista dos números de servidores online ou que respondem pela rede.", folder=False)
    if online:
        for server, _status in online:
            number = str(server.get("number") or config._server_number(server.get("name") or "1"))
            plot = "Servidor %s autenticado e disponível." % number
            add_item("[COLOR green][B]%s[/B][/COLOR]" % number, icon=media("icon_server.png"), plot=plot, folder=False)
    else:
        add_item("Nenhum", icon=media("icon_server.png"), plot="Nenhum servidor online foi confirmado nesta verificação.", folder=False)
    if cancelled:
        xbmcgui.Dialog().notification("FILMOM", "Verificação parcial dos servidores.", xbmcgui.NOTIFICATION_WARNING, 3000)
    set_view("videos", 55)


def player_menu():
    config.select_player_dialog()
    home()


def live_categories(epg=False):
    if not require_credentials():
        return
    categories = xtream.visible_items(xtream.live_categories())
    if epg:
        add_item("[COLOR gold]TODOS OS CANAIS — GUIA EPG[/COLOR]", "epg_channels", media("icon_live.png"),
                 plot="Selecione um canal para consultar a programação enviada pelo servidor.")
    else:
        add_item("[COLOR gold]TODOS OS CANAIS[/COLOR]", "live_list", media("icon_live.png"),
                 plot="Todos os canais ao vivo disponíveis no servidor ativo.")
    for cat in categories:
        name = cat.get("category_name", "Categoria")
        cat_id = cat.get("category_id", "")
        action = "epg_channels" if epg else "live_list"
        add_item(name, action, media("icon_live.png"), plot=("Categoria de programação: %s." if epg else "Categoria de TV ao vivo: %s.") % name,
                 category_id=cat_id)
    set_view("tvshows", 55)


def epg_categories():
    live_categories(epg=True)


def _channel_context(name, stream_id):
    return [("Ver programação EPG", _plugin_command("epg_channel", stream_id=stream_id, title=name))]


def live_list(category_id="", page=0):
    if not require_credentials():
        return
    items, page, total = _page_window(xtream.visible_items(xtream.live_streams(category_id or None)), page)
    for item in items:
        name = item.get("name", "Canal")
        stream_id = item.get("stream_id")
        thumb = item.get("stream_icon") or media("icon_live.png")
        program = item.get("current_program") or item.get("epg_title") or item.get("now_playing")
        base_plot = xtream.content_plot(item, "Canal ao vivo: %s." % name)
        plot = ("Agora: %s\n\n%s" % (program, base_plot)) if program else base_plot
        url = xtream.live_play_url(stream_id, "ts")
        fallback_url = xtream.live_play_url(stream_id, "m3u8")
        add_item(name, "play", thumb, FANART, plot, folder=False, playable=True,
                 context_items=_channel_context(name, stream_id),
                 url=url, title=name, thumb=thumb, plot_text=plot, fallback_url=fallback_url)
    _add_page_links("live_list", page, total, media("icon_live.png"), category_id)
    set_view("videos", 500)


def epg_channels(category_id="", page=0):
    if not require_credentials():
        return
    streams, page, total = _page_window(xtream.visible_items(xtream.live_streams(category_id or None)), page)
    for item in streams:
        name = item.get("name", "Canal")
        stream_id = item.get("stream_id")
        thumb = item.get("stream_icon") or media("icon_live.png")
        program = item.get("current_program") or item.get("epg_title") or item.get("now_playing")
        plot = xtream.content_plot(item, "Selecione este canal para consultar agora e os próximos programas quando o EPG estiver disponível.")
        if program:
            plot = "Agora: %s\n\n%s" % (program, plot)
        add_item(name, "epg_channel", thumb, _item_backdrop(item), plot, stream_id=stream_id, title=name,
                 thumb=thumb, plot_text=plot, info={"genre": item.get("category_name")})
    if not streams:
        add_item("Nenhum canal encontrado", icon=media("icon_live.png"), plot="O servidor não retornou canais para esta lista.", folder=False)
    _add_page_links("epg_channels", page, total, media("icon_live.png"), category_id)
    set_view("tvshows", 500)


def epg_channel(stream_id="", title="Canal", thumb=""):
    if not require_credentials():
        return
    channel_thumb = thumb or media("icon_live.png")
    if stream_id:
        live_url = xtream.live_play_url(stream_id, "ts")
        fallback_url = xtream.live_play_url(stream_id, "m3u8")
        add_item("[COLOR gold][B]ASSISTIR: %s[/B][/COLOR]" % title, "play", channel_thumb, FANART,
                 "Reproduzir este canal ao vivo.", folder=False, playable=True,
                 url=live_url, title=title, thumb=channel_thumb,
                 plot_text="Canal ao vivo: %s" % title, fallback_url=fallback_url)
    events = xtream.epg_events(stream_id, limit=8) if stream_id else []
    if not events:
        add_item("Programação indisponível", icon=channel_thumb, plot="O servidor não forneceu dados EPG para este canal.", folder=False)
        set_view("episodes", 55)
        return
    add_item("Programação de %s" % title, icon=channel_thumb, fanart=FANART,
             plot="Programação fornecida pelo servidor Xtream.", folder=False)
    for event in events:
        name = event.get("title") or event.get("name") or "Programa"
        start = event.get("start") or event.get("start_time") or event.get("start_timestamp")
        end = event.get("end") or event.get("stop") or event.get("end_timestamp")
        if start and end:
            label = "%s  |  %s–%s" % (start, end, name)
        elif start:
            label = "%s  |  %s" % (start, name)
        else:
            label = name
        description = event.get("description") or event.get("plot") or "Descrição não informada pelo servidor."
        add_item(label, icon=channel_thumb, plot=str(description), folder=False,
                 info={"genre": event.get("category")})
    set_view("episodes", 55)


def vod_categories():
    if not require_credentials():
        return
    categories = xtream.visible_items(xtream.vod_categories())
    add_item("[COLOR gold]TODOS OS FILMES[/COLOR]", "vod_list", media("hero_movies.jpg"),
             plot="Todos os filmes disponíveis no servidor ativo.", landscape=media("hero_movies.jpg"))
    for cat in categories:
        name = cat.get("category_name", "Categoria")
        add_item(name, "vod_list", media("icon_movies.png"), plot="Categoria de filmes: %s." % name,
                 category_id=cat.get("category_id", ""))
    set_view("movies", 55)


def vod_list(category_id="", page=0):
    if not require_credentials():
        return
    items, page, total = _page_window(xtream.visible_items(xtream.vod_streams(category_id or None)), page)
    for item in items:
        name = item.get("name", "Filme")
        stream_id = item.get("stream_id")
        extension = item.get("container_extension") or "mp4"
        poster = item.get("stream_icon") or item.get("cover") or DEFAULT_THUMB
        fanart = _item_backdrop(item)
        plot = xtream.content_plot(item, "Selecione para abrir a ficha do filme. A sinopse completa pode estar disponível nos detalhes enviados pelo servidor.")
        info = _catalog_info([item])
        play_url = xtream.movie_play_url(stream_id, extension)
        contexts = [("Reproduzir agora", _plugin_command("play", "PlayMedia", url=play_url, title=name, thumb=poster, plot_text=plot))]
        add_item(name, "vod_details", poster, fanart, plot, poster=poster, landscape=fanart,
                 info=info, context_items=contexts, vod_id=stream_id, title=name, thumb=poster,
                 plot_text=plot, extension=extension)
    _add_page_links("vod_list", page, total, media("icon_movies.png"), category_id)
    set_view("movies", 500)


def vod_details(vod_id="", title="Filme", thumb="", plot="", extension="mp4"):
    if not require_credentials():
        return
    payload = xtream.vod_info(vod_id) if vod_id else {}
    sources = _detail_sources(payload)
    poster = _first_value(sources, "movie_image", "cover", "stream_icon") or thumb or DEFAULT_THUMB
    fanart = _item_backdrop({"backdrop_path": _first_value(sources, "backdrop_path", "backdrop", "backdrop_image")}, FANART)
    full_plot = _first_value(sources, "plot", "description", "overview") or xtream.content_plot({"plot": plot}, "Sinopse não enviada pelo servidor.")
    display_title = _first_value(sources, "name", "title") or title
    info = _catalog_info(sources)
    add_item(display_title, icon=poster, poster=poster, landscape=fanart, fanart=fanart,
             plot=str(full_plot), folder=False, info=info)
    url = xtream.movie_play_url(vod_id, extension) if vod_id else ""
    add_item("[COLOR gold][B]REPRODUZIR FILME[/B][/COLOR]", "play", poster, fanart, str(full_plot),
             folder=False, playable=True, url=url, title=display_title, thumb=poster, plot_text=str(full_plot))
    set_view("movies", 55)


def series_categories():
    if not require_credentials():
        return
    categories = xtream.visible_items(xtream.series_categories())
    add_item("[COLOR gold]TODAS AS SÉRIES[/COLOR]", "series_list", media("hero_series.jpg"),
             plot="Todas as séries disponíveis no servidor ativo.", landscape=media("hero_series.jpg"))
    for cat in categories:
        name = cat.get("category_name", "Categoria")
        add_item(name, "series_list", media("icon_series.png"), plot="Categoria de séries: %s." % name,
                 category_id=cat.get("category_id", ""))
    set_view("tvshows", 55)


def series_list(category_id="", page=0):
    if not require_credentials():
        return
    items, page, total = _page_window(xtream.visible_items(xtream.series_list(category_id or None)), page)
    for item in items:
        name = item.get("name", "Série")
        series_id = item.get("series_id")
        poster = item.get("cover") or DEFAULT_THUMB
        fanart = _item_backdrop(item)
        plot = xtream.content_plot(item, "Selecione para abrir a ficha da série. A sinopse completa pode estar disponível nos detalhes do servidor.")
        contexts = [("Ver temporadas", _plugin_command("series_seasons", series_id=series_id, title=name, thumb=poster, plot_text=plot))]
        add_item(name, "series_details", poster, fanart, plot, poster=poster, landscape=fanart,
                 info=_catalog_info([item]), context_items=contexts,
                 series_id=series_id, title=name, thumb=poster, plot_text=plot)
    _add_page_links("series_list", page, total, media("icon_series.png"), category_id)
    set_view("tvshows", 500)


def series_details(series_id="", title="Série", thumb="", plot=""):
    if not require_credentials():
        return
    payload = xtream.series_info(series_id) if series_id else {}
    sources = _detail_sources(payload)
    show_info = payload.get("info", {}) if isinstance(payload, dict) else {}
    poster = _first_value(sources, "cover", "movie_image", "stream_icon") or thumb or DEFAULT_THUMB
    fanart = _item_backdrop({"backdrop_path": _first_value(sources, "backdrop_path", "backdrop", "backdrop_image")}, FANART)
    full_plot = _first_value(sources, "plot", "description", "overview") or xtream.content_plot({"plot": plot}, "Sinopse não enviada pelo servidor.")
    display_title = _first_value(sources, "name", "title") or title
    info = _catalog_info(sources)
    add_item(display_title, icon=poster, poster=poster, landscape=fanart, fanart=fanart,
             plot=str(full_plot), folder=False, info=info)
    add_item("[COLOR gold][B]VER TEMPORADAS E EPISÓDIOS[/B][/COLOR]", "series_seasons", poster, fanart,
             str(full_plot), series_id=series_id, title=display_title, thumb=poster, plot_text=str(full_plot))
    set_view("tvshows", 55)


def series_seasons(series_id="", title="", thumb="", plot=""):
    if not require_credentials():
        return
    info = xtream.series_info(series_id)
    episodes = info.get("episodes", {}) if isinstance(info, dict) else {}
    show_info = info.get("info", {}) if isinstance(info, dict) else {}
    show_plot = show_info.get("plot") or plot or "Sinopse da série não informada pelo servidor."
    show_thumb = show_info.get("cover") or show_info.get("movie_image") or thumb or DEFAULT_THUMB
    for season in sorted(episodes.keys(), key=lambda value: int(value) if str(value).isdigit() else 999):
        add_item("Temporada %s" % season, "series_episodes", show_thumb, _item_backdrop(show_info), show_plot,
                 poster=show_thumb, landscape=_item_backdrop(show_info), series_id=series_id, season=season,
                 title=title, thumb=show_thumb, plot_text=show_plot)
    set_view("seasons", 55)


def series_episodes(series_id="", season="", title="", thumb="", plot=""):
    if not require_credentials():
        return
    info = xtream.series_info(series_id)
    episodes = (info.get("episodes", {}) or {}).get(str(season), [])
    for episode in episodes:
        ep_title = episode.get("title") or episode.get("name") or "Episódio"
        stream_id = episode.get("id")
        extension = episode.get("container_extension") or "mp4"
        ep_info = episode.get("info") or {}
        ep_thumb = ep_info.get("movie_image") or thumb or DEFAULT_THUMB
        ep_plot = ep_info.get("plot") or plot or "Episódio de %s. Sinopse não enviada pelo servidor." % title
        url = xtream.series_play_url(stream_id, extension)
        add_item(ep_title, "play", ep_thumb, _item_backdrop(ep_info), ep_plot, folder=False,
                 playable=True, poster=ep_thumb, landscape=_item_backdrop(ep_info), info=_catalog_info([ep_info]),
                 url=url, title=ep_title, thumb=ep_thumb, plot_text=ep_plot)
    set_view("episodes", 500)


def search():
    if not require_credentials():
        return
    term = xbmcgui.Dialog().input("FILMOM - BUSCA")
    if not term:
        return
    for kind, item in xtream.search_all(term):
        name = item.get("name", "Resultado")
        if kind == "live":
            url = xtream.live_play_url(item.get("stream_id"), "ts")
            fallback_url = xtream.live_play_url(item.get("stream_id"), "m3u8")
            thumb = item.get("stream_icon") or media("icon_live.png")
            plot = xtream.content_plot(item, "Canal ao vivo encontrado na busca.")
            add_item("[TV] %s" % name, "play", thumb, FANART, plot, folder=False, playable=True,
                     context_items=_channel_context(name, item.get("stream_id")),
                     url=url, title=name, thumb=thumb, plot_text=plot, fallback_url=fallback_url)
        elif kind == "movie":
            thumb = item.get("stream_icon") or item.get("cover") or DEFAULT_THUMB
            plot = xtream.content_plot(item, "Filme encontrado na busca.")
            add_item("[FILME] %s" % name, "vod_details", thumb, _item_backdrop(item), plot,
                     poster=thumb, landscape=_item_backdrop(item), vod_id=item.get("stream_id"),
                     title=name, thumb=thumb, plot_text=plot,
                     extension=item.get("container_extension") or "mp4")
        else:
            thumb = item.get("cover") or DEFAULT_THUMB
            plot = xtream.content_plot(item, "Série encontrada na busca.")
            add_item("[SÉRIE] %s" % name, "series_details", thumb, _item_backdrop(item), plot,
                     poster=thumb, landscape=_item_backdrop(item), series_id=item.get("series_id"),
                     title=name, thumb=thumb, plot_text=plot)
    set_view("videos", 500)


def show_favorites():
    xbmc.executebuiltin("ActivateWindow(Favourites)")


def open_settings():
    config.ADDON.openSettings()


def check_update():
    from resources.lib import updater
    updater.check_interactive(force=True)
    home()


def play(url="", title="FILMOM", thumb="", plot="", fallback_url=""):
    player.resolve(url, title, thumb, FANART, plot, fallback_url=fallback_url)
