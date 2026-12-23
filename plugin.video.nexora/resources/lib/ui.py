# -*- coding: utf-8 -*-
"""Interface orbital NEXORA para o plugin de vídeo do Kodi."""
from __future__ import absolute_import, unicode_literals

import os
import sys
import time
import unicodedata

import xbmc
import xbmcaddon
import xbmcgui
import xbmcplugin

from resources.lib import api, storage, xtream
from resources.lib.compat import to_unicode

ADDON_ID = "plugin.video.nexora"
ADDON = xbmcaddon.Addon(ADDON_ID)
PAGE_SIZE = 60


def _addon_path():
    path = ADDON.getAddonInfo("path")
    try:
        import xbmcvfs
        return xbmcvfs.translatePath(path)
    except Exception:
        try:
            return xbmc.translatePath(path)
        except Exception:
            return path


def _dialog():
    return xbmcgui.Dialog()


def _notify(message, heading="NEXORA", icon=xbmcgui.NOTIFICATION_INFO):
    try:
        _dialog().notification(heading, to_unicode(message), icon, 4500)
    except Exception:
        pass


def _error(exc):
    if isinstance(exc, api.NexoraAPIError):
        text = exc.message
    elif isinstance(exc, xtream.XtreamError):
        text = to_unicode(exc)
    else:
        text = "Não foi possível concluir. Confira a conexão e tente novamente."
        try:
            xbmc.log("[NEXORA] Falha interna (%s)" % type(exc).__name__, xbmc.LOGERROR)
        except Exception:
            pass
    _dialog().ok("NEXORA", text)


def _text_input(label, hidden=False, default=""):
    try:
        options = {"type": xbmcgui.INPUT_ALPHANUM}
        if hidden:
            options["option"] = xbmcgui.ALPHANUM_HIDE_INPUT
        return _dialog().input(to_unicode(label), defaultt=to_unicode(default), **options)
    except Exception:
        return ""


def _input_cancelled(value):
    return value is None or value == ""


def _make_row(label, action, payload=None, art="", plot="", info=None):
    return {"label": to_unicode(label), "action": action, "payload": payload or {},
            "art": to_unicode(art or ""), "plot": to_unicode(plot or ""), "info": info or {}}


