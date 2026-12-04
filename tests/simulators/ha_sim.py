"""Home-Assistant-Simulator: WebSocket-API (Registry, Zustände), REST (Integrationen, Automationen, Skripte),
Supervisor-Backup und das Recorder-Verhalten beim Umbenennen von Entitäten.

Recorder (HA-Core recorder/table_managers/statistics_meta.py `update_statistic_id`): Ist die neue statistic_id schon
belegt, wird das Umbenennen verweigert; die alten Werte bleiben, neue Werte landen unter der entity_id.
"""

from __future__ import annotations

import asyncio
import copy
import itertools
import json
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any

import httpx

TOKEN = "sim-ha-token"
LOCAL_URL = "http://ha.test:8123"


@dataclass
class HASim:
    token: str = TOKEN
    devices: dict[str, dict[str, Any]] = field(default_factory=dict)
    entities: dict[str, dict[str, Any]] = field(default_factory=dict)  # entity_id -> Registry-Eintrag
    states: dict[str, dict[str, Any]] = field(default_factory=dict)
    entries: dict[str, dict[str, Any]] = field(default_factory=dict)
    automations: dict[str, dict[str, Any]] = field(default_factory=dict)
    scripts: dict[str, dict[str, Any]] = field(default_factory=dict)
    yaml_automations: dict[str, dict[str, Any]] = field(default_factory=dict)  # aus YAML-Paketen (nicht per REST)
    statistics: dict[str, list[float]] = field(default_factory=dict)
    backups: list[str] = field(default_factory=list)
    commands: list[str] = field(default_factory=list)
    _ids: itertools.count[int] = field(default_factory=lambda: itertools.count(1))

    # Aufbau ----------------------------------------------------------------------------------------------
    def add_entry(self, domain: str, title: str, supports_remove_device: bool = True) -> str:
        entry_id = f"entry{next(self._ids)}"
        self.entries[entry_id] = {
            "entry_id": entry_id,
            "domain": domain,
            "title": title,
            "supports_remove_device": supports_remove_device,
        }
        return entry_id

    def add_device(
        self,
        name: str,
        manufacturer: str,
        model: str,
        entities: list[dict[str, Any]],
        *,
        entry_id: str | None = None,
        domain: str = "shelly",
        mac: str | None = None,
        ieee: str | None = None,
        area_id: str | None = None,
    ) -> str:
        """entities: dicts mit entity_id, unique_id und optional device_class, unit, state_class, translation_key,
        entity_category, original_name, platform."""
        entry_id = entry_id or self.add_entry(domain, name)
        device_id = secrets.token_hex(16)
        identifiers = [["zigbee2mqtt", f"zigbee2mqtt_{ieee}"]] if ieee else [[domain, mac or device_id]]
        self.devices[device_id] = {
            "id": device_id,
            "name": name,
            "name_by_user": None,
            "manufacturer": manufacturer,
            "model": model,
            "config_entry_id": entry_id,
            "config_entries": [entry_id],
            "connections": [["mac", mac]] if mac else [],
            "identifiers": identifiers,
            "area_id": area_id,
            "parent_device_id": None,
            "entry_type": None,
        }
        for spec in entities:
            self._add_entity(spec, device_id, entry_id, spec.get("platform", domain))
        return device_id

    def _add_entity(self, spec: dict[str, Any], device_id: str | None, entry_id: str | None, platform: str) -> str:
        entity_id = spec["entity_id"]
        reg_id = secrets.token_hex(16)
        self.entities[entity_id] = {
            "id": reg_id,
            "entity_id": entity_id,
            "unique_id": spec["unique_id"],
            "platform": platform,
            "device_id": device_id,
            "config_entry_id": entry_id,
            "name": spec.get("name"),
            "original_name": spec.get("original_name"),
            "translation_key": spec.get("translation_key"),
            "entity_category": spec.get("entity_category"),
            "disabled_by": None,
            "icon": spec.get("icon"),
            "area_id": spec.get("area_id"),
        }
        attributes = {
            k: v
            for k, v in (
                ("device_class", spec.get("device_class")),
                ("unit_of_measurement", spec.get("unit")),
                ("state_class", spec.get("state_class")),
            )
            if v is not None
        }
        self.states[entity_id] = {"entity_id": entity_id, "state": "on", "attributes": attributes}
        return reg_id

    def add_automation(self, config_id: str, alias: str, config: dict[str, Any]) -> None:
        self.automations[config_id] = {"id": config_id, "alias": alias, **config}
        self._add_entity({"entity_id": f"automation.{alias}", "unique_id": config_id}, None, None, "automation")

    def add_yaml_automation(self, config_id: str, alias: str, config: dict[str, Any]) -> None:
        self.yaml_automations[config_id] = {"id": config_id, "alias": alias, **config}
        self._add_entity({"entity_id": f"automation.{alias}", "unique_id": config_id}, None, None, "automation")

    def add_script(self, key: str, config: dict[str, Any]) -> None:
        self.scripts[key] = config
        self._add_entity({"entity_id": f"script.{key}", "unique_id": key}, None, None, "script")

    def reg_id(self, entity_id: str) -> str:
        return str(self.entities[entity_id]["id"])

    def record(self, entity_id: str, value: float) -> None:
        """Recorder schreibt einen Statistikwert unter der aktuellen entity_id."""
        if entity_id in self.entities:
            self.statistics.setdefault(entity_id, []).append(value)

    # WebSocket -------------------------------------------------------------------------------------------
    def connect(self, url: str) -> Any:
        sim = self

        class Ws:
            def __init__(self) -> None:
                self.outbox: asyncio.Queue[str] = asyncio.Queue()
                self.authed = False
                self.outbox.put_nowait(json.dumps({"type": "auth_required"}))

            async def send(self, message: str) -> None:
                data = json.loads(message)
                if not self.authed:
                    ok = data.get("type") == "auth" and data.get("access_token") == sim.token
                    self.authed = ok
                    await self.outbox.put(json.dumps({"type": "auth_ok" if ok else "auth_invalid"}))
                    return
                sim.commands.append(data["type"])
                try:
                    result = sim._ws_command(data)
                    reply = {"id": data["id"], "type": "result", "success": True, "result": result}
                except ValueError as exc:
                    reply = {
                        "id": data["id"],
                        "type": "result",
                        "success": False,
                        "error": {"code": "home_assistant_error", "message": str(exc)},
                    }
                await self.outbox.put(json.dumps({"type": "event", "event": {}}))  # Störfeuer: fremde Nachricht
                await self.outbox.put(json.dumps(reply))

            async def recv(self) -> str:
                return await self.outbox.get()

        @asynccontextmanager
        async def ctx() -> AsyncIterator[Ws]:
            yield Ws()

        return ctx()

    def _ws_command(self, data: dict[str, Any]) -> Any:
        match data["type"]:
            case "config/device_registry/list":
                return copy.deepcopy(list(self.devices.values()))
            case "config/entity_registry/list":
                return copy.deepcopy(list(self.entities.values()))
            case "get_states":
                return copy.deepcopy(list(self.states.values()))
            case "config/entity_registry/update":
                old, new = data["entity_id"], data.get("new_entity_id")
                if old not in self.entities:
                    raise ValueError("Entity not found")
                entry = self.entities[old]
                for key in ("name", "icon", "area_id"):
                    if key in data:
                        entry[key] = data[key]
                if new and new != old:
                    if new in self.entities or new in self.states:
                        raise ValueError("Entity with this ID is already registered")
                    if new.split(".")[0] != old.split(".")[0]:
                        raise ValueError("New entity ID should be same domain")
                    self.entities[new] = self.entities.pop(old)
                    self.entities[new]["entity_id"] = new
                    state = self.states.pop(old)
                    state["entity_id"] = new
                    self.states[new] = state
                    if new not in self.statistics and old in self.statistics:  # Recorder: nur wenn frei
                        self.statistics[new] = self.statistics.pop(old)
                return {"entity_entry": copy.deepcopy(self.entities[new or old])}
            case "config/entity_registry/remove":
                entity_id = data["entity_id"]
                if entity_id not in self.entities:
                    raise ValueError("Entity not found")
                del self.entities[entity_id]
                self.states.pop(entity_id, None)
                return None
            case "config/device_registry/remove":
                device = self.devices.get(data["device_id"])
                if device is None:
                    raise ValueError("Unknown device")
                if not self.entries[device["config_entry_id"]]["supports_remove_device"]:
                    raise ValueError("Config entry does not support device removal")
                self._drop_device(device["id"])
                return None
            case "automation/config" | "script/config":
                # Aus dem Speicher (auch YAML-Pakete: yaml_automations); REST liefert nur die UI-Datei
                domain = data["type"].split("/")[0]
                entry = self.entities.get(data["entity_id"])
                if entry is None or entry["platform"] != domain:
                    raise ValueError("Entity not found")
                key = entry["unique_id"]
                store = {**self.automations, **self.yaml_automations} if domain == "automation" else self.scripts
                if key not in store:
                    raise ValueError("Entity not found")
                return {"config": copy.deepcopy(store[key])}
            case "config/device_registry/update":
                device = self.devices[data["device_id"]]
                for key in ("area_id", "name_by_user"):
                    if key in data:
                        device[key] = data[key]
                return copy.deepcopy(device)
        raise ValueError(f"Unbekannter Befehl {data['type']}")

    def _drop_device(self, device_id: str) -> None:
        self.devices.pop(device_id)
        for entity_id in [e for e, v in self.entities.items() if v["device_id"] == device_id]:
            del self.entities[entity_id]
            self.states.pop(entity_id, None)

    # REST ------------------------------------------------------------------------------------------------
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self._rest)

    def _rest(self, request: httpx.Request) -> httpx.Response:
        if request.headers.get("authorization") != f"Bearer {self.token}":
            return httpx.Response(401)
        path = request.url.path
        body = json.loads(request.content) if request.content else None
        if path == "/backups/new/partial" and request.url.host == "supervisor":
            assert body and body.get("homeassistant") is True
            slug = f"backup{len(self.backups) + 1}"
            self.backups.append(slug)
            return httpx.Response(200, json={"result": "ok", "data": {"slug": slug}})
        path = path.split("/api/", 1)[-1]
        parts = path.strip("/").split("/")
        match request.method, parts:
            case "GET", ["config", "config_entries", "entry"]:
                return httpx.Response(200, json=list(self.entries.values()))
            case "DELETE", ["config", "config_entries", "entry", entry_id]:
                if entry_id not in self.entries:
                    return httpx.Response(404, json={"message": "Invalid entry specified"})
                del self.entries[entry_id]
                for device_id in [d for d, v in self.devices.items() if v["config_entry_id"] == entry_id]:
                    self._drop_device(device_id)
                return httpx.Response(200, json={"require_restart": False})
            case "GET", ["config", "automation", "config", key]:
                if key not in self.automations:
                    return httpx.Response(404, json={"message": "Resource not found"})
                return httpx.Response(200, json=self.automations[key])
            case "POST", ["config", "automation", "config", key]:
                self.automations[key] = body
                return httpx.Response(200, json={"result": "ok"})
            case "GET", ["config", "script", "config", key]:
                if key not in self.scripts:
                    return httpx.Response(404, json={"message": "Resource not found"})
                return httpx.Response(200, json=self.scripts[key])
            case "POST", ["config", "script", "config", key]:
                self.scripts[key] = body
                return httpx.Response(200, json={"result": "ok"})
        return httpx.Response(404, json={"message": f"unbekannt: {request.method} {path}"})
