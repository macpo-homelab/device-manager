"""Zentrale Fabrik für Adapter – Tests ersetzen hier Transporte und Bus durch Simulatoren."""

from __future__ import annotations

import asyncio
import logging
import os
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

import httpx

from .config import EDITABLE_FIELDS, Settings, merge_settings
from .ha.client import HomeAssistantClient, WsConnect, default_ws_connect
from .opnsense.client import OPNsenseClient
from .shelly.client import ShellyClient, derive_password
from .store import Device, Store
from .tls import CertInfo, fetch_server_cert, forward_dns, reverse_dns, verify_https
from .z2m.bus import MqttBus
from .z2m.client import Z2MError, Zigbee2Mqtt

log = logging.getLogger(__name__)

TlsVerifier = Callable[..., Awaitable[Any]]
Sleeper = Callable[[float], Awaitable[None]]
CertFetcher = Callable[[str], Awaitable[CertInfo]]
Resolver = Callable[[str], Awaitable[str | None]]


@dataclass
class Context:
    settings: Settings
    store: Store
    shelly_transport: httpx.AsyncBaseTransport | None = None
    opnsense_transport: httpx.AsyncBaseTransport | None = None
    mqtt_bus: MqttBus | None = None
    tls_verifier: TlsVerifier = verify_https
    cert_fetcher: CertFetcher = fetch_server_cert  # Zertifikat gefundener Geräte (nur lesen)
    resolver: Resolver = reverse_dns  # DNS-Name gefundener Geräte (PTR)
    host_resolver: Resolver = forward_dns  # IPv4 zu einem DNS-Namen (Übernahme per Name)
    # Home Assistant: Tests setzen WebSocket- und HTTP-Transport des Simulators ein
    ha_ws_connect: WsConnect = default_ws_connect
    ha_transport: httpx.AsyncBaseTransport | None = None
    supervisor_token: str | None = field(default_factory=lambda: os.environ.get("SUPERVISOR_TOKEN"))
    sleep: Sleeper = field(default=asyncio.sleep)
    # Einstellungen aus .env/HA-Optionen ohne die Werte der Seite „Einstellungen“
    base_settings: Settings = field(init=False)

    def __post_init__(self) -> None:
        self.base_settings = self.settings

    def reload_settings(self) -> None:
        """Gespeicherte Werte der Seite „Einstellungen“ über die Basis-Einstellungen legen."""
        overrides = {k: v for k, v in self.store.setting_overrides().items() if k in EDITABLE_FIELDS}
        try:
            self.settings = merge_settings(self.base_settings, overrides)
        except ValueError as exc:  # z. B. ungültig gewordener Wert – Basis verwenden, nicht abstürzen
            log.warning("Gespeicherte Einstellungen ignoriert: %s", exc)
            self.settings = self.base_settings

    def save_settings(self, values: dict[str, Any]) -> Settings:
        """Prüft und speichert Werte der Seite „Einstellungen“; nur Abweichungen von der Basis werden gespeichert."""
        current = {k: v for k, v in self.store.setting_overrides().items() if k in EDITABLE_FIELDS}
        merged = merge_settings(self.base_settings, current | values)  # ValidationError bei ungültigen Werten
        new, base = merged.model_dump(mode="json"), self.base_settings.model_dump(mode="json")
        self.store.replace_setting_overrides({k: new[k] for k in EDITABLE_FIELDS if new[k] != base[k]})
        self.settings = merged
        return merged

    def _factory(self, transport: httpx.AsyncBaseTransport | None) -> Callable[..., httpx.AsyncClient]:
        def make(**kwargs: Any) -> httpx.AsyncClient:
            if transport is not None:
                kwargs["transport"] = transport
            return httpx.AsyncClient(**kwargs)

        return make

    def device_password(self, device: Device) -> str:
        """Passwort eines Inventar-Geräts: abgeleitet pro Gerät, bei Altbestand das Master-Passwort."""
        master = self.settings.shelly_password.get_secret_value()
        if not master or not device.mac:
            return ""
        if device.auth_mode == "shared":
            return master
        if device.auth_mode == "device":
            return derive_password(master, device.mac)
        return ""  # none / unbekannt: keine Zugangsdaten senden (erst übernehmen)

    def shelly(self, host: str, device: Device | None = None) -> ShellyClient:
        """Client für ein Gerät. Passwort und erwarteter Realm kommen aus dem Inventar (Suche über die IP).

        Unbekannte Hosts erhalten einen Client ohne Zugangsdaten – es werden keine Credentials an
        ungeprüfte Ziele gesendet.
        """
        device = device or self.store.find_device(ip=host)
        password, realm = "", None
        if device is not None and device.mac and device.device_id:
            password, realm = self.device_password(device), device.device_id
        return self.shelly_with(host, password, realm)

    def shelly_with(self, host: str, password: str, realm: str | None) -> ShellyClient:
        return ShellyClient(
            host,
            password,
            expected_realm=realm,
            http_factory=self._factory(self.shelly_transport),
            timeout=self.settings.shelly_timeout,
        )

    def opnsense(self) -> OPNsenseClient:
        s = self.settings
        verify: bool | str = s.opnsense_ca_file if s.opnsense_ca_file else s.opnsense_verify_tls
        return OPNsenseClient(
            s.opnsense_url,
            s.opnsense_api_key.get_secret_value(),
            s.opnsense_api_secret.get_secret_value(),
            verify=verify,
            http_factory=self._factory(self.opnsense_transport),
        )

    def ha(self) -> HomeAssistantClient:
        """Home Assistant: in der HA-App über den Supervisor, lokal über ha_url/ha_token."""
        kwargs: dict[str, Any] = {"ws_connect": self.ha_ws_connect, "http_factory": self._factory(self.ha_transport)}
        if self.supervisor_token:
            return HomeAssistantClient.via_supervisor(self.supervisor_token, **kwargs)
        s = self.settings
        return HomeAssistantClient.from_url(s.ha_url, s.ha_token.get_secret_value(), **kwargs)

    @property
    def ha_configured(self) -> bool:
        return bool(self.supervisor_token or (self.settings.ha_url and self.settings.ha_token.get_secret_value()))

    def z2m(self) -> Zigbee2Mqtt:
        if self.mqtt_bus is None:
            raise Z2MError("MQTT ist nicht konfiguriert bzw. nicht verbunden")
        return Zigbee2Mqtt(self.mqtt_bus, self.settings.z2m_base_topic)
