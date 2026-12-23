# -*- coding: utf-8 -*-
"""Interface orbital NEXORA para o plugin de vídeo do Kodi."""
from __future__ import absolute_import, unicode_literals

import binascii
import hashlib
import hmac
import os
import re
import sys
import threading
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


class _NexoraPlayer(xbmc.Player):
    """Keep a Kodi player callback alive until the startup splash is dismissed."""
    def __init__(self, window, generation):
        xbmc.Player.__init__(self)
        self.window = window
        self.generation = generation

    def onAVStarted(self):
        self.window._queue_playback_event("started", self.generation)

    def onPlayBackError(self):
        self.window._queue_playback_event("error", self.generation)

    def onPlayBackStopped(self):
        self.window._queue_playback_event("stopped", self.generation)

    def onPlayBackEnded(self):
        self.window._queue_playback_event("ended", self.generation)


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
        self.parental_unlocked_until = 0
        self.category_cache = {}
        self.search_generation = 0
        self.search_active = False
        self.search_thread = None
        self.search_completion = None
        self.search_lock = threading.Lock()
        self.window_id = None
        self.category_name_index = {}
        self.playback_generation = 0
        self.playback_pending = False
        self.playback_started = False
        self.playback_pending_event = None
        self.playback_event_lock = threading.Lock()
        self.playback_timer = None
        self.playback_player = None
        self.setProperty("Nexora.Fanart", to_unicode(os.path.join(_addon_path(), "fanart.png")))
        self.setProperty("Nexora.Spinner", to_unicode(os.path.join(_addon_path(), "resources", "media", "nexora-spinner.png")))
        self.setProperty("Nexora.PlaybackLogo", to_unicode(os.path.join(_addon_path(), "resources", "media", "nexora-logo.png")))
        self.setProperty("Nexora.Busy", "false")
        self.setProperty("Nexora.PlaybackBusy", "false")
        self._show_home(push=False)

    def onInit(self):
        try:
            self.window_id = xbmcgui.getCurrentWindowId()
        except Exception:
            self.window_id = None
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
        if self.playback_pending:
            self._cancel_playback_overlay()
            self.close()
            return
        if self.search_active:
            self.search_generation += 1
            self.search_active = False
            self.setProperty("Nexora.Busy", "false")
            with self.search_lock:
                self.search_completion = None
        if self.history:
            self.title, self.rows, self.details, self.current_art, self.current_context = self.history.pop()
            self._render()
        else:
            self.close()

    def onAction(self, action):
        action_id = action.getId()
        if action_id in (getattr(xbmcgui, "ACTION_NAV_BACK", 92), getattr(xbmcgui, "ACTION_PREVIOUS_MENU", 10)):
            self._back()

    def onClose(self):
        if self.search_active:
            self.search_generation += 1
            self.search_active = False
            with self.search_lock:
                self.search_completion = None
        try:
            self.setProperty("Nexora.Busy", "false")
        except Exception:
            pass
        self._cancel_playback_overlay()

    def onClick(self, control_id):
        control_id = int(control_id)
        if control_id == 1017:
            self._finish_search()
            return
        if control_id == 1018:
            self._finish_playback_event()
            return
        if self.search_active:
            return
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
        self.parental_unlocked_until = 0
        self.category_cache = {}
        self.category_name_index = {}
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
        self.parental_unlocked_until = 0
        self.category_cache = {}
        self.category_name_index = {}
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
            _make_row("CONTROLE PARENTAL", "parental_menu"),
            _make_row("ESCOLHER SERVIDOR  ·  ATIVO: %s" % active_name, "server_menu"),
        ]
        notice = "Servidor ativo: %s\nSelecione uma categoria para começar." % active_name
        if not storage.get_cached_session(self.state):
            notice = "Entre com sua senha NEXORA para acessar os catálogos."
        if not storage.get_cached_session(self.state) and storage.get_refresh_token(self.state):
            notice = "A sessão NEXORA será renovada automaticamente ao acessar os catálogos."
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
        elif action == "parental_menu":
            self._show_parental_menu()
        elif action == "parental_set_pin":
            self._set_parental_pin()
        elif action == "parental_manage":
            self._manage_parental_categories()
        elif action == "parental_toggle":
            self._toggle_parental_category(payload)
        elif action == "search_complete":
            self._finish_search()
        elif action == "category":
            self._open_category(payload)
        elif action == "page_next":
            self._show_stream_page(payload["kind"], payload["server"], payload["credentials"], payload["items"], payload["page"] + 1)
        elif action == "page_prev":
            self._show_stream_page(payload["kind"], payload["server"], payload["credentials"], payload["items"], max(0, payload["page"] - 1))
        elif action == "search_page":
            if any(bool(item.get("_nexora_restricted")) for item in payload.get("items", [])) and not self._require_parental_pin():
                return
            self._show_search_page(payload["server"], payload["credentials"], payload["items"], payload["page"], payload.get("query", ""))
        elif action == "item":
            self._open_item(payload)
        elif action == "play":
            self._play(payload)
        elif action == "plot":
            _dialog().textviewer(payload.get("title", "Sinopse completa"), payload.get("plot", ""))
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
            self.parental_unlocked_until = 0
            self.category_cache = {}
            self.category_name_index = {}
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

    @classmethod
    def _looks_adult_category(cls, name):
        normalized = re.sub(r"[^a-z0-9+]+", " ", cls._search_key(name)).strip()
        tokens = set(normalized.split())
        return (any(token in tokens for token in ("adult", "adults", "adulto", "adultos", "adulta", "adultas",
                                                   "xxx", "porn", "pornografia", "erotico", "eroticos", "erotica",
                                                   "eroticas", "hentai", "sexo", "sexual", "sexuais"))
                or bool(re.search(r"\b18(?:\+|\s+anos?)(?:\s|$)", normalized)))

    def _parental_pin_configured(self):
        config = self.state.get("parental_pin")
        return isinstance(config, dict) and all(config.get(key) for key in ("salt", "digest", "iterations"))

    @staticmethod
    def _derive_parental_digest(pin, salt_hex, iterations):
        salt = binascii.unhexlify(to_unicode(salt_hex).encode("ascii"))
        pin_bytes = to_unicode(pin).encode("utf-8")
        return hashlib.pbkdf2_hmac("sha256", pin_bytes, salt, int(iterations), dklen=32).hex()

    def _verify_parental_pin(self, pin):
        if not self._parental_pin_configured():
            return False
        config = self.state["parental_pin"]
        try:
            digest = self._derive_parental_digest(pin, config["salt"], config["iterations"])
            return hmac.compare_digest(digest, to_unicode(config["digest"]))
        except (TypeError, ValueError, binascii.Error):
            return False

    def _require_parental_pin(self, label="Digite o PIN de controle parental", force=False):
        if not self._parental_pin_configured():
            _dialog().ok("CONTROLE PARENTAL", "Configure primeiro um PIN em CONTROLE PARENTAL na tela inicial.")
            return False
        if not force and time.time() < self.parental_unlocked_until:
            return True
        pin = _text_input(label, hidden=True)
        if _input_cancelled(pin):
            return False
        if not self._verify_parental_pin(pin):
            self.parental_unlocked_until = 0
            _dialog().ok("CONTROLE PARENTAL", "PIN incorreto. O conteúdo foi mantido bloqueado.")
            return False
        self.parental_unlocked_until = time.time() + 300
        return True

    def _set_parental_pin(self):
        if self._parental_pin_configured() and not self._require_parental_pin("Digite o PIN atual", force=True):
            return
        pin = _text_input("Crie um PIN parental de 4 a 8 números", hidden=True)
        if not pin or not pin.isdigit() or not 4 <= len(pin) <= 8:
            _dialog().ok("CONTROLE PARENTAL", "O PIN precisa ter de 4 a 8 números.")
            return
        confirm = _text_input("Repita o novo PIN parental", hidden=True)
        if pin != confirm:
            _dialog().ok("CONTROLE PARENTAL", "Os PINs não coincidem. Nenhuma alteração foi salva.")
            return
        salt = os.urandom(16).hex()
        iterations = 120000
        self.state["parental_pin"] = {"salt": salt, "digest": self._derive_parental_digest(pin, salt, iterations),
                                      "iterations": iterations}
        self.parental_unlocked_until = time.time() + 300
        storage.save_state(self.state)
        _notify("PIN parental salvo somente neste Kodi.")
        self._show_parental_menu()

    def _show_parental_menu(self):
        status = "PIN configurado neste aparelho." if self._parental_pin_configured() else "Configure um PIN de 4 a 8 números para proteger categorias adultas."
        rows = [
            _make_row("DEFINIR / ALTERAR PIN PARENTAL", "parental_set_pin"),
            _make_row("PROTEGER / LIBERAR CATEGORIAS", "parental_manage"),
            _make_row("VOLTAR AO INÍCIO", "home"),
        ]
        self._enter("CONTROLE PARENTAL", rows,
                    status + "\nCategorias com indicação de adulto/18+/XXX são identificadas automaticamente; outras podem ser marcadas manualmente. O PIN não é enviado ao servidor.")

    def _categories(self, server, credentials, kind):
        key = (to_unicode(server.get("id", "")), to_unicode(kind))
        cached = self.category_cache.get(key)
        if cached and time.time() - cached[0] < 3600:
            return cached[1]
        result = xtream.categories(server, credentials, kind)
        result = result if isinstance(result, list) else []
        self.category_cache[key] = (time.time(), result)
        self.category_name_index.pop(key, None)
        return result

    def _category_is_protected(self, server_id, kind, category_id, category_name=""):
        category_id = to_unicode(category_id or "")
        for rule in self.state.get("parental_rules", []):
            if (rule.get("server_id"), rule.get("kind"), rule.get("category_id")) == (to_unicode(server_id), kind, category_id):
                return bool(rule.get("protected"))
        return self._looks_adult_category(category_name)

    def _catalog_has_protected_categories(self, server, credentials, kinds):
        server_id = to_unicode(server.get("id", ""))
        for kind in kinds:
            for category in self._categories(server, credentials, kind):
                if not isinstance(category, dict):
                    continue
                category_id = category.get("category_id") or category.get("id")
                category_name = category.get("category_name") or category.get("name") or ""
                if category_id is not None and self._category_is_protected(server_id, kind, category_id, category_name):
                    return True
        return False

    def _manage_parental_categories(self):
        if not self._require_parental_pin("Confirme o PIN para alterar as categorias"):
            return
        server, credentials = self._need_server()
        if not server:
            return
        labels = {"live": "TV", "movie": "FILME", "series": "SÉRIE"}
        rows = []
        for kind in ("live", "movie", "series"):
            for category in self._categories(server, credentials, kind):
                if not isinstance(category, dict):
                    continue
                category_id = category.get("category_id") or category.get("id")
                name = category.get("category_name") or category.get("name") or "Categoria"
                if category_id is None:
                    continue
                protected = self._category_is_protected(server.get("id", ""), kind, category_id, name)
                status = "BLOQUEADA" if protected else "LIBERADA"
                rows.append(_make_row("[%s] %s  ·  %s" % (status, labels[kind], to_unicode(name)), "parental_toggle",
                    {"server_id": to_unicode(server.get("id", "")), "kind": kind,
                     "category_id": to_unicode(category_id), "category_name": to_unicode(name),
                     "protected": protected}))
        if not rows:
            rows.append(_make_row("Nenhuma categoria com identificador disponível", "message",
                                  {"text": "O provedor não retornou categorias que possam ser configuradas."}))
        self._enter("CATEGORIAS · CONTROLE PARENTAL", rows,
                    "Servidor ativo: %s\nSelecione uma categoria para alternar entre bloqueada e liberada." % server.get("name", "NEXORA"))

    def _toggle_parental_category(self, payload):
        if not self._require_parental_pin("Confirme o PIN para alterar esta categoria"):
            return
        rules = self.state.setdefault("parental_rules", [])
        identity = (payload.get("server_id"), payload.get("kind"), payload.get("category_id"))
        protected = not bool(payload.get("protected"))
        found = False
        for rule in rules:
            if (rule.get("server_id"), rule.get("kind"), rule.get("category_id")) == identity:
                rule["protected"] = protected
                found = True
                break
        if not found:
            rules.append({"server_id": identity[0], "kind": identity[1], "category_id": identity[2],
                          "protected": protected})
        self.state["parental_rules"] = rules[:500]
        storage.save_state(self.state)
        self._manage_parental_categories()

    def _payload_is_parental(self, payload):
        if payload.get("parental_restricted") or payload.get("_nexora_restricted"):
            return True
        if self._looks_adult_category(payload.get("title") or payload.get("name") or ""):
            return True
        server_id = payload.get("server", {}).get("id", "")
        kind = payload.get("kind", "")
        if kind == "episode":
            kind = "series"
        category_id = payload.get("category_id") or payload.get("_nexora_category_id")
        category_name = payload.get("category_name") or payload.get("_nexora_category_name", "")
        if category_id not in (None, ""):
            return self._category_is_protected(server_id, kind, category_id, category_name)
        return False

    def _authorize_media_payload(self, payload):
        if not self._payload_is_parental(payload):
            return True
        return self._require_parental_pin()

    def _tag_media_item(self, server, credentials, kind, item, fallback_category_id=None, fallback_category_name=""):
        tagged = dict(item)
        category_id = (item.get("category_id") or item.get("categoryId") or fallback_category_id or "")
        category_name = to_unicode(fallback_category_name or "")
        index_key = (to_unicode(server.get("id", "")), to_unicode(kind))
        by_id = self.category_name_index.get(index_key)
        if by_id is None:
            by_id = {}
            for category in self._categories(server, credentials, kind):
                if not isinstance(category, dict):
                    continue
                current_id = category.get("category_id") or category.get("id")
                if current_id is not None:
                    by_id[to_unicode(current_id)] = to_unicode(category.get("category_name") or category.get("name") or "")
            self.category_name_index[index_key] = by_id
        if category_id and not category_name:
            category_name = by_id.get(to_unicode(category_id), "")
        server_id = to_unicode(server.get("id", ""))
        restricted = False
        if category_id:
            restricted = self._category_is_protected(server_id, kind, category_id, category_name)
            if not category_name and by_id and to_unicode(category_id) not in by_id:
                restricted = True
        elif fallback_category_name:
            restricted = self._category_is_protected(server_id, kind, fallback_category_id, category_name)
        else:
            # Xtream catalogs often omit category IDs from streams. If the provider
            # has a protected category, treat unclassified results conservatively.
            restricted = self._catalog_has_protected_categories(server, credentials, (kind,))
        title_text = " ".join(to_unicode(item.get(key) or "") for key in ("name", "title", "o_name"))
        restricted = restricted or self._looks_adult_category(title_text)
        tagged["_nexora_category_id"] = to_unicode(category_id or "")
        tagged["_nexora_category_name"] = category_name
        tagged["_nexora_restricted"] = bool(restricted)
        return tagged

    def _search_worker(self, generation, server, credentials, query, check_parental=True):
        try:
            if server is None:
                server = self._active_server()
            if not server:
                raise xtream.XtreamError("Sua lista de servidores está vazia ou indisponível. Peça ao administrador para verificar a configuração.")
            if credentials is None:
                credentials = self._server_credentials(server)
            if not credentials:
                raise xtream.XtreamError("A conta compartilhada não está configurada para este servidor. Fale com o administrador.")
            if check_parental and self._catalog_has_protected_categories(server, credentials, ("movie", "series")):
                completion = {"generation": generation, "server": server, "credentials": credentials,
                              "matches": [], "query": to_unicode(query).strip(), "error": None,
                              "needs_parental_pin": True}
            else:
                completion = None
            if completion is None:
                needle = self._search_key(query).strip()
                matches = []
                for kind in ("movie", "series"):
                    if generation != self.search_generation or not self.search_active:
                        return
                    for item in xtream.streams(server, credentials, kind):
                        if generation != self.search_generation or not self.search_active:
                            return
                        if not isinstance(item, dict):
                            continue
                        searchable = " ".join(to_unicode(item.get(key) or "") for key in ("name", "title", "o_name"))
                        if needle not in self._search_key(searchable):
                            continue
                        tagged = self._tag_media_item(server, credentials, kind, item)
                        tagged["_nexora_kind"] = kind
                        matches.append(tagged)
                completion = {"generation": generation, "server": server, "credentials": credentials,
                              "matches": matches, "query": to_unicode(query).strip(), "error": None}
        except Exception as exc:
            completion = {"generation": generation, "server": server, "credentials": credentials,
                          "matches": [], "query": to_unicode(query).strip(), "error": exc}
        with self.search_lock:
            if generation != self.search_generation or not self.search_active:
                return
            self.search_completion = completion
        try:
            # Kodi 19.x C++ signature: SendClick(windowId, controlId).
            command = "SendClick(%s,1017)" % int(self.window_id) if self.window_id is not None else "SendClick(1017)"
            xbmc.executebuiltin(command)
        except Exception:
            # A legacy one-argument fallback targets the active dialog.
            if self.window_id is not None:
                try:
                    xbmc.executebuiltin("SendClick(1017)")
                except Exception:
                    pass

    def _finish_search(self):
        with self.search_lock:
            completion = self.search_completion
            self.search_completion = None
        if not isinstance(completion, dict) or completion.get("generation") != self.search_generation:
            return
        if completion.get("needs_parental_pin"):
            self.search_active = False
            self.setProperty("Nexora.Busy", "false")
            if not self._require_parental_pin("Confirme o PIN para pesquisar filmes e séries"):
                return
            self.search_active = True
            self.setProperty("Nexora.Busy", "true")
            self._render()
            self.search_thread = threading.Thread(target=self._search_worker,
                args=(self.search_generation, completion["server"], completion["credentials"], completion["query"], False),
                name="NEXORA-search-authorized")
            self.search_thread.daemon = True
            try:
                self.search_thread.start()
            except Exception as exc:
                self.search_active = False
                self.setProperty("Nexora.Busy", "false")
                _error(exc)
            return
        self.search_active = False
        self.setProperty("Nexora.Busy", "false")
        if completion.get("error"):
            _error(completion["error"])
            return
        matches = completion.get("matches") or []
        if not matches:
            _dialog().ok("NEXORA", "Nenhum filme ou série corresponde à busca.")
            return
        self._show_search_page(completion["server"], completion["credentials"], matches, 0,
                               completion.get("query", ""))

    def _search(self, query=None):
        if self.search_active:
            return
        if query is None:
            query = _text_input("Buscar filmes e séries")
        # A cancelled/blank query must not make any catalog calls.
        if _input_cancelled(query):
            return
        needle = self._search_key(query).strip()
        if not needle:
            return
        # Ask for a password only on the Kodi UI thread; existing sessions and
        # server/catalog requests then resolve in the worker so the splash animates.
        if not storage.get_cached_session(self.state) and not storage.get_refresh_token(self.state):
            if not self._login():
                return
        if not self.server_list and not storage.get_cached_session(self.state) and not storage.get_refresh_token(self.state):
            return
        self.search_generation += 1
        generation = self.search_generation
        self.search_active = True
        with self.search_lock:
            self.search_completion = None
        self.setProperty("Nexora.Busy", "true")
        self._render()
        self.search_thread = threading.Thread(target=self._search_worker,
            args=(generation, None, None, to_unicode(query).strip()), name="NEXORA-search")
        self.search_thread.daemon = True
        try:
            self.search_thread.start()
        except Exception as exc:
            self.search_active = False
            self.setProperty("Nexora.Busy", "false")
            _error(exc)

    def _show_search_page(self, server, credentials, items, page, query):
        if any(isinstance(item, dict) and item.get("_nexora_restricted") for item in items) and not self._require_parental_pin():
            return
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
                       "extension": ext, "category_id": item.get("_nexora_category_id", ""),
                       "category_name": item.get("_nexora_category_name", ""),
                       "parental_restricted": bool(item.get("_nexora_restricted"))}
            prefix = "[PROTEGIDO] " if payload["parental_restricted"] else ""
            rows.append(_make_row(prefix + ("[FILME] " if kind == "movie" else "[SÉRIE] ") + name,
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
        data = self._categories(server, credentials, kind)
        rows = [_make_row("Todos os itens", "category", {"kind": kind, "category_id": "", "server": server, "credentials": credentials})]
        for category in data:
            if not isinstance(category, dict):
                continue
            category_id = category.get("category_id") or category.get("id")
            name = category.get("category_name") or category.get("name") or "Categoria"
            if category_id is not None:
                protected = self._category_is_protected(server.get("id", ""), kind, category_id, name)
                label = "CATEGORIA PROTEGIDA · PIN NECESSÁRIO" if protected else to_unicode(name)
                rows.append(_make_row(label, "category", {"kind": kind, "category_id": to_unicode(category_id),
                    "category_name": to_unicode(name), "server": server, "credentials": credentials}))
        self._enter({"live": "TV AO VIVO  ·  CATEGORIAS", "movie": "FILMES  ·  CATEGORIAS", "series": "SÉRIES  ·  CATEGORIAS"}[kind], rows,
                    "Servidor ativo: %s\nEscolha uma categoria ou Todos os itens." % server.get("name", "NEXORA"))

    def _open_category(self, payload):
        kind, server, credentials = payload["kind"], payload["server"], payload["credentials"]
        category_id = payload.get("category_id", "")
        category_name = payload.get("category_name", "")
        if category_id in (None, ""):
            if self._catalog_has_protected_categories(server, credentials, (kind,)) and not self._require_parental_pin():
                return
        elif self._category_is_protected(server.get("id", ""), kind, category_id, category_name):
            if not self._require_parental_pin():
                return
        items = xtream.streams(server, credentials, kind, category_id)
        if not items:
            _dialog().ok("NEXORA", "O provedor não retornou itens para esta categoria.")
            return
        for item in items:
            if isinstance(item, dict):
                item.update(self._tag_media_item(server, credentials, kind, item, category_id, category_name))
        self._show_stream_page(kind, server, credentials, items, 0)

    def _show_stream_page(self, kind, server, credentials, items, page):
        if any(isinstance(item, dict) and (item.get("_nexora_restricted") or self._looks_adult_category(item.get("name", "")))
               for item in items) and not self._require_parental_pin():
            return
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
            restricted = bool(item.get("_nexora_restricted")) or self._looks_adult_category(name)
            data = {"kind": kind, "server": server, "credentials": credentials, "item": item,
                    "item_id": to_unicode(item_id), "title": to_unicode(name), "art": to_unicode(image),
                    "plot": to_unicode(plot), "extension": to_unicode(ext), "epg": epg_info,
                    "category_id": item.get("_nexora_category_id", item.get("category_id", "")),
                    "category_name": item.get("_nexora_category_name", ""), "parental_restricted": restricted}
            prefix = "[PROTEGIDO] " if restricted else ""
            rows.append(_make_row(prefix + to_unicode(name) + epg_label, "item", data, image, plot, {"title": to_unicode(name), "plot": to_unicode(plot), "mediatype": "video"}))
        if page > 0:
            rows.insert(0, _make_row("◀ Página anterior", "page_prev", {"kind": kind, "server": server, "credentials": credentials, "items": items, "page": page}))
        if start + PAGE_SIZE < total:
            rows.append(_make_row("Próxima página  ▶", "page_next", {"kind": kind, "server": server, "credentials": credentials, "items": items, "page": page}))
        context = {"title": "%s  ·  %s / %s" % (labels[kind], page + 1, max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)),
                   "server": server.get("name", "NEXORA")}
        self._enter(context["title"], rows, "%s itens · página de até %s" % (total, PAGE_SIZE), context=context)

    def _open_item(self, payload):
        if not self._authorize_media_payload(payload):
            return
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
        plot = to_unicode(payload.get("plot") or "")
        if plot:
            actions.append(_make_row("LER SINOPSE COMPLETA", "plot",
                                     {"title": payload.get("title", "Sinopse"), "plot": plot}))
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
        if not self._authorize_media_payload(payload):
            return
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
        if not self._authorize_media_payload(payload):
            return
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
        if plot:
            rows.insert(0, _make_row("LER SINOPSE COMPLETA", "plot",
                                     {"title": payload.get("title", "Série"), "plot": plot}))
        self._enter("SÉRIE  ·  " + payload.get("title", "Episódios"), rows, plot or "Sinopse não informada pelo servidor.", art,
                    context={"title": payload.get("title", "Série")})

    def _queue_playback_event(self, event, generation):
        with self.playback_event_lock:
            if not self.playback_pending or generation != self.playback_generation:
                return
            if self.playback_pending_event is not None:
                return
            self.playback_pending_event = event
        try:
            command = "SendClick(%s,1018)" % int(self.window_id) if self.window_id is not None else "SendClick(1018)"
            xbmc.executebuiltin(command)
        except Exception:
            if self.window_id is not None:
                try:
                    xbmc.executebuiltin("SendClick(1018)")
                except Exception:
                    pass

    def _finish_playback_event(self):
        with self.playback_event_lock:
            event = self.playback_pending_event
            self.playback_pending_event = None
        if not self.playback_pending or not event:
            return
        self._cancel_playback_overlay()
        if event == "started":
            self.close()
        else:
            self.playback_resolved = False
            self.close()
            if event == "timeout":
                _notify("O conteúdo não iniciou em 60 segundos. Verifique o servidor e tente novamente.",
                        icon=xbmcgui.NOTIFICATION_WARNING)
            else:
                _notify("O Kodi não conseguiu iniciar este conteúdo. Tente novamente ou fale com o administrador.",
                        icon=xbmcgui.NOTIFICATION_WARNING)

    def _cancel_playback_overlay(self):
        self.playback_generation += 1
        self.playback_pending = False
        self.playback_started = False
        with self.playback_event_lock:
            self.playback_pending_event = None
        timer = self.playback_timer
        self.playback_timer = None
        if timer is not None:
            try:
                timer.cancel()
            except Exception:
                pass
        self.playback_player = None
        try:
            self.setProperty("Nexora.PlaybackBusy", "false")
        except Exception:
            pass

    def _playback_timeout(self, generation):
        self._queue_playback_event("timeout", generation)

    def _play(self, payload):
        # Authorize every new playback and take credentials only from this fresh API response.
        if not self._authorize_media_payload(payload):
            return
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
        self.playback_generation += 1
        generation = self.playback_generation
        self.playback_pending = True
        self.playback_started = False
        self.playback_pending_event = None
        self.setProperty("Nexora.PlaybackBusy", "true")
        try:
            self.playback_player = _NexoraPlayer(self, generation)
            self.playback_timer = threading.Timer(60.0, self._playback_timeout, args=(generation,))
            self.playback_timer.daemon = True
            self.playback_timer.start()
            self.playback_player.play(path, item)
        except Exception:
            self._cancel_playback_overlay()
            raise
        self.playback_resolved = True

    def _toggle_favorite(self, payload):
        if not self._authorize_media_payload(payload):
            return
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
                              "plot": payload.get("plot", ""), "extension": payload.get("extension", "mp4"),
                              "category_id": to_unicode(payload.get("category_id", "")),
                              "parental_restricted": bool(self._payload_is_parental(payload))})
            message = "Adicionado aos favoritos locais."
        self.state["favorites"] = favorites
        storage.save_state(self.state)
        _notify(message)
        self._back()

    def _show_favorites(self):
        servers = self._load_servers()
        by_id = dict((s.get("id"), s) for s in (servers or []))
        favorites = storage.favorites(self.state)
        for favorite in favorites:
            server = by_id.get(favorite.get("server_id"))
            if not server:
                continue
            credentials = self._server_credentials(server)
            if credentials and (favorite.get("parental_restricted") or self._looks_adult_category(favorite.get("title", "")) or
                    self._catalog_has_protected_categories(server, credentials, ("movie", "series") if favorite.get("kind") != "live" else ("live",))):
                if not self._require_parental_pin("Confirme o PIN para abrir os favoritos"):
                    return
                break
        rows = []
        for favorite in favorites:
            server = by_id.get(favorite.get("server_id"))
            if not server:
                continue
            credentials = self._server_credentials(server)
            if not credentials:
                continue
            payload = {"kind": favorite.get("kind"), "server": server, "credentials": credentials,
                       "item_id": favorite.get("item_id"), "title": favorite.get("title", "Favorito"),
                       "art": favorite.get("art", ""), "plot": favorite.get("plot", ""), "extension": favorite.get("extension", "mp4"),
                       "category_id": favorite.get("category_id", ""),
                       "parental_restricted": bool(favorite.get("parental_restricted"))}
            prefix = "[PROTEGIDO] " if payload["parental_restricted"] else ""
            rows.append(_make_row(prefix + "★  " + payload["title"], "favorite_open", payload, payload["art"], payload["plot"]))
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
