"""F15 – Gerät in Home Assistant austauschen, ohne Statistiken und Automationen zu verlieren.

Ablauf (verifiziert am HA-Core-Quellcode, siehe docs/01 F15):
- Statistiken hängen an der entity_id (statistic_id). Wird die alte Entität entfernt und die neue danach in die alte
  entity_id umbenannt, verweigert der Recorder nur das Verschieben der (kurzen) Historie der neuen Entität; neue
  Werte landen unter der alten statistic_id – die Statistik läuft weiter.
- Automationen mit entity_id laufen dadurch weiter. Geräte-Trigger/-Aktionen speichern device_id bzw. die
  Registry-ID der Entität (32 Hex-Zeichen); diese werden in UI-Automationen und -Skripten ersetzt.
- Shellys (WLAN oder Zigbee) müssen im Inventar sein; optional zieht die Kea-Reservierung mit um.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Any

from ..context import Context
from ..ha.client import HAConfigEntry, HADevice, HAEntity, HASession, HomeAssistantClient, HomeAssistantError
from ..jobs import Progress
from ..store import Device, now
from .common import ServiceError, noop_progress, step
from .reservation import move_reservation

log = logging.getLogger(__name__)

OPTIONAL_CATEGORIES = ("diagnostic", "config")  # dürfen ohne Partner entfallen
UNASSIGNED = "?"  # Vorschau: wichtige Entität noch ohne Partner („– bitte wählen –“)
CONFIG_FETCHES = 8  # gleichzeitige REST-Abfragen von Automationen/Skripten


@dataclass
class EntityMatch:
    old: HAEntity
    new: HAEntity | None
    candidates: list[HAEntity]
    dropped: bool = False  # in der Vorschau bewusst „entfällt“ gewählt
    optional: bool = False  # in der Vorschau als „nicht wichtig“ markiert (nur für diesen Austausch)

    @property
    def main(self) -> bool:
        """Hauptentität nach automatischer Einstufung: weder Diagnose/Konfiguration noch deaktiviert."""
        return _is_main(self.old)

    @property
    def required(self) -> bool:
        """Wichtige Entitäten brauchen einen Partner, sofern sie nicht bewusst entfallen. Hauptentitäten sind
        wichtig, außer sie wurden manuell als „nicht wichtig“ markiert; dann wie Diagnose-Entitäten."""
        return self.main and not self.optional


@dataclass(frozen=True)
class ConfigRef:
    kind: str  # automation | script
    key: str  # Konfigurations-ID bzw. Skript-Schlüssel
    entity_id: str
    hits: int  # Anzahl Verweise auf Geräte-ID bzw. Registry-IDs des alten Geräts


@dataclass
class ReplacementPlan:
    old: HADevice
    new: HADevice
    matches: list[EntityMatch]
    references: list[ConfigRef] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    old_inventory: Device | None = None
    new_inventory: Device | None = None
    old_entry: HAConfigEntry | None = None
    old_entry_devices: int = 0  # Geräte im Integrationseintrag des alten Geräts

    @property
    def missing(self) -> list[EntityMatch]:
        return [m for m in self.matches if m.required and m.new is None and not m.dropped]

    @property
    def dropped_required(self) -> list[EntityMatch]:
        """Wichtige Entitäten, die bewusst entfallen (Statistik endet, Automationen damit laufen nicht mehr)."""
        return [m for m in self.matches if m.required and m.new is None and m.dropped]

    @property
    def duplicate(self) -> bool:
        """Eine neue Entität ist mehreren alten zugeordnet (nur über geänderte Zuordnung möglich)."""
        chosen = [m.new.id for m in self.matches if m.new is not None]
        return len(chosen) != len(set(chosen))

    @property
    def startable(self) -> bool:
        """Ohne feste Hindernisse – Zuordnung und Einstufung „wichtig“ lassen sich im Browser noch ändern."""
        return not self.problems

    @property
    def compatible(self) -> bool:
        return self.startable and not self.missing and not self.duplicate

    @property
    def can_move_reservation(self) -> bool:
        return bool(
            self.old_inventory
            and self.new_inventory
            and self.old_inventory.connection != "zigbee"
            and self.new_inventory.connection != "zigbee"
        )


@dataclass
class ReplacementResult:
    renamed: dict[str, str] = field(default_factory=dict)  # neue entity_id -> übernommene (alte) entity_id
    updated_configs: list[str] = field(default_factory=list)
    removed_entities: list[str] = field(default_factory=list)
    backup: str | None = None
    reservation_ip: str | None = None


# Hilfen ----------------------------------------------------------------------------------------------------
def is_shelly(device: HADevice, entry: HAConfigEntry | None) -> bool:
    return (entry is not None and entry.domain == "shelly") or "shelly" in device.manufacturer.lower()


def inventory_device(ctx: Context, device: HADevice) -> Device | None:
    """Inventar-Eintrag zu einem HA-Gerät: über die MAC (WLAN) bzw. die IEEE-Adresse (Zigbee2MQTT)."""
    mac = device.mac()
    if mac:
        found = ctx.store.get_device(mac)
        if found:
            return found
    ieee = device.zigbee_ieee()
    return ctx.store.find_device(ieee=ieee) if ieee else None


def _is_main(e: HAEntity) -> bool:
    return e.entity_category not in OPTIONAL_CATEGORIES and e.disabled_by is None


def _signature(e: HAEntity) -> tuple[str, str | None, str | None]:
    return (e.domain, e.device_class, e.unit)


def _suffix(e: HAEntity) -> str:
    """Kanal-Teil der unique_id (z. B. 'switch:0' aus 'aabbcc-switch:0') für die Zuordnung."""
    for sep in ("-", "_"):
        if sep in e.unique_id:
            return e.unique_id.rsplit(sep, 1)[-1].lower()
    return ""


def _score(old: HAEntity, new: HAEntity) -> int:
    score = 0
    if old.translation_key and old.translation_key == new.translation_key:
        score += 4
    if _suffix(old) and _suffix(old) == _suffix(new):
        score += 2
    if old.original_name and old.original_name == new.original_name:
        score += 1
    if old.state_class == new.state_class:
        score += 1
    return score


def match_entities(
    old_entities: list[HAEntity],
    new_entities: list[HAEntity],
    overrides: dict[str, str] | None = None,
    optional: set[str] | None = None,
) -> list[EntityMatch]:
    """Ordnet jeder alten Entität eine neue mit gleicher Domäne, Geräteklasse und Einheit zu.

    Automatisch werden die am besten passenden Paare zuerst vergeben (Hauptentitäten vor Diagnose-Entitäten, dann
    Übereinstimmung nach `_score`), damit z. B. `…_device_energy` nicht `…_energie` den Partner wegnimmt.
    `overrides`: Registry-ID alt -> Registry-ID neu aus der Vorschau; '' = bewusst „entfällt“, `UNASSIGNED` = noch
    nicht zugeordnet (bleibt ohne Partner, wichtige sperren). Übrige Entitäten werden automatisch ergänzt.
    `optional`: Registry-IDs alter Entitäten, die manuell als „nicht wichtig“ markiert sind.
    """
    overrides = overrides or {}
    optional = optional or set()
    by_id = {e.id: e for e in new_entities}
    candidates = {o.id: [n for n in new_entities if _signature(n) == _signature(o)] for o in old_entities}
    chosen: dict[str, HAEntity | None] = {}
    for old in old_entities:
        if old.id in overrides:
            pick = by_id.get(overrides[old.id]) if overrides[old.id] else None
            chosen[old.id] = pick if pick in candidates[old.id] else None  # nur kompatible Partner zulassen
    used = {n.id for n in chosen.values() if n is not None}
    pairs = sorted(
        ((o, n) for o in old_entities if o.id not in chosen for n in candidates[o.id]),
        key=lambda p: (not _is_main(p[0]), -_score(*p), p[0].entity_id, p[1].entity_id),
    )
    for old, new in pairs:
        if old.id not in chosen and new.id not in used:
            chosen[old.id] = new
            used.add(new.id)
    matches = [
        EntityMatch(
            old,
            chosen.get(old.id),
            candidates[old.id],
            # „entfällt“ nur bewusst und nur wählbar, wo es Partner gäbe
            dropped=overrides.get(old.id) == "" and bool(candidates[old.id]),
            optional=old.id in optional,
        )
        for old in old_entities
    ]
    return sorted(matches, key=lambda m: m.old.entity_id)


def _replace_refs(node: Any, mapping: dict[str, str]) -> tuple[Any, int]:
    """Ersetzt Strings, die einer alten Geräte- bzw. Registry-ID entsprechen (rekursiv). Liefert (neu, Treffer)."""
    if isinstance(node, str):
        return (mapping[node], 1) if node in mapping else (node, 0)
    if isinstance(node, list):
        out, hits = [], 0
        for item in node:
            new, n = _replace_refs(item, mapping)
            out.append(new)
            hits += n
        return out, hits
    if isinstance(node, dict):
        result, hits = {}, 0
        for key, value in node.items():
            new, n = _replace_refs(value, mapping)
            result[key] = new
            hits += n
        return result, hits
    return node, 0


def _id_mapping(plan: ReplacementPlan) -> dict[str, str]:
    mapping = {plan.old.id: plan.new.id}
    mapping.update({m.old.id: m.new.id for m in plan.matches if m.new is not None})
    return mapping


async def _affected_configs(
    client: HomeAssistantClient, ha: HASession, entities: list[HAEntity], mapping: dict[str, str]
) -> list[tuple[ConfigRef, dict[str, Any]]]:
    """UI-verwaltete Automationen/Skripte mit Verweisen auf das alte Gerät: (Verweis, ersetzte Konfiguration).

    Gesucht wird über WebSocket (aus dem Speicher, ~5 ms je Konfiguration). Nur Treffer werden per REST geholt:
    REST liefert ausschließlich UI-verwaltete Konfigurationen (Datei automations.yaml/scripts.yaml), liest dafür
    aber bei jedem Aufruf die ganze Datei (~80 ms) – bei vielen Automationen sonst mehrere Sekunden."""
    wanted = [e for e in entities if e.platform == e.domain and e.domain in ("automation", "script")]
    hits_ws = []
    for e in wanted:
        config = await ha.entity_config(e.domain, e.entity_id)
        if config is not None and _replace_refs(config, mapping)[1]:
            hits_ws.append(e)
    found = []
    for kind, key, entity_id, config in await _configs(client, hits_ws):
        updated, hits = _replace_refs(config, mapping)
        if hits:
            found.append((ConfigRef(kind, key, entity_id, hits), updated))
    return found


async def _configs(ha: HomeAssistantClient, entities: list[HAEntity]) -> list[tuple[str, str, str, dict[str, Any]]]:
    """UI-verwaltete Automationen und Skripte: (Art, Schlüssel, entity_id, Konfiguration).

    Parallel abgefragt (höchstens `CONFIG_FETCHES` gleichzeitig) – nacheinander dauert das bei vielen
    Automationen mehrere Sekunden."""
    limit = asyncio.Semaphore(CONFIG_FETCHES)

    async def fetch(e: HAEntity) -> tuple[str, str, str, dict[str, Any]] | None:
        kind = e.domain
        async with limit:
            config = await (
                ha.automation_config(e.unique_id) if kind == "automation" else ha.script_config(e.unique_id)
            )
        return (kind, e.unique_id, e.entity_id, config) if config is not None else None

    wanted = [e for e in entities if e.platform == e.domain and e.domain in ("automation", "script")]
    async with ha.http_session():
        results = await asyncio.gather(*(fetch(e) for e in wanted))
    return [r for r in results if r is not None]


# Vorschau ----------------------------------------------------------------------------------------------------
async def list_devices(ctx: Context) -> list[HADevice]:
    """HA-Geräte für die Auswahl (ohne Dienst-/Untergeräte), nach Hersteller und Name sortiert."""
    async with ctx.ha().session() as ha:
        devices = await ha.devices()
    return sorted(devices, key=lambda d: (d.manufacturer.lower(), d.label.lower()))


async def plan_replacement(
    ctx: Context,
    old_id: str,
    new_id: str,
    overrides: dict[str, str] | None = None,
    optional: set[str] | None = None,
) -> ReplacementPlan:
    """Vorschau (nur lesend): Zuordnung der Entitäten, Kompatibilität, betroffene Automationen/Skripte."""
    with step("Austausch planen"):
        if old_id == new_id:
            raise ServiceError("Altes und neues Gerät sind identisch")
        client = ctx.ha()
        with step("Geräte und Entitäten aus Home Assistant lesen"):
            async with client.session() as ha:
                devices = {d.id: d for d in await ha.devices()}
                entities = await ha.entities()
            entries = {e.entry_id: e for e in await client.config_entries()}
        old, new = devices.get(old_id), devices.get(new_id)
        if old is None or new is None:
            raise ServiceError("Gerät in Home Assistant nicht gefunden – Liste neu laden")
        old_entities = [e for e in entities if e.device_id == old.id]
        new_entities = [e for e in entities if e.device_id == new.id]
        plan = ReplacementPlan(old, new, match_entities(old_entities, new_entities, overrides, optional))
        plan.old_entry = entries.get(old.config_entry_id or "")
        if plan.old_entry:
            plan.old_entry_devices = sum(1 for d in devices.values() if d.config_entry_id == plan.old_entry.entry_id)

        # Shellys müssen im Inventar sein
        for label, device in (("alte", old), ("neue", new)):
            entry = entries.get(device.config_entry_id or "")
            inv = inventory_device(ctx, device)
            if is_shelly(device, entry) and inv is None:
                plan.problems.append(
                    f"Das {label} Gerät „{device.label}“ ist ein Shelly, aber nicht im Inventar – zuerst übernehmen"
                )
            if label == "alte":
                plan.old_inventory = inv
            else:
                plan.new_inventory = inv
        if not old_entities:
            plan.problems.append(f"Das alte Gerät „{old.label}“ hat keine Entitäten")

        with step("Automationen und Skripte durchsuchen"):
            mapping = _id_mapping(plan) | {m.old.id: "" for m in plan.matches if m.new is None}
            async with client.session() as ha:
                plan.references = [ref for ref, _ in await _affected_configs(client, ha, entities, mapping)]
        return plan


# Ausführen ---------------------------------------------------------------------------------------------------
async def replace_device(
    ctx: Context,
    old_id: str,
    new_id: str,
    overrides: dict[str, str] | None = None,
    optional: set[str] | None = None,
    *,
    move_ip: bool = False,
    backup: bool = True,
    progress: Progress = noop_progress,
) -> ReplacementResult:
    """Tauscht das Gerät aus. Plant neu (Stand kann sich seit der Vorschau geändert haben) und bricht ab, wenn
    die Geräte nicht kompatibel sind."""
    plan = await plan_replacement(ctx, old_id, new_id, overrides, optional)
    if not plan.compatible:
        reasons = plan.problems + [f"{m.old.entity_id} hat keinen Partner" for m in plan.missing]
        if plan.duplicate:
            reasons.append("Eine neue Entität ist mehreren alten zugeordnet")
        raise ServiceError("Austausch nicht möglich: " + "; ".join(reasons))
    result = ReplacementResult()
    client = ctx.ha()
    with step(f"Gerät {plan.old.label} durch {plan.new.label} ersetzen"):
        if backup and client.supervisor:
            with step("Backup von Home Assistant anlegen"):
                result.backup = await client.create_backup(f"Device Manager: vor Austausch {plan.old.label}")
            progress(f"Backup angelegt ({result.backup})")
        elif backup:
            progress("Hinweis: Lokal ohne Supervisor kein automatisches Backup – vorher selbst sichern")

        mapping = _id_mapping(plan)
        async with client.session() as ha:
            entities = await ha.entities()
            with step("Automationen und Skripte umstellen"):
                for ref, updated in await _affected_configs(client, ha, entities, mapping):
                    if ref.kind == "automation":
                        await client.save_automation(ref.key, updated)
                    else:
                        await client.save_script(ref.key, updated)
                    result.updated_configs.append(ref.entity_id)
                    progress(f"{ref.entity_id}: {ref.hits} Verweis(e) auf das neue Gerät umgestellt")

            await _remove_old_device(client, ha, plan, result, progress)
            await _take_over_entities(ha, plan, result, progress)
            await _copy_device_settings(ha, plan, progress)

        if move_ip:
            if not plan.can_move_reservation:
                raise ServiceError("Reservierung umziehen geht nur, wenn beide Geräte per WLAN im Inventar sind")
            assert plan.old_inventory and plan.new_inventory
            res = await move_reservation(ctx, plan.old_inventory, plan.new_inventory, progress)
            result.reservation_ip = res.ip
            progress("Hinweis: HTTPS-Zertifikat für das neue Gerät in den Gerätedetails neu ausstellen")
        elif plan.old_inventory is not None:
            ctx.store.delete_device(plan.old_inventory.key)
            progress(f"Altes Gerät {plan.old_inventory.key} aus dem Inventar entfernt")

    ctx.store.log_action(
        plan.new_inventory.key if plan.new_inventory else None,
        "Gerät ausgetauscht",
        "ok",
        f"{plan.old.label} → {plan.new.label}: {len(result.renamed)} Entität(en), "
        f"{len(result.updated_configs)} Automation(en)/Skript(e) – {now()}",
    )
    progress(
        "Austausch abgeschlossen. Statistiken laufen unter den bisherigen entity_ids weiter; Werte des neuen Geräts "
        "vor dem Austausch sind nicht enthalten."
    )
    return result


async def _remove_old_device(
    client: HomeAssistantClient, ha: HASession, plan: ReplacementPlan, result: ReplacementResult, progress: Progress
) -> None:
    with step(f"Altes Gerät {plan.old.label} aus Home Assistant entfernen"):
        entry = plan.old_entry
        if entry is not None and plan.old_entry_devices == 1:
            # z. B. Shelly: ein Integrationseintrag je Gerät -> Eintrag löschen entfernt Gerät und Entitäten
            await client.delete_config_entry(entry.entry_id)
            progress(f"Integrationseintrag „{entry.title}“ ({entry.domain}) des alten Geräts gelöscht")
        else:
            try:
                await ha.command("config/device_registry/remove", device_id=plan.old.id)
            except HomeAssistantError as exc:
                raise ServiceError(
                    f"Altes Gerät „{plan.old.label}“ lässt sich in Home Assistant nicht entfernen ({exc}). Bitte "
                    "zuerst in der zuständigen Integration löschen (z. B. in Zigbee2MQTT) und den Austausch "
                    "erneut starten – Automationen sind bereits umgestellt."
                ) from exc
            progress(f"Gerät „{plan.old.label}“ aus Home Assistant entfernt")
        # Verbliebene Entitäten (z. B. verwaiste) freigeben, damit ihre entity_ids übernommen werden können
        remaining = {e.entity_id for e in await ha.entities() if e.device_id == plan.old.id}
        for match in plan.matches:
            if match.old.entity_id in remaining:
                await ha.command("config/entity_registry/remove", entity_id=match.old.entity_id)
            result.removed_entities.append(match.old.entity_id)


async def _take_over_entities(
    ha: HASession, plan: ReplacementPlan, result: ReplacementResult, progress: Progress
) -> None:
    with step("Entitäten übernehmen"):
        for match in plan.matches:
            if match.new is None:
                progress(f"{match.old.entity_id}: kein Partner, entfällt")
                continue
            params: dict[str, Any] = {"entity_id": match.new.entity_id, "new_entity_id": match.old.entity_id}
            for key in ("name", "icon", "area_id"):
                value = getattr(match.old, key)
                if value is not None:
                    params[key] = value
            with step(f"{match.new.entity_id} → {match.old.entity_id}"):
                await ha.command("config/entity_registry/update", **params)
            result.renamed[match.new.entity_id] = match.old.entity_id
            progress(f"{match.new.entity_id} heißt jetzt {match.old.entity_id}")


async def _copy_device_settings(ha: HASession, plan: ReplacementPlan, progress: Progress) -> None:
    params: dict[str, Any] = {}
    if plan.old.area_id and plan.old.area_id != plan.new.area_id:
        params["area_id"] = plan.old.area_id
    if plan.old.name_by_user:
        params["name_by_user"] = plan.old.name_by_user
    if params:
        with step("Bereich und Namen übernehmen"):
            await ha.command("config/device_registry/update", device_id=plan.new.id, **params)
        progress("Bereich bzw. Name des alten Geräts übernommen")
