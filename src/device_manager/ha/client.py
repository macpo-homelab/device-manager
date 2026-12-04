"""Client für Home Assistant: WebSocket-API (Registry, Zustände), REST (Automationen, Integrationen), Supervisor.

In der HA-App läuft der Zugriff über den Supervisor-Proxy (`homeassistant_api: true`, Token SUPERVISOR_TOKEN),
lokal über `ha_url` + Long-Lived Access Token. Befehle und Antwortformate: HA-Core-Quellcode
(components/config/device_registry.py, entity_registry.py, config_entries.py, view.py).
"""

from __future__ import annotations

import itertools
import json
import logging
import time
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx

log = logging.getLogger(__name__)

HttpFactory = Callable[..., httpx.AsyncClient]
SUPERVISOR = "http://supervisor"


class HomeAssistantError(Exception):
    pass


class WsConnection(Protocol):
    async def send(self, message: str) -> None: ...
    async def recv(self) -> str | bytes: ...


WsConnect = Callable[[str], AbstractAsyncContextManager[WsConnection]]


def default_ws_connect(url: str) -> AbstractAsyncContextManager[WsConnection]:
    from websockets.asyncio.client import connect

    # Registry-Listen großer Installationen sind mehrere MB groß
    return connect(url, max_size=None, open_timeout=15)


@dataclass(frozen=True)
class HADevice:
    id: str
    name: str
    manufacturer: str
    model: str
    config_entry_id: str | None
    connections: tuple[tuple[str, str], ...] = ()
    identifiers: tuple[tuple[str, str], ...] = ()
    area_id: str | None = None
    name_by_user: str | None = None

    @property
    def label(self) -> str:
        return self.name_by_user or self.name or self.id

    def mac(self) -> str | None:
        return next((value.lower() for kind, value in self.connections if kind == "mac"), None)

    def zigbee_ieee(self) -> str | None:
        """IEEE-Adresse bei Zigbee2MQTT-Geräten (Identifier 'zigbee2mqtt_0x…')."""
        for _, value in self.identifiers:
            if value.startswith("zigbee2mqtt_0x"):
                return value.removeprefix("zigbee2mqtt_")
        return None


@dataclass(frozen=True)
class HAEntity:
    id: str  # Registry-ID (32 Hex-Zeichen), so referenzieren Geräte-Aktionen die Entität
    entity_id: str
    unique_id: str
    platform: str
    device_id: str | None
    name: str | None = None  # vom Anwender gesetzter Name
    original_name: str | None = None
    translation_key: str | None = None
    entity_category: str | None = None
    disabled_by: str | None = None
    icon: str | None = None
    area_id: str | None = None
    # aus dem Zustand (nicht in der Registry): für die Zuordnung alt -> neu
    device_class: str | None = None
    unit: str | None = None
    state_class: str | None = None

    @property
    def domain(self) -> str:
        return self.entity_id.split(".", 1)[0]


@dataclass(frozen=True)
class HAConfigEntry:
    entry_id: str
    domain: str
    title: str


