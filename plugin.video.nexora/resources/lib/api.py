# -*- coding: utf-8 -*-
"""Cliente HTTP tRPC/SuperJSON para a API NEXORA; distribuição Kodi 19+."""
from __future__ import absolute_import, unicode_literals

import re

from resources.lib.compat import HTTPError, Request, URLError, binary_type, json_body, json_text, text_type, to_unicode, urlopen, urlsplit

API_DEFAULT_BASE = 'https://nexoraapi-z2zgwsfx.manus.space'  # Build-time permanent API origin.
USER_AGENT = "NEXORA-Kodi/0.2"
MAX_RESPONSE_BYTES = 2 * 1024 * 1024


class NexoraAPIError(Exception):
    def __init__(self, code, message, status=0):
        Exception.__init__(self, message)
        self.code = code or "INTERNAL_SERVER_ERROR"
        self.status = status
        self.message = message


def normalize_api_base(value):
    value = to_unicode(value or "").strip().rstrip("/")
    if not value:
        raise NexoraAPIError("NOT_CONFIGURED", "Endereço HTTPS da API NEXORA ainda não configurado.")
    try:
        parts = urlsplit(value)
    except ValueError:
        raise NexoraAPIError("INVALID_API_URL", "Use o endereço HTTPS oficial da API NEXORA.")
    if (parts.scheme.lower() != "https" or not parts.hostname or parts.username or parts.password
            or parts.query or parts.fragment or parts.path not in ("", "/")):
        raise NexoraAPIError("INVALID_API_URL", "Use o endereço HTTPS oficial da API NEXORA, sem caminho ou credenciais.")
    hostname = parts.hostname.lower().rstrip(".")
    if hostname == "manus.computer" or hostname.endswith(".manus.computer") or hostname in ("localhost", "127.0.0.1", "::1"):
        raise NexoraAPIError("INVALID_API_URL", "Use o domínio HTTPS permanente. Endereços de Preview/local não são permitidos.")
    return value


def _friendly_error(envelope, status):
    payload = envelope.get("error", {}) if isinstance(envelope, dict) else {}
    data = payload.get("json", {}) if isinstance(payload, dict) else {}
    if not isinstance(data, dict):
        data = {}
    inner = data.get("data", {})
    if not isinstance(inner, dict):
        inner = {}
    code = inner.get("code", "")
    if not code:
        code = "UNAUTHORIZED" if status == 401 else "TOO_MANY_REQUESTS" if status == 429 else "SERVICE_UNAVAILABLE" if status == 503 else "REQUEST_FAILED"
    messages = {
        "UNAUTHORIZED": "A senha ou sessão NEXORA não foi aceita. Entre novamente.",
        "TOO_MANY_REQUESTS": "Muitas tentativas. Aguarde alguns minutos e tente novamente.",
        "SERVICE_UNAVAILABLE": "Serviço NEXORA temporariamente indisponível. Tente novamente mais tarde.",
        "BAD_REQUEST": "Dados enviados inválidos. Confira a senha e tente novamente.",
        "FORBIDDEN": "Esta operação não está disponível para esta conta.",
    }
    return code, messages.get(code, "Não foi possível concluir a solicitação à API NEXORA.")