class NexoraWindow(xbmcgui.WindowXMLDialog):
    def _initialize(self, handle):
        # Keep Kodi's native constructor and initializer untouched across runtimes.
        self.handle = int(handle)
        self.state = storage.load_state()
        # Persist an allow-listed state immediately, purging legacy local IPTV secrets/caches.
        storage.save_state(self.state)
        self.history = []
        self.server_list = []
        self.server_list_at = 0
        self.rows = []
        self.title = "NEXORA"
        self.details = ""
        self.current_art = ""
        self.current_context = {}
        self.playback_resolved = False
        self.closed_by_user = False
        self._show_home(push=False)

    def onInit(self):
        self._render()

    def _render(self):
        try:
            self.getControl(1003).setLabel(self.title)
            self.getControl(1004).setLabel(self.current_context.get("title", ""))
            self.getControl(1009).setText(self.details or "")
            self.getControl(1005).setImage(self.current_art or "")
            self.getControl(1007).setImage(os.path.join(_addon_path(), "icon.png"))
            self.setProperty("Nexora.Art", self.current_art or "")
            control = self.getControl(1000)
            control.reset()
            for row in self.rows:
                item = xbmcgui.ListItem(label=to_unicode(row.get("label", "")))
                art = row.get("art") or ""
                if art:
                    try:
                        item.setArt({"thumb": art, "icon": art, "poster": art, "fanart": art})
                    except Exception:
                        item.setThumbnailImage(art)
                metadata = dict(row.get("info") or {})
                if row.get("plot") and "plot" not in metadata:
                    metadata["plot"] = row["plot"]
                if metadata:
                    try:
                        item.setInfo("video", metadata)
                    except Exception:
                        pass
                control.addItem(item)
            if self.rows:
                try:
                    control.selectItem(0)
                except Exception:
                    pass
        except Exception as exc:
            try:
                xbmc.log("[NEXORA] Falha ao renderizar interface (%s)" % type(exc).__name__, xbmc.LOGERROR)
            except Exception:
                pass

    def _enter(self, title, rows, details="", art="", context=None, push=True):
        if push:
            self.history.append((self.title, self.rows, self.details, self.current_art, self.current_context))
        self.title = to_unicode(title)
        self.rows = list(rows or [])
        for row in self.rows:
            if isinstance(row.get("payload"), dict):
                row["payload"].setdefault("nexora_client", storage.get_session_code(self.state))
        self.details = to_unicode(details or "")
        self.current_art = to_unicode(art or "")
        self.current_context = context or {}
        try:
            self._render()
        except Exception:
            pass

    def _back(self):
        if self.history:
            self.title, self.rows, self.details, self.current_art, self.current_context = self.history.pop()
            self._render()
        else:
            self.close()

    def onAction(self, action):
        action_id = action.getId()
        if action_id in (getattr(xbmcgui, "ACTION_NAV_BACK", 92), getattr(xbmcgui, "ACTION_PREVIOUS_MENU", 10)):
            self._back()

    def onClick(self, control_id):
        if int(control_id) != 1000:
            return
        try:
            row = self.rows[self.getControl(1000).getSelectedPosition()]
        except Exception:
            return
        try:
            self._activate(row)
        except Exception as exc:
            _error(exc)

    def _api(self):
        base = api.API_DEFAULT_BASE
        try:
            base = ADDON.getSetting("api_base") or base
        except Exception:
            pass
        if not base:
            raise api.NexoraAPIError("NOT_PUBLISHED", "O endereço HTTPS permanente da API NEXORA ainda está sendo preparado. Este pacote de desenvolvimento não pode autenticar usuários.")
        return api.NEXORAClient(base)

    def _login(self):
        """Activate only with the NEXORA password; no pairing code is collected."""
        password = _text_input("Senha NEXORA", hidden=True)
        if _input_cancelled(password):
            return False
        result = self._api().activate(password)
        self.history = []
        storage.put_session(self.state, result["access_token"], result["expires_in"],
                            result["refresh_token"], result["refresh_expires_in"], code=result.get("code"))
        self.server_list = []
        self.server_list_at = 0
        self.state.pop("server_metadata", None)
        storage.save_state(self.state)
        servers = self._load_servers(force=True, allow_login=False)
        if servers is None:
            _notify("Acesso validado. Não foi possível carregar os servidores agora.", icon=xbmcgui.NOTIFICATION_WARNING)
        else:
            _notify("Acesso NEXORA confirmado.")
        return True

    def _clear_authorization(self):
        storage.clear_session(self.state)
        self.server_list = []
        self.server_list_at = 0
        self.state.pop("server_metadata", None)
        self.state.pop("active_server", None)
        self.history = []
        storage.save_state(self.state)

    def _refresh_session(self):
        refresh = storage.get_refresh_token(self.state)
        if not refresh:
            return None
        try:
            result = self._api().refresh(refresh)
        except api.NexoraAPIError as exc:
            if exc.status == 401 or exc.code == "UNAUTHORIZED":
                self._clear_authorization()
                return None
            # In particular, 503/network failures never discard tokens or ask for a password.
            raise
        current_code = storage.get_session_code(self.state)
        if current_code and current_code != result.get("code"):
            self._clear_authorization()
            return None
        storage.put_session(self.state, result["access_token"], result["expires_in"],
                            result["refresh_token"], result["refresh_expires_in"], code=result.get("code"))
        storage.save_state(self.state)
        return result["access_token"]

    def _ensure_session(self):
        token = storage.get_cached_session(self.state)
        if token:
            return token
        refresh = storage.get_refresh_token(self.state)
        if refresh:
            token = self._refresh_session()
            if token:
                return token
            # A revoked/expired refresh token is cleared above. Do not chain prompts/retries.
            return None
        # Legacy 15-minute sessions without a refresh token need one explicit password activation.
        if not self._login():
            return None
        return storage.get_cached_session(self.state)

    def _load_servers(self, force=False, allow_login=True):
        token = storage.get_cached_session(self.state)
        if not token and allow_login:
            token = self._ensure_session()
        if not token:
            return None
        if not force and isinstance(self.server_list, list) and self.server_list and time.time() - self.server_list_at < 45:
            return self.server_list
        try:
            result = self._api().servers(token)
        except api.NexoraAPIError as exc:
            if exc.status == 401 or exc.code == "UNAUTHORIZED":
                # One silent refresh/retry only; no repeated password prompts on a blocked request.
                renewed = self._refresh_session()
                if not renewed:
                    self._clear_authorization()
                    return None
                try:
                    result = self._api().servers(renewed)
                except api.NexoraAPIError as retry_exc:
                    if retry_exc.status == 401:
                        self._clear_authorization()
                        return None
                    raise
            else:
                raise
        servers = result.get("servers", [])
        if not isinstance(servers, list):
            servers = []
        self.server_list = servers
        self.server_list_at = time.time()
        metadata = []
        for server in servers:
            if isinstance(server, dict):
                metadata.append({key: server.get(key) for key in ("id", "name", "api_type", "base_url", "epg_path") if server.get(key) is not None})
        self.state["server_metadata"] = metadata
        storage.save_state(self.state)
        return servers

    @staticmethod
    def _server_credentials(server):
        credentials = server.get("credentials") if isinstance(server, dict) else None
        if not isinstance(credentials, dict):
            return None
        username, password = credentials.get("username"), credentials.get("password")
        if not username or not password:
            return None
        return {"username": to_unicode(username), "password": to_unicode(password)}

    def _need_credentials(self, server):
        credentials = self._server_credentials(server)
        if not credentials:
            _dialog().ok("NEXORA", "A conta compartilhada não está configurada para este servidor. Fale com o administrador.")
        return credentials

    def _need_server(self):
        server = self._active_server()
        if not server:
            if storage.get_cached_session(self.state):
                _dialog().ok("NEXORA", "Sua lista de servidores está vazia ou indisponível. Peça ao administrador para verificar a configuração.")
            return None, None
        credentials = self._need_credentials(server)
        if not credentials:
            return None, None
        return server, credentials

    def _active_server(self, allow_login=True):
        servers = self._load_servers(allow_login=allow_login)
        if not servers:
            return None
        chosen = self.state.get("active_server")
        for server in servers:
            if server.get("id") == chosen:
                return server
        self.state["active_server"] = servers[0].get("id")
        storage.save_state(self.state)
        return servers[0]

    def _show_home(self, push=True):
        servers = self.server_list or self.state.get("server_metadata", [])
        active_id = self.state.get("active_server")
        active = next((s for s in servers if s.get("id") == active_id), servers[0] if servers else None)
        active_name = active.get("name", "Servidor 1") if active else "Aguardando API"
        rows = [
            _make_row("ENTRAR / TROCAR ACESSO NEXORA", "login"),
            _make_row("TV AO VIVO  ·  EPG", "browse", {"kind": "live"}),
            _make_row("FILMES", "browse", {"kind": "movie"}),
            _make_row("SÉRIES", "browse", {"kind": "series"}),
            _make_row("BUSCA DE FILMES E SÉRIES", "search"),
            _make_row("FAVORITOS", "favorites"),
            _make_row("ESCOLHER SERVIDOR  ·  ATIVO: %s" % active_name, "server_menu"),
        ]
        notice = "Acesso NEXORA conectado." if storage.get_cached_session(self.state) else "Entre com sua senha NEXORA para acessar os catálogos."
        if not storage.get_cached_session(self.state) and storage.get_refresh_token(self.state):
            notice = "Acesso NEXORA salvo. A sessão será renovada automaticamente ao acessar os catálogos."
        if not api.API_DEFAULT_BASE:
            notice = "VERSÃO DE DESENVOLVIMENTO: aguardando o domínio HTTPS permanente da API antes de liberar login e catálogo."
        self._enter("INÍCIO  ·  NEXORA", rows, notice, push=push)

    def _activate(self, row):
        action, payload = row.get("action"), row.get("payload", {})
        if action == "home":
            self._show_home()
        elif action == "back":
            self._back()
        elif action == "login":
            if self._login():
                self._show_home(push=False)
        elif action == "browse":
            self._browse(payload.get("kind"))
        elif action == "search":
            self._search()
        elif action == "category":
            self._open_category(payload)
        elif action == "page_next":
            self._show_stream_page(payload["kind"], payload["server"], payload["credentials"], payload["items"], payload["page"] + 1)
        elif action == "page_prev":
            self._show_stream_page(payload["kind"], payload["server"], payload["credentials"], payload["items"], max(0, payload["page"] - 1))
        elif action == "search_page":
            self._show_search_page(payload["server"], payload["credentials"], payload["items"], payload["page"], payload.get("query", ""))
        elif action == "item":
            self._open_item(payload)
        elif action == "play":
            self._play(payload)
        elif action == "epg":
            self._show_epg(payload)
        elif action == "series":
            self._show_series(payload)
        elif action == "favorite_toggle":
            self._toggle_favorite(payload)
        elif action == "favorites":
            self._show_favorites()
        elif action == "favorite_open":
            self._open_favorite(payload)
        elif action == "server_menu":
            self._show_servers()
        elif action == "server_select":
            self.state["active_server"] = payload.get("server", {}).get("id")
            storage.save_state(self.state)
            self._show_home(push=False)
            _notify("Servidor ativo: %s" % payload.get("server", {}).get("name", "NEXORA"))
        elif action == "message":
            _dialog().ok("NEXORA", payload.get("text", ""))

    @staticmethod
    def _search_key(value):
        value = to_unicode(value or "")
        try:
            value = value.casefold()
        except AttributeError:
            value = value.lower()
        normalized = unicodedata.normalize("NFD", value)
        return "".join(ch for ch in normalized if unicodedata.category(ch) != "Mn")

    def _search(self, query=None):
        if query is None:
            query = _text_input("Buscar filmes e séries")
        # A cancelled/blank query must not make any catalog calls.
        if _input_cancelled(query):
            return
        needle = self._search_key(query).strip()
        if not needle:
            return
        server, credentials = self._need_server()
        if not server:
            return
        matches = []
        for kind in ("movie", "series"):
            for item in xtream.streams(server, credentials, kind):
                if not isinstance(item, dict):
                    continue
                searchable = " ".join(to_unicode(item.get(key) or "") for key in ("name", "title", "o_name"))
                if needle not in self._search_key(searchable):
                    continue
                tagged = dict(item)
                tagged["_nexora_kind"] = kind
                matches.append(tagged)
        if not matches:
            _dialog().ok("NEXORA", "Nenhum filme ou série corresponde à busca.")
            return
        self._show_search_page(server, credentials, matches, 0, to_unicode(query).strip())

    def _show_search_page(self, server, credentials, items, page, query):
        page = max(0, int(page or 0))
        start = page * PAGE_SIZE
        current = items[start:start + PAGE_SIZE]
        rows = []
        for item in current:
            kind = item.get("_nexora_kind")
            item_id = item.get("series_id") if kind == "series" else item.get("stream_id") or item.get("vod_id")
            if item_id is None:
                continue
            name = to_unicode(item.get("name") or "Sem título")
            art = to_unicode(item.get("stream_icon") or item.get("cover") or item.get("movie_image") or item.get("cover_big") or "")
            plot = to_unicode(item.get("plot") or item.get("description") or "")
            ext = to_unicode(item.get("container_extension") or "mp4")
            payload = {"kind": kind, "server": server, "credentials": credentials, "item": item,
                       "item_id": to_unicode(item_id), "title": name, "art": art, "plot": plot,
                       "extension": ext}
            rows.append(_make_row(("[FILME] " if kind == "movie" else "[SÉRIE] ") + name,
                                  "item", payload, art, plot,
                                  {"title": name, "plot": plot, "mediatype": "video"}))
        if page > 0:
            rows.insert(0, _make_row("◀ Página anterior", "search_page", {"server": server, "credentials": credentials,
                "items": items, "page": page - 1, "query": query}))
        if start + PAGE_SIZE < len(items):
            rows.append(_make_row("Próxima página  ▶", "search_page", {"server": server, "credentials": credentials,
                "items": items, "page": page + 1, "query": query}))
        pages = max(1, (len(items) + PAGE_SIZE - 1) // PAGE_SIZE)
        self._enter("BUSCA  ·  %s / %s" % (page + 1, pages), rows,
                    "%s resultado(s) para ‘%s’ · páginas de até %s" % (len(items), query, PAGE_SIZE),
                    context={"title": "Busca · " + query, "server": server.get("name", "NEXORA")})

    def _browse(self, kind):
        if kind not in ("live", "movie", "series"):
            return
        server, credentials = self._need_server()
        if not server:
            return
        data = xtream.categories(server, credentials, kind)
        rows = [_make_row("Todos os itens", "category", {"kind": kind, "category_id": "", "server": server, "credentials": credentials})]
        for category in data:
            if not isinstance(category, dict):
                continue
            category_id = category.get("category_id") or category.get("id")
            name = category.get("category_name") or category.get("name") or "Categoria"
            if category_id is not None:
                rows.append(_make_row(to_unicode(name), "category", {"kind": kind, "category_id": to_unicode(category_id), "server": server, "credentials": credentials}))
        self._enter({"live": "TV AO VIVO  ·  CATEGORIAS", "movie": "FILMES  ·  CATEGORIAS", "series": "SÉRIES  ·  CATEGORIAS"}[kind], rows,
                    "Servidor ativo: %s\nEscolha uma categoria ou Todos os itens." % server.get("name", "NEXORA"))

    def _open_category(self, payload):
        kind, server, credentials = payload["kind"], payload["server"], payload["credentials"]
        items = xtream.streams(server, credentials, kind, payload.get("category_id"))
        if not items:
            _dialog().ok("NEXORA", "O provedor não retornou itens para esta categoria.")
            return
        self._show_stream_page(kind, server, credentials, items, 0)

    def _show_stream_page(self, kind, server, credentials, items, page):
        page = max(0, int(page or 0))
        total = len(items)
        start = page * PAGE_SIZE
        current = items[start:start + PAGE_SIZE]
        labels = {"live": "CANAIS", "movie": "FILMES", "series": "SÉRIES"}
        epg_by_channel = {}
        if kind == "live" and any(xtream._epg_channel_id(item) for item in current if isinstance(item, dict)):
            try:
                epg_by_channel = xtream.current_epg_by_channel(server, credentials, timeout=8)
            except xtream.XtreamError:
                epg_by_channel = {}
        rows = []
        for item in current:
            if not isinstance(item, dict):
                continue
            item_id = item.get("stream_id") if kind in ("live", "movie") else item.get("series_id")
            name = item.get("name") or "Sem título"
            image = item.get("stream_icon") or item.get("cover") or item.get("movie_image") or item.get("cover_big") or ""
            plot = item.get("plot") or item.get("description") or ""
            ext = item.get("container_extension") or ("ts" if kind == "live" else "mp4")
            if item_id is None:
                continue
            epg_info = epg_by_channel.get(xtream._epg_channel_id(item), {}) if kind == "live" else {}
            epg_label = ""
            if epg_info:
                epg_clock = (epg_info.get("start", "") + "–" + epg_info.get("end", "")).strip("–")
                epg_label = "  ·  %s%s%s" % (epg_clock, "  ", epg_info.get("title", ""))
            data = {"kind": kind, "server": server, "credentials": credentials, "item": item,
                    "item_id": to_unicode(item_id), "title": to_unicode(name), "art": to_unicode(image),
                    "plot": to_unicode(plot), "extension": to_unicode(ext), "epg": epg_info}
            rows.append(_make_row(to_unicode(name) + epg_label, "item", data, image, plot, {"title": to_unicode(name), "plot": to_unicode(plot), "mediatype": "video"}))
        if page > 0:
            rows.insert(0, _make_row("◀ Página anterior", "page_prev", {"kind": kind, "server": server, "credentials": credentials, "items": items, "page": page}))
        if start + PAGE_SIZE < total:
            rows.append(_make_row("Próxima página  ▶", "page_next", {"kind": kind, "server": server, "credentials": credentials, "items": items, "page": page}))
        context = {"title": "%s  ·  %s / %s" % (labels[kind], page + 1, max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)),
                   "server": server.get("name", "NEXORA")}
        self._enter(context["title"], rows, "%s itens · página de até %s" % (total, PAGE_SIZE), context=context)

    def _open_item(self, payload):
        kind = payload.get("kind")
        if kind == "series":
            self._show_series(payload)
            return
        if kind == "movie":
            try:
                full = xtream.details(payload["server"], payload["credentials"], "movie", payload["item_id"])
                info = full.get("info", {}) if isinstance(full, dict) else {}
                if isinstance(info, dict):
                    payload["plot"] = info.get("plot") or info.get("description") or payload.get("plot", "")
                    payload["art"] = info.get("movie_image") or info.get("cover_big") or payload.get("art", "")
                    movie = full.get("movie_data", {}) or {}
                    payload["extension"] = movie.get("container_extension") or payload.get("extension", "mp4")
            except Exception:
                pass
        actions = [_make_row("▶  REPRODUZIR", "play", payload)]
        if kind == "live":
            actions.insert(0, _make_row("PROGRAMAÇÃO DO CANAL  ·  EPG", "epg", payload))
            current = payload.get("epg") or {}
            if current.get("title"):
                payload["plot"] = "AGORA: %s (%s–%s)\n\n%s" % (current.get("title", ""), current.get("start", ""), current.get("end", ""), payload.get("plot", ""))
        actions.append(_make_row("☆  ADICIONAR AOS FAVORITOS", "favorite_toggle", payload))
        self._enter(payload.get("title", "Detalhes"), actions,
                    payload.get("plot") or "Sinopse não informada pelo servidor.", payload.get("art", ""),
                    context={"title": payload.get("title", "")})

    def _show_epg(self, payload):
        events = xtream.epg(payload["server"], payload["credentials"], payload["item_id"], limit=12)
        rows = []
        for event in events:
            time_range = (event.get("start", "") + " – " + event.get("end", "")).strip(" –")
            label = ("[%s] " % time_range if time_range else "") + event.get("title", "Programa")
            rows.append(_make_row(label, "message", {"text": event.get("description") or "Sem sinopse para este programa."},
                                  payload.get("art", ""), event.get("description", "")))
        if not rows:
            rows = [_make_row("EPG indisponível para este canal", "message", {"text": "Este provedor não forneceu programação para o canal selecionado."})]
        rows.append(_make_row("▶  REPRODUZIR CANAL", "play", payload))
        self._enter("EPG  ·  " + payload.get("title", "Canal"), rows,
                    "Programação fornecida pelo provedor · %s" % payload.get("title", "Canal"), payload.get("art", ""),
                    context={"title": "Guia de programação"})

    def _show_series(self, payload):
        full = xtream.details(payload["server"], payload["credentials"], "series", payload["item_id"])
        info = full.get("info", {}) if isinstance(full, dict) else {}
        episodes = full.get("episodes", {}) if isinstance(full, dict) else {}
        if not isinstance(episodes, dict):
            episodes = {}
        plot = (info.get("plot") or info.get("description") or payload.get("plot", "")) if isinstance(info, dict) else payload.get("plot", "")
        art = (info.get("cover") or info.get("cover_big") or payload.get("art", "")) if isinstance(info, dict) else payload.get("art", "")
        if not episodes:
            _dialog().ok("NEXORA", "O provedor não retornou temporadas para esta série.")
            return
        rows = []
        for season, values in sorted(episodes.items(), key=lambda pair: to_unicode(pair[0])):
            rows.append(_make_row("TEMPORADA %s" % season, "message", {"text": "Selecione um episódio da temporada."}, art))
            if not isinstance(values, list):
                continue
            for episode in values:
                if not isinstance(episode, dict):
                    continue
                episode_id = episode.get("id") or episode.get("stream_id")
                if episode_id is None:
                    continue
                episode_title = episode.get("title") or episode.get("name") or "Episódio"
                season_payload = dict(payload)
                episode_info = episode.get("info", {})
                season_payload.update({"kind": "episode", "item_id": to_unicode(episode_id), "title": to_unicode(episode_title),
                                       "extension": xtream.episode_extension(episode),
                                       "plot": episode_info.get("plot", "") if isinstance(episode_info, dict) else plot,
                                       "art": episode_info.get("movie_image", art) if isinstance(episode_info, dict) else art})
                rows.append(_make_row("    %s" % episode_title, "item", season_payload, season_payload.get("art", ""), season_payload.get("plot", "")))
        self._enter("SÉRIE  ·  " + payload.get("title", "Episódios"), rows, plot or "Sinopse não informada pelo servidor.", art,
                    context={"title": payload.get("title", "Série")})

    def _play(self, payload):
        # Authorize every new playback and take credentials only from this fresh API response.
        expected_code = payload.get("nexora_client", storage.get_session_code(self.state))
        servers = self._load_servers(force=True)
        if not servers:
            return
        if expected_code != storage.get_session_code(self.state):
            raise xtream.XtreamError("O acesso NEXORA foi trocado. Abra o catálogo novamente antes de reproduzir.")
        server_id = payload.get("server", {}).get("id")
        server = next((entry for entry in servers if entry.get("id") == server_id), None)
        if server is None:
            raise xtream.XtreamError("Este servidor não está mais disponível para seu acesso NEXORA.")
        credentials = self._need_credentials(server)
        if not credentials:
            return
        path = xtream.stream_url(server, credentials, payload.get("kind"),
                                 payload.get("item_id"), payload.get("extension"))
        item = xbmcgui.ListItem(label=to_unicode(payload.get("title", "NEXORA")))
        try:
            item.setPath(path)
        except Exception:
            pass
        try:
            item.setArt({"thumb": payload.get("art", ""), "icon": payload.get("art", ""), "poster": payload.get("art", "")})
        except Exception:
            pass
        try:
            item.setInfo("video", {"title": payload.get("title", "NEXORA"), "plot": payload.get("plot", ""), "mediatype": "video"})
        except Exception:
            pass
        xbmc.Player().play(path, item)
        self.playback_resolved = True
        self.close()

    def _toggle_favorite(self, payload):
        favorites = storage.favorites(self.state)
        server_id = to_unicode(payload.get("server", {}).get("id", ""))
        item_id = to_unicode(payload.get("item_id", ""))
        kind = to_unicode(payload.get("kind", ""))
        match = None
        for index, favorite in enumerate(favorites):
            if (favorite.get("server_id"), favorite.get("kind"), favorite.get("item_id")) == (server_id, kind, item_id):
                match = index
                break
        if match is not None:
            del favorites[match]
            message = "Removido dos favoritos."
        else:
            favorites.append({"server_id": server_id, "kind": kind, "item_id": item_id,
                              "title": payload.get("title", "Sem título"), "art": payload.get("art", ""),
                              "plot": payload.get("plot", ""), "extension": payload.get("extension", "mp4")})
            message = "Adicionado aos favoritos locais."
        self.state["favorites"] = favorites
        storage.save_state(self.state)
        _notify(message)
        self._back()

    def _show_favorites(self):
        servers = self._load_servers()
        by_id = dict((s.get("id"), s) for s in (servers or []))
        rows = []
        for favorite in storage.favorites(self.state):
            server = by_id.get(favorite.get("server_id"))
            if not server:
                continue
            credentials = self._server_credentials(server)
            if not credentials:
                continue
            payload = {"kind": favorite.get("kind"), "server": server, "credentials": credentials,
                       "item_id": favorite.get("item_id"), "title": favorite.get("title", "Favorito"),
                       "art": favorite.get("art", ""), "plot": favorite.get("plot", ""), "extension": favorite.get("extension", "mp4")}
            rows.append(_make_row("★  " + payload["title"], "favorite_open", payload, payload["art"], payload["plot"]))
        if not rows:
            rows.append(_make_row("Ainda não há favoritos neste perfil", "message", {"text": "Use Adicionar aos favoritos na página de detalhes de um canal, filme ou episódio."}))
        self._enter("FAVORITOS LOCAIS", rows, "Os favoritos são guardados somente neste Kodi.")

    def _open_favorite(self, payload):
        if payload.get("kind") == "series":
            self._show_series(payload)
        else:
            self._open_item(payload)

    def _show_servers(self):
        servers = self._load_servers()
        if not servers:
            return
        active = self.state.get("active_server")
        rows = []
        for server in servers:
            prefix = "●  ATIVO  ·  " if server.get("id") == active else "○  "
            rows.append(_make_row(prefix + to_unicode(server.get("name", "Servidor")), "server_select", {"server": server}))
        current = self._active_server(allow_login=False) or {}
        self._enter("SERVIDORES DISPONÍVEIS", rows,
                    "Ativo no momento: %s\nNovos servidores são administrados pelo proprietário no GitHub privado." % current.get("name", "Servidor"))

    def run(self):
        self.doModal()
        try:
            self.close()
        except Exception:
            pass
        return self.playback_resolved


def run(handle):
    window = NexoraWindow("Nexora.xml", _addon_path(), "Default", "720p")
    window._initialize(handle)
    try:
        return window.run()
    finally:
        try:
            del window
        except Exception:
            pass