@dataclass
class HASession:
    """Eine authentifizierte WebSocket-Verbindung."""

    ws: WsConnection
    url: str
    _ids: itertools.count[int] = field(default_factory=lambda: itertools.count(1))

    async def command(self, type_: str, **params: Any) -> Any:
        msg_id = next(self._ids)
        started = time.monotonic()
        log.debug("Home Assistant: %s", type_)  # nur den Befehl loggen, keine Inhalte
        await self.ws.send(json.dumps({"id": msg_id, "type": type_, **params}))
        while True:
            data = json.loads(await self.ws.recv())
            if data.get("id") != msg_id:
                continue  # Ereignisse oder Antworten auf andere Befehle
            break
        log.debug("Home Assistant: %s ← %s in %.2fs", type_, data.get("success"), time.monotonic() - started)
        if not data.get("success"):
            error = data.get("error") or {}
            raise HomeAssistantError(
                f"Home Assistant: {type_} fehlgeschlagen: {error.get('message') or error.get('code') or data}"
            )
        return data.get("result")

    async def devices(self) -> list[HADevice]:
        result = []
        for d in await self.command("config/device_registry/list"):
            if d.get("parent_device_id") or d.get("entry_type") == "service":
                continue  # Unter-/Dienstgeräte sind nicht austauschbar
            result.append(
                HADevice(
                    id=d["id"],
                    name=d.get("name") or "",
                    manufacturer=d.get("manufacturer") or "",
                    model=d.get("model") or "",
                    config_entry_id=d.get("config_entry_id") or (d.get("config_entries") or [None])[0],
                    connections=tuple(tuple(c) for c in d.get("connections") or ()),
                    identifiers=tuple(tuple(i) for i in d.get("identifiers") or ()),
                    area_id=d.get("area_id"),
                    name_by_user=d.get("name_by_user"),
                )
            )
        return result

    async def entity_config(self, domain: str, entity_id: str) -> dict[str, Any] | None:
        """Konfiguration einer Automation/eines Skripts aus dem Speicher von HA (`automation/config`,
        `script/config`) – schnell, aber auch für YAML-Pakete; zum Ändern die REST-Variante verwenden."""
        try:
            result = await self.command(f"{domain}/config", entity_id=entity_id)
        except HomeAssistantError:
            return None
        config = result.get("config") if isinstance(result, dict) else None
        return config if isinstance(config, dict) else None

    async def entities(self) -> list[HAEntity]:
        states = {s["entity_id"]: s.get("attributes") or {} for s in await self.command("get_states")}
        result = []
        for e in await self.command("config/entity_registry/list"):
            attrs = states.get(e["entity_id"], {})
            result.append(
                HAEntity(
                    id=e["id"],
                    entity_id=e["entity_id"],
                    unique_id=str(e.get("unique_id") or ""),
                    platform=e.get("platform") or "",
                    device_id=e.get("device_id"),
                    name=e.get("name"),
                    original_name=e.get("original_name"),
                    translation_key=e.get("translation_key"),
                    entity_category=e.get("entity_category"),
                    disabled_by=e.get("disabled_by"),
                    icon=e.get("icon"),
                    area_id=e.get("area_id"),
                    device_class=attrs.get("device_class"),
                    unit=attrs.get("unit_of_measurement"),
                    state_class=attrs.get("state_class"),
                )
            )
        return result