class NEXORAClient(object):
    def __init__(self, base_url, timeout=12):
        self.base_url = normalize_api_base(base_url)
        self.timeout = max(5, min(30, int(timeout)))

    def _post(self, procedure, value):
        url = self.base_url + "/api/trpc/nexora." + procedure
        body = json_body({"json": value})
        request = Request(url, data=body, headers={
            "Content-Type": "application/json; charset=utf-8",
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
        })
        status = 0
        raw = b""
        try:
            response = urlopen(request, timeout=self.timeout)
            try:
                status = getattr(response, "code", 200)
                raw = response.read(MAX_RESPONSE_BYTES + 1)
            finally:
                try:
                    response.close()
                except Exception:
                    pass
        except HTTPError as exc:
            status = getattr(exc, "code", 0)
            try:
                raw = exc.read(MAX_RESPONSE_BYTES + 1)
            except Exception:
                raw = b""
        except (URLError, IOError, OSError):
            raise NexoraAPIError("NETWORK_ERROR", "Não foi possível conectar ao serviço NEXORA. Verifique a internet e a URL HTTPS.")
        if len(raw) > MAX_RESPONSE_BYTES:
            raise NexoraAPIError("RESPONSE_TOO_LARGE", "Resposta inesperada do serviço NEXORA.", status)
        try:
            envelope = json_text(raw)
        except Exception:
            if status >= 500:
                raise NexoraAPIError("SERVICE_UNAVAILABLE", "Serviço NEXORA temporariamente indisponível.", status)
            raise NexoraAPIError("INVALID_RESPONSE", "A resposta do serviço NEXORA não está válida.", status)
        if status < 200 or status >= 300 or (isinstance(envelope, dict) and "error" in envelope):
            code, message = _friendly_error(envelope, status)
            raise NexoraAPIError(code, message, status)
        try:
            result = envelope["result"]["data"]
            if isinstance(result, dict) and "json" in result:
                result = result["json"]
            if not isinstance(result, dict):
                raise ValueError("invalid result")
            return result
        except Exception:
            raise NexoraAPIError("INVALID_RESPONSE", "A resposta do serviço NEXORA não contém os dados esperados.", status)

    @staticmethod
    def _session_result(result):
        token = result.get("accessToken")
        refresh = result.get("refreshToken")
        code = result.get("code")
        if (not isinstance(token, (text_type, binary_type)) or len(token) < 40
                or not isinstance(refresh, (text_type, binary_type)) or len(refresh) < 40):
            raise NexoraAPIError("INVALID_RESPONSE", "O serviço NEXORA não retornou uma sessão renovável válida.")
        if not isinstance(code, (text_type, binary_type)) or not re.match(r"^[A-Za-z0-9_-]{3,64}$", to_unicode(code)):
            raise NexoraAPIError("INVALID_RESPONSE", "O serviço NEXORA não identificou a sessão retornada.")
        try:
            expires = int(result.get("expiresIn", 900))
            refresh_expires = int(result.get("refreshExpiresIn", 315360000))
        except Exception:
            raise NexoraAPIError("INVALID_RESPONSE", "Os prazos da sessão NEXORA retornada não são válidos.")
        return {
            "access_token": token,
            "expires_in": max(60, min(900, expires)),
            "code": to_unicode(code),
            "refresh_token": refresh,
            "refresh_expires_in": max(60, min(315360000, refresh_expires)),
        }

    def activate(self, password):
        """Ativa a conta usando exclusivamente a senha NEXORA (sem código)."""
        return self._session_result(self._post("activate", {"password": to_unicode(password)}))

    def refresh(self, refresh_token):
        """Renova access e refresh tokens com o envelope de sessão atual."""
        return self._session_result(self._post("refresh", {"refreshToken": to_unicode(refresh_token)}))

    def login(self, code, password):
        """Endpoint legado mantido para compatibilidade de API; a UI nova não o usa."""
        result = self._post("login", {"code": to_unicode(code), "password": to_unicode(password)})
        token = result.get("accessToken")
        if not isinstance(token, (text_type, binary_type)) or len(token) < 40:
            raise NexoraAPIError("INVALID_RESPONSE", "O serviço NEXORA não retornou uma sessão válida.")
        try:
            expires = int(result.get("expiresIn", 900))
        except Exception:
            expires = 900
        return {"access_token": token, "expires_in": max(60, min(900, expires)), "code": to_unicode(result.get("code", code))}

    def servers(self, access_token):
        result = self._post("servers", {"accessToken": access_token})
        servers = result.get("servers")
        if not isinstance(servers, list):
            raise NexoraAPIError("INVALID_RESPONSE", "A lista de servidores retornada não é válida.")
        valid = []
        for server in servers:
            if not isinstance(server, dict) or server.get("api_type") != "xtream":
                continue
            if "enabled" in server and not server.get("enabled"):
                continue
            if not server.get("id") or not server.get("name") or not server.get("base_url"):
                continue
            valid.append(server)
        try:
            version = int(result.get("version", 0))
        except Exception:
            version = 0
        return {"servers": valid, "version": version, "valid_for": 60}