class HomeAssistantClient:
    def __init__(
        self,
        ws_url: str,
        rest_url: str,
        token: str,
        *,
        supervisor: bool = False,
        ws_connect: WsConnect = default_ws_connect,
        http_factory: HttpFactory = httpx.AsyncClient,
        timeout: float = 30.0,
    ) -> None:
        if not ws_url or not token:
            raise HomeAssistantError(
                "Home Assistant ist nicht konfiguriert – in der HA-App automatisch, lokal ha_url und ha_token setzen"
            )
        self.ws_url = ws_url
        self.rest_url = rest_url.rstrip("/")
        self.supervisor = supervisor
        self._token = token
        self._connect = ws_connect
        self._factory = http_factory
        self._timeout = timeout
        self._http: httpx.AsyncClient | None = None  # gemeinsamer HTTP-Client innerhalb von http_session()

    @asynccontextmanager
    async def http_session(self) -> AsyncIterator[None]:
        """Ein HTTP-Client für viele REST-Aufrufe: Jeder neue Client lädt die TLS-Konfiguration (~80 ms) –
        bei 70 Automationen sonst mehrere Sekunden."""
        if self._http is not None:
            yield
            return
        async with self._factory(timeout=self._timeout) as http:
            self._http = http
            try:
                yield
            finally:
                self._http = None

    @classmethod
    def from_url(cls, base_url: str, token: str, **kwargs: Any) -> HomeAssistantClient:
        """Lokal: http(s)://host:8123 -> ws(s)://host:8123/api/websocket und …/api."""
        base = base_url.rstrip("/")
        ws = (
            ("wss://" + base.removeprefix("https://"))
            if base.startswith("https://")
            else ("ws://" + base.removeprefix("http://"))
        )
        return cls(ws + "/api/websocket" if base else "", base + "/api", token, **kwargs)

    @classmethod
    def via_supervisor(cls, token: str, **kwargs: Any) -> HomeAssistantClient:
        return cls("ws://supervisor/core/websocket", f"{SUPERVISOR}/core/api", token, supervisor=True, **kwargs)

    @asynccontextmanager
    async def session(self) -> AsyncIterator[HASession]:
        try:
            async with self._connect(self.ws_url) as ws:
                first = json.loads(await ws.recv())
                if first.get("type") != "auth_required":
                    raise HomeAssistantError(
                        f"Home Assistant ({self.ws_url}): unerwartete Begrüßung {first.get('type')}"
                    )
                await ws.send(json.dumps({"type": "auth", "access_token": self._token}))
                answer = json.loads(await ws.recv())
                if answer.get("type") != "auth_ok":
                    raise HomeAssistantError(
                        f"Home Assistant ({self.ws_url}): Anmeldung abgelehnt – Token prüfen ({answer.get('type')})"
                    )
                yield HASession(ws, self.ws_url)
        except HomeAssistantError:
            raise
        except (OSError, TimeoutError) as exc:
            raise HomeAssistantError(
                f"Home Assistant ({self.ws_url}) nicht erreichbar: {exc} ({type(exc).__name__})"
            ) from exc
        except Exception as exc:  # websockets-Fehler (Handshake, Verbindungsabbruch)
            if type(exc).__module__.startswith("websockets"):
                raise HomeAssistantError(
                    f"Home Assistant ({self.ws_url}): WebSocket-Fehler {type(exc).__name__}: {exc}"
                ) from exc
            raise

    async def _rest(self, method: str, url: str, body: Any = None, timeout: float | None = None) -> Any:
        # Nur Methode/Pfad loggen – Automationen können Zugangsdaten enthalten
        path = url.removeprefix(self.rest_url).removeprefix(SUPERVISOR)
        log.debug("Home Assistant REST: %s %s", method, path)
        headers = {"Authorization": f"Bearer {self._token}"}
        try:
            if self._http is not None:
                response = await self._http.request(
                    method, url, json=body, headers=headers, timeout=timeout or self._timeout
                )
            else:
                async with self._factory(timeout=timeout or self._timeout) as http:
                    response = await http.request(method, url, json=body, headers=headers)
        except httpx.HTTPError as exc:
            raise HomeAssistantError(
                f"Home Assistant nicht erreichbar bei {method} {path}: {exc} ({type(exc).__name__})"
            ) from exc
        log.debug("Home Assistant REST: %s %s ← HTTP %s", method, path, response.status_code)
        if response.status_code == 404:
            return None
        if response.status_code in (401, 403):
            raise HomeAssistantError(f"Home Assistant: Zugriff verweigert bei {path} (HTTP {response.status_code})")
        if response.status_code >= 400:
            raise HomeAssistantError(
                f"Home Assistant: HTTP {response.status_code} bei {method} {path}: {response.text[:300]}"
            )
        try:
            return response.json() if response.content else None
        except ValueError:
            return None

    async def config_entries(self) -> list[HAConfigEntry]:
        data = await self._rest("GET", f"{self.rest_url}/config/config_entries/entry") or []
        return [HAConfigEntry(e["entry_id"], e.get("domain", ""), e.get("title", "")) for e in data]

    async def delete_config_entry(self, entry_id: str) -> None:
        if await self._rest("DELETE", f"{self.rest_url}/config/config_entries/entry/{entry_id}") is None:
            raise HomeAssistantError(f"Home Assistant: Integrationseintrag {entry_id} nicht gefunden")

    async def automation_config(self, config_id: str) -> dict[str, Any] | None:
        """UI-Automation (automations.yaml). None = nicht über die Oberfläche verwaltet."""
        result: dict[str, Any] | None = await self._rest("GET", f"{self.rest_url}/config/automation/config/{config_id}")
        return result

    async def save_automation(self, config_id: str, config: dict[str, Any]) -> None:
        await self._rest("POST", f"{self.rest_url}/config/automation/config/{config_id}", config)

    async def script_config(self, key: str) -> dict[str, Any] | None:
        result: dict[str, Any] | None = await self._rest("GET", f"{self.rest_url}/config/script/config/{key}")
        return result

    async def save_script(self, key: str, config: dict[str, Any]) -> None:
        await self._rest("POST", f"{self.rest_url}/config/script/config/{key}", config)

    async def create_backup(self, name: str) -> str:
        """Teil-Backup von Home Assistant Core über den Supervisor (nur in der HA-App). Liefert den Slug."""
        if not self.supervisor:
            raise HomeAssistantError("Backup nur in der HA-App möglich (Supervisor)")
        data = await self._rest(
            "POST", f"{SUPERVISOR}/backups/new/partial", {"name": name, "homeassistant": True}, timeout=900
        )
        slug = ((data or {}).get("data") or {}).get("slug") or (data or {}).get("slug")
        if not slug:
            raise HomeAssistantError(f"Supervisor: Backup nicht angelegt ({data})")
        return str(slug)
