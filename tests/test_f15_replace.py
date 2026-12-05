"""F15 – Gerät in Home Assistant austauschen: Statistiken und Automationen bleiben erhalten."""

import logging
import re
import time

import pytest
from fastapi.testclient import TestClient

from device_manager.ha.client import HomeAssistantClient
from device_manager.services import replace
from device_manager.services.common import ServiceError
from device_manager.store import Device
from device_manager.web.app import create_app
from tests.conftest import shelly
from tests.simulators.ha_sim import HASim

HTMX = {"HX-Request": "true"}


def plug_entities(prefix: str, uid: str, *, power: bool = True) -> list[dict]:
    """Entitäten wie die Shelly-Integration sie für einen Plug anlegt."""
    entities = [
        {"entity_id": f"switch.{prefix}", "unique_id": f"{uid}-switch:0", "translation_key": None},
        {
            "entity_id": f"sensor.{prefix}_energy",
            "unique_id": f"{uid}-switch:0-energy",
            "device_class": "energy",
            "unit": "kWh",
            "state_class": "total_increasing",
            "translation_key": "energy",
        },
        {
            "entity_id": f"sensor.{prefix}_rssi",
            "unique_id": f"{uid}-wifi-rssi",
            "device_class": "signal_strength",
            "unit": "dBm",
            "entity_category": "diagnostic",
        },
    ]
    if power:
        entities.append(
            {
                "entity_id": f"sensor.{prefix}_power",
                "unique_id": f"{uid}-switch:0-power",
                "device_class": "power",
                "unit": "W",
                "state_class": "measurement",
                "translation_key": "power",
            }
        )
    return entities


def inventory(ctx, mac: str, name: str, ip: str = "192.168.10.50") -> Device:
    return ctx.store.upsert_device(
        Device(
            key=mac,
            mac=mac,
            device_id=f"shellyplugmg3-{mac.replace(':', '')}",
            name=name,
            hostname=name.lower(),
            ip=ip,
            auth_mode="device",
        )
    )


def setup_plugs(ctx, ha: HASim, *, new_power: bool = True) -> tuple[str, str]:
    inventory(ctx, "aa:aa:aa:00:00:01", "Kueche")
    inventory(ctx, "aa:aa:aa:00:00:02", "Kueche-neu", ip="192.168.10.51")
    old = ha.add_device(
        "Kueche",
        "Shelly",
        "Plug M Gen3",
        plug_entities("kueche", "aaaaaa000001"),
        mac="aa:aa:aa:00:00:01",
        area_id="kitchen",
    )
    new = ha.add_device(
        "shellyplugmg3-aaaaaa000002",
        "Shelly",
        "Plug M Gen3",
        plug_entities("shellyplugmg3_aaaaaa000002", "aaaaaa000002", power=new_power),
        mac="aa:aa:aa:00:00:02",
    )
    return old, new


async def test_plan_matches_entities_and_finds_references(ctx, ha):
    old, new = setup_plugs(ctx, ha)
    ha.add_automation(
        "1001",
        "licht_per_geraet",
        {
            "triggers": [
                {
                    "platform": "device",
                    "device_id": old,
                    "domain": "switch",
                    "type": "turned_on",
                    "entity_id": ha.reg_id("switch.kueche"),
                }
            ],
            "actions": [],
        },
    )
    ha.add_automation("1002", "licht_per_entity", {"triggers": [{"trigger": "state", "entity_id": "switch.kueche"}]})
    # YAML-Paket mit Geräte-Verweis: per WebSocket sichtbar, aber nicht per REST änderbar -> nicht aufgeführt
    ha.add_yaml_automation("1003", "yaml_paket", {"triggers": [{"platform": "device", "device_id": old}]})
    ha.commands.clear()
    plan = await replace.plan_replacement(ctx, old, new)
    assert ha.commands.count("automation/config") == 3  # gesucht wird über WebSocket

    pairs = {m.old.entity_id: m.new.entity_id if m.new else None for m in plan.matches}
    assert pairs == {
        "switch.kueche": "switch.shellyplugmg3_aaaaaa000002",
        "sensor.kueche_energy": "sensor.shellyplugmg3_aaaaaa000002_energy",
        "sensor.kueche_power": "sensor.shellyplugmg3_aaaaaa000002_power",
        "sensor.kueche_rssi": "sensor.shellyplugmg3_aaaaaa000002_rssi",
    }
    assert plan.compatible and plan.can_move_reservation
    assert [(r.entity_id, r.hits) for r in plan.references] == [("automation.licht_per_geraet", 2)]


async def test_incompatible_when_main_entity_has_no_partner(ctx, ha):
    old, new = setup_plugs(ctx, ha, new_power=False)
    plan = await replace.plan_replacement(ctx, old, new)
    assert not plan.compatible and [m.old.entity_id for m in plan.missing] == ["sensor.kueche_power"]
    with pytest.raises(ServiceError, match="sensor.kueche_power hat keinen Partner"):
        await replace.replace_device(ctx, old, new)
    assert old in ha.devices  # nichts verändert


async def test_main_entity_marked_optional_allows_replacement(ctx, ha):
    """Manuell „nicht wichtig“: Hauptentität ohne Partner sperrt nicht und entfällt ohne Warnung (wie Diagnose)."""
    old, new = setup_plugs(ctx, ha, new_power=False)
    matches = (await replace.plan_replacement(ctx, old, new)).matches
    power = next(m.old for m in matches if m.old.entity_id == "sensor.kueche_power")
    plan = await replace.plan_replacement(ctx, old, new, optional={power.id})
    match = next(m for m in plan.matches if m.old.id == power.id)
    assert match.main and not match.required and plan.compatible and not plan.dropped_required
    await replace.replace_device(ctx, old, new, optional={power.id}, backup=False)
    assert old not in ha.devices and ha.entities["switch.kueche"]["device_id"] == new
    assert "sensor.kueche_power" not in ha.entities


def setup_energy_plugs(ctx, ha: HASim) -> tuple[str, str]:
    """Altes Gerät mit drei Energiezählern (Geräte-, Bezugs-, Einspeiseenergie), neues nur mit zweien."""

    def energy(entity_id: str, unique_id: str, key: str | None) -> dict:
        return {
            "entity_id": entity_id,
            "unique_id": unique_id,
            "device_class": "energy",
            "unit": "kWh",
            "state_class": "total_increasing",
            "translation_key": key,
        }

    inventory(ctx, "aa:aa:aa:00:00:01", "Display")
    inventory(ctx, "aa:aa:aa:00:00:02", "Garten", ip="192.168.10.51")
    old_entities = [
        energy("sensor.display_device_energy", "aaaaaa000001-device-energy", None),
        energy("sensor.display_energie", "aaaaaa000001-switch:0-energy", "energy"),
        energy("sensor.display_energieeinspeisung", "aaaaaa000001-switch:0-ret_energy", "returned_energy"),
    ]
    new_entities = [
        energy("sensor.garten_energie", "aaaaaa000002-switch:0-energy", "energy"),
        energy("sensor.garten_energieeinspeisung", "aaaaaa000002-switch:0-ret_energy", "returned_energy"),
    ]
    old = ha.add_device("Display", "Shelly", "Plug M Gen3", old_entities, mac="aa:aa:aa:00:00:01")
    new = ha.add_device("Garten", "Shelly", "Outdoor Plug S", new_entities, mac="aa:aa:aa:00:00:02")
    return old, new


async def test_best_pairs_matched_first(ctx, ha):
    """Beste Paare zuerst: „device_energy“ (alphabetisch vorn) nimmt „energie“ nicht den Partner weg; ohne freien
    Partner bleibt es unzugeordnet (sperrt) statt still zu entfallen."""
    old, new = setup_energy_plugs(ctx, ha)
    plan = await replace.plan_replacement(ctx, old, new)
    mapping = {m.old.entity_id: m.new.entity_id if m.new else None for m in plan.matches}
    assert mapping == {
        "sensor.display_device_energy": None,
        "sensor.display_energie": "sensor.garten_energie",
        "sensor.display_energieeinspeisung": "sensor.garten_energieeinspeisung",
    }
    assert [m.old.entity_id for m in plan.missing] == ["sensor.display_device_energy"]


async def test_unassigned_from_preview_stays_without_partner(ctx, ha):
    """„– bitte wählen –“ (UNASSIGNED) aus der Vorschau wird nicht automatisch ergänzt, auch wenn ein Partner frei
    wäre; „nicht wichtig“ macht den Austausch möglich."""
    old, new = setup_energy_plugs(ctx, ha)
    plan = await replace.plan_replacement(ctx, old, new)
    ids = {m.old.entity_id: m for m in plan.matches}
    device, energie, ret = (ids[f"sensor.display_{s}"] for s in ("device_energy", "energie", "energieeinspeisung"))
    overrides = {device.old.id: replace.UNASSIGNED, energie.old.id: energie.new.id, ret.old.id: ""}  # frei: Einspeisung
    plan = await replace.plan_replacement(ctx, old, new, overrides)
    assert next(m for m in plan.matches if m.old.id == device.old.id).new is None and not plan.compatible
    plan = await replace.plan_replacement(ctx, old, new, overrides, optional={device.old.id})
    assert plan.compatible and [m.old.entity_id for m in plan.dropped_required] == ["sensor.display_energieeinspeisung"]


def test_preview_offers_choice_for_unassigned(client, ctx, ha):
    old, new = setup_energy_plugs(ctx, ha)
    preview = client.post("/replace/preview", data={"old": old, "new": new}).text
    row = next(r for r in preview.split("<tr") if "sensor.display_device_energy<" in r)
    assert '<option value="?" selected hidden>– bitte wählen –</option>' in row and "missing" in row
    assert re.search(r'<option value=""\s*>– entfällt –', row)
    assert 'class="visually-hidden" name="important"' in row  # Abzeichen „wichtig“ ist der Schalter


async def test_shelly_must_be_in_inventory(ctx, ha):
    old = ha.add_device("Alt", "Shelly", "Plug", plug_entities("alt", "bbbbbb000001"), mac="bb:bb:bb:00:00:01")
    new = ha.add_device("Neu", "Shelly", "Plug", plug_entities("neu", "bbbbbb000002"), mac="bb:bb:bb:00:00:02")
    plan = await replace.plan_replacement(ctx, old, new)
    assert not plan.compatible
    assert any("„Alt“ ist ein Shelly, aber nicht im Inventar" in p for p in plan.problems)
    assert any("„Neu“ ist ein Shelly, aber nicht im Inventar" in p for p in plan.problems)


async def test_replace_keeps_statistics_and_rewrites_automations(ctx, ha, caplog):
    caplog.set_level(logging.DEBUG)
    old, new = setup_plugs(ctx, ha)
    ha.record("sensor.kueche_energy", 1.0)
    ha.record("sensor.kueche_energy", 2.0)
    ha.record("sensor.shellyplugmg3_aaaaaa000002_energy", 0.1)  # kurz vor dem Austausch gesammelt
    switch_reg = ha.reg_id("switch.kueche")
    new_switch_reg = ha.reg_id("switch.shellyplugmg3_aaaaaa000002")
    ha.add_automation(
        "1001",
        "licht_per_geraet",
        {
            "triggers": [
                {
                    "platform": "device",
                    "device_id": old,
                    "domain": "switch",
                    "type": "turned_on",
                    "entity_id": switch_reg,
                }
            ],
            "actions": [{"action": "light.turn_on", "target": {"device_id": [old]}}],
        },
    )
    ha.add_automation("1002", "licht_per_entity", {"triggers": [{"trigger": "state", "entity_id": "switch.kueche"}]})
    ha.add_script(
        "nacht", {"sequence": [{"device_id": old, "domain": "switch", "entity_id": switch_reg, "type": "turn_off"}]}
    )
    ha.statistics["sensor.kueche_power"] = [5.0]

    messages: list[str] = []
    result = await replace.replace_device(ctx, old, new, progress=messages.append)

    # Altes Gerät samt Integrationseintrag weg, neue Entitäten unter den alten entity_ids
    assert old not in ha.devices and len(ha.entries) == 1
    assert ha.entities["switch.kueche"]["device_id"] == new
    assert ha.entities["switch.kueche"]["id"] == new_switch_reg  # Registry-ID bleibt
    assert "switch.shellyplugmg3_aaaaaa000002" not in ha.entities
    assert result.renamed["sensor.shellyplugmg3_aaaaaa000002_energy"] == "sensor.kueche_energy"
    assert ha.devices[new]["area_id"] == "kitchen"  # Bereich übernommen

    # Statistik läuft unter der alten statistic_id weiter
    ha.record("sensor.kueche_energy", 3.0)
    assert ha.statistics["sensor.kueche_energy"] == [1.0, 2.0, 3.0]

    # Geräte-Verweise umgestellt, entity_id-Automation unverändert
    auto = ha.automations["1001"]
    assert auto["triggers"][0]["device_id"] == new and auto["triggers"][0]["entity_id"] == new_switch_reg
    assert auto["actions"][0]["target"]["device_id"] == [new]
    assert ha.automations["1002"]["triggers"][0]["entity_id"] == "switch.kueche"
    assert ha.scripts["nacht"]["sequence"][0]["device_id"] == new
    assert sorted(result.updated_configs) == ["automation.licht_per_geraet", "script.nacht"]

    # Inventar: altes Gerät entfernt; lokal kein Backup, aber Hinweis
    assert ctx.store.get_device("aa:aa:aa:00:00:01") is None
    assert any("kein automatisches Backup" in m for m in messages)
    assert ha.backups == []
    assert ha.token not in caplog.text  # Token nie im Log


async def test_override_mapping(ctx, ha):
    old, new = setup_plugs(ctx, ha)
    plan = await replace.plan_replacement(ctx, old, new)
    rssi = next(m for m in plan.matches if m.old.entity_id == "sensor.kueche_rssi")
    plan = await replace.plan_replacement(ctx, old, new, {rssi.old.id: ""})  # optionale Entität entfällt
    assert next(m for m in plan.matches if m.old.entity_id == "sensor.kueche_rssi").new is None
    assert plan.compatible
    await replace.replace_device(ctx, old, new, {rssi.old.id: ""})
    assert "sensor.shellyplugmg3_aaaaaa000002_rssi" in ha.entities  # nicht umbenannt


async def test_important_entity_can_be_dropped_deliberately(ctx, ha):
    old, new = setup_plugs(ctx, ha)
    plan = await replace.plan_replacement(ctx, old, new)
    power = next(m for m in plan.matches if m.old.entity_id == "sensor.kueche_power")
    assert power.required and power.new is not None
    plan = await replace.plan_replacement(ctx, old, new, {power.old.id: ""})  # wichtig, bewusst „entfällt“
    assert plan.compatible and not plan.missing
    assert [m.old.entity_id for m in plan.dropped_required] == ["sensor.kueche_power"]
    await replace.replace_device(ctx, old, new, {power.old.id: ""})
    assert "sensor.kueche_power" not in ha.entities and "switch.kueche" in ha.entities


def test_preview_marks_important_entities_and_offers_drop(client, ctx, ha):
    old, new = setup_plugs(ctx, ha)
    preview = client.post("/replace/preview", data={"old": old, "new": new}).text
    rows = preview.split("<tr")[2:]
    important = [r for r in rows if 'class="important' in r]
    assert important and all(">wichtig<" in r and "– entfällt –" in r for r in important)
    assert "optional" not in preview  # Spalte Art: nur Typ und Einheit
    power_id = next(r.split('name="map:')[1].split('"')[0] for r in important if "sensor.kueche_power" in r)
    preview = client.post("/replace/preview", data={"old": old, "new": new, f"map:{power_id}": ""}).text
    assert "wichtige Entität(en) entfallen" in preview and "Austausch starten" in preview


async def test_other_manufacturer_in_shared_entry(ctx, ha):
    """Zigbee-Steckdose eines anderen Herstellers (ein Integrationseintrag für viele Geräte) -> Shelly."""
    z2m = ha.add_entry("mqtt", "Mosquitto")
    ha.add_device("Anderes", "IKEA", "TRADFRI", [], entry_id=z2m, domain="mqtt", ieee="0x01")
    old = ha.add_device(
        "Steckdose",
        "IKEA",
        "TRADFRI control outlet",
        [
            {"entity_id": "switch.steckdose", "unique_id": "0xabc_switch_zigbee2mqtt", "platform": "mqtt"},
        ],
        entry_id=z2m,
        domain="mqtt",
        ieee="0xabc",
    )
    inventory(ctx, "aa:aa:aa:00:00:02", "Neu")
    new = ha.add_device("Neu", "Shelly", "Plug", plug_entities("neu", "aaaaaa000002"), mac="aa:aa:aa:00:00:02")
    plan = await replace.plan_replacement(ctx, old, new)
    assert plan.compatible and not plan.can_move_reservation
    await replace.replace_device(ctx, old, new)
    assert old not in ha.devices and z2m in ha.entries  # nur das Gerät entfernt, nicht der Eintrag
    assert ha.entities["switch.steckdose"]["device_id"] == new
    assert "config/device_registry/remove" in ha.commands


async def test_device_removal_refused_by_integration(ctx, ha):
    entry = ha.add_entry("zha", "ZHA", supports_remove_device=False)
    ha.add_device("Anderes", "IKEA", "X", [], entry_id=entry, domain="zha")
    old = ha.add_device(
        "Alt", "IKEA", "X", [{"entity_id": "switch.alt", "unique_id": "a"}], entry_id=entry, domain="zha"
    )
    new = ha.add_device(
        "Neu", "IKEA", "X", [{"entity_id": "switch.neu", "unique_id": "b"}], entry_id=entry, domain="zha"
    )
    with pytest.raises(ServiceError, match="lässt sich in Home Assistant nicht entfernen"):
        await replace.replace_device(ctx, old, new)
    assert "switch.alt" in ha.entities and "switch.neu" in ha.entities  # nichts umbenannt


async def test_backup_via_supervisor(ctx, ha):
    old, new = setup_plugs(ctx, ha)
    ctx.supervisor_token = ha.token
    assert ctx.ha().supervisor and ctx.ha().ws_url == "ws://supervisor/core/websocket"
    result = await replace.replace_device(ctx, old, new, backup=True)
    assert result.backup == "backup1" and ha.backups == ["backup1"]


async def test_move_reservation_to_new_device(ctx, ha, network, opnsense):
    """Kea-Reservierung (IP, Hostname) zieht auf die MAC des neuen Geräts; es startet neu und bekommt die IP."""
    old_sim = shelly(network, mac="AAAAAA000001", ip="192.168.10.100")
    new_sim = shelly(network, mac="AAAAAA000002", ip="192.168.10.60")
    old_sim.online = False  # kaputt
    subnet = next(iter(opnsense.subnets))
    opnsense.reservations["r-old"] = {
        "subnet": subnet,
        "ip_address": "192.168.10.100",
        "hw_address": "aa:aa:aa:00:00:01",
        "hostname": "Kueche",
        "description": "Shelly",
    }
    opnsense.reservations["r-new"] = {
        "subnet": subnet,
        "ip_address": "192.168.10.105",
        "hw_address": "aa:aa:aa:00:00:02",
        "hostname": "x",
        "description": "Shelly",
    }
    inventory(ctx, "aa:aa:aa:00:00:01", "Kueche", ip="192.168.10.100")
    inventory(ctx, "aa:aa:aa:00:00:02", "Neu", ip="192.168.10.60")
    old = ha.add_device("Kueche", "Shelly", "Plug", plug_entities("kueche", "aaaaaa000001"), mac="aa:aa:aa:00:00:01")
    new = ha.add_device("Neu", "Shelly", "Plug", plug_entities("neu", "aaaaaa000002"), mac="aa:aa:aa:00:00:02")

    result = await replace.replace_device(ctx, old, new, move_ip=True)
    assert result.reservation_ip == "192.168.10.100"
    assert "r-new" not in opnsense.reservations
    assert opnsense.reservations["r-old"]["hw_address"] == "aa:aa:aa:00:00:02"
    assert new_sim.ip == "192.168.10.100"
    device = ctx.store.get_device("aa:aa:aa:00:00:02")
    assert (device.ip, device.name, device.hostname) == ("192.168.10.100", "Kueche", "kueche")
    assert ctx.store.get_device("aa:aa:aa:00:00:01") is None


async def test_ha_auth_rejected(ctx, ha):
    ctx.settings = ctx.settings.model_copy(update={"ha_token": type(ctx.settings.ha_token)("falsch")})
    with pytest.raises(Exception, match="Anmeldung abgelehnt"):
        await replace.list_devices(ctx)


def test_local_urls():
    client = HomeAssistantClient.from_url("https://ha.example:8123", "t")
    assert (client.ws_url, client.rest_url) == ("wss://ha.example:8123/api/websocket", "https://ha.example:8123/api")
    assert HomeAssistantClient.from_url("http://ha:8123/", "t").ws_url == "ws://ha:8123/api/websocket"


# Oberfläche -------------------------------------------------------------------------------------------------
@pytest.fixture
def client(ctx):
    with TestClient(create_app(ctx.settings, ctx), headers=HTMX) as c:
        yield c


def test_replace_page_preview_and_run(client, ctx, ha):
    old, new = setup_plugs(ctx, ha)
    page = client.get("/replace?mac=aa:aa:aa:00:00:01").text
    assert 'href="replace"' in page and f'<option value="{old}" selected>' in page
    assert '<optgroup label="Shelly">' in page
    # Suchfeld je Auswahl (Filter in forms.js), ohne name -> wird nicht mitgeschickt
    for field in ("old", "new"):
        assert f'data-filter-select="replace-{field}"' in page
        assert f'<select id="replace-{field}" name="{field}"' in page
    assert 'name="search"' not in page

    preview = client.post("/replace/preview", data={"old": old, "new": new}).text
    assert "switch.kueche" in preview and "Austausch starten" in preview and 'name="move_ip"' in preview
    assert "disabled" in preview[preview.index('name="backup"') :][:120]  # lokal kein Backup

    html = client.post("/replace/run", data={"old": old, "new": new, "move_ip": ""}).text
    job_id = int(re.search(r'id="job-(\d+)"', html).group(1))
    for _ in range(500):
        job = client.get(f"/api/jobs/{job_id}").json()
        if job["status"] != "running":
            break
        time.sleep(0.01)
    assert job["status"] == "ok", job["error"]
    assert ha.entities["switch.kueche"]["device_id"] == new


def test_mapping_change_checked_in_browser(client, ctx, ha):
    """Eine geänderte Zuordnung lädt die Vorschau nicht neu (keine verzögerte Aktualisierung): forms.js prüft sie im
    Browser; Hinweise und Start-Button tragen die Markierungen dafür."""
    old, new = setup_plugs(ctx, ha)
    html = client.post("/replace/preview", data={"old": old, "new": new}).text
    form = html[html.index('<form id="replace-mapping"') :].split(">", 1)[0]
    assert "data-mapping" in form and "hx-post" not in form and "hx-trigger" not in form
    assert "data-required" in html and "data-run-button" in html and "data-run-blocked" in html
    assert re.search(r"data-mapping-dropped[^>]*hidden", html)  # nichts entfällt
    assert re.search(r"data-mapping-duplicate[^>]*hidden", html)


def setup_two_switches(ctx, ha: HASim) -> tuple[str, str]:
    """Zwei Geräte mit je zwei Schaltern: beide Schalter des neuen Geräts passen zu beiden des alten."""

    def switches(prefix: str, uid: str) -> list[dict]:
        return [{"entity_id": f"switch.{prefix}_{n}", "unique_id": f"{uid}-switch:{n}"} for n in (0, 1)]

    inventory(ctx, "aa:aa:aa:00:00:01", "Flur")
    inventory(ctx, "aa:aa:aa:00:00:02", "Flur-neu", ip="192.168.10.51")
    old = ha.add_device("Flur", "Shelly", "2PM", switches("flur", "aaaaaa000001"), mac="aa:aa:aa:00:00:01")
    new = ha.add_device("Flur-neu", "Shelly", "2PM", switches("flur_neu", "aaaaaa000002"), mac="aa:aa:aa:00:00:02")
    return old, new


def test_duplicate_mapping_can_be_resolved_in_browser(client, ctx, ha):
    """Doppelte Zuordnung vom Server: Meldung und Start-Button sind die Elemente, die forms.js umschaltet (kein fester
    Fehlertext, der nach dem Auflösen stehen bliebe)."""
    old, new = setup_two_switches(ctx, ha)
    html = client.post("/replace/preview", data={"old": old, "new": new}).text
    (first, body), (second, _) = re.findall(r'<select name="(map:[^"]+)"[^>]*>(.*?)</select>', html, re.S)
    value = re.search(r'<option value="([^"]+)"', body).group(1)
    html = client.post("/replace/preview", data={"old": old, "new": new, first: value, second: value}).text
    assert html.count("mehreren alten zugeordnet") == 1
    assert not re.search(r"data-mapping-duplicate[^>]*hidden", html)
    assert "data-run-button hidden disabled" in html


async def test_duplicate_mapping_rejected_on_run(ctx, ha):
    old, new = setup_two_switches(ctx, ha)
    plan = await replace.plan_replacement(ctx, old, new)
    a, b = plan.matches
    overrides = {a.old.id: a.new.id, b.old.id: a.new.id}
    assert (await replace.plan_replacement(ctx, old, new, overrides)).duplicate
    with pytest.raises(ServiceError, match="mehreren alten zugeordnet"):
        await replace.replace_device(ctx, old, new, overrides, backup=False)


def test_mapping_change_keeps_earlier_drop(client, ctx, ha):
    """Vorschau mit allen Feldern wie aus dem Browser: „entfällt“ bleibt erhalten und wird als Hinweis gezählt."""

    def selected(html: str) -> dict[str, str]:
        found = re.findall(r'<select name="(map:[^"]+)"[^>]*>(.*?)</select>', html, re.S)
        return {
            n: (re.search(r'<option value="([^"]*)"[^>]*selected', b) or re.search("()", "")).group(1) for n, b in found
        }

    old, new = setup_plugs(ctx, ha)
    html = client.post("/replace/preview", data={"old": old, "new": new}).text
    first, second = list(selected(html))[:2]
    form = {"old": old, "new": new, **selected(html), first: "", second: ""}
    html = client.post("/replace/preview", data=form).text
    result = selected(html)
    assert result[first] == "" and result[second] == ""
    assert re.search(r"data-mapping-dropped[^>]*>\s*<span data-count>\d+</span>", html)


def test_replace_page_without_home_assistant(client, ctx):
    ctx.settings = ctx.settings.model_copy(update={"ha_url": ""})
    page = client.get("/replace").text
    assert "Home Assistant ist nicht verbunden" in page


def test_preview_shows_incompatibility(client, ctx, ha):
    old, new = setup_plugs(ctx, ha, new_power=False)
    preview = client.post("/replace/preview", data={"old": old, "new": new}).text
    # Kein fester Fehlertext: Meldung und gesperrter Button werden in forms.js umgeschaltet („wichtig“ abwählbar)
    assert re.search(r"data-mapping-missing[^>]*>Nicht kompatibel", preview)
    assert "data-run-button hidden disabled" in preview
    for checkbox in re.findall(r'<input type="checkbox" name="important"[^>]*>', preview):
        assert "checked" in checkbox  # alle Hauptentitäten zunächst wichtig
    assert preview.count('name="judged"') == preview.count('name="important"') == 3  # switch, energy, power


def test_preview_with_entity_marked_optional(client, ctx, ha):
    """Kästchen „wichtig“ abgewählt (eingestuft, aber nicht wichtig): Vorschau kompatibel, Start läuft durch."""
    old, new = setup_plugs(ctx, ha, new_power=False)
    preview = client.post("/replace/preview", data={"old": old, "new": new}).text
    judged = re.findall(r'name="judged" value="([^"]+)"', preview)
    row = next(r for r in preview.split("<tr") if "sensor.kueche_power<" in r)
    power = re.search(r'name="judged" value="([^"]+)"', row).group(1)
    form = {"old": old, "new": new, "judged": judged, "important": [j for j in judged if j != power]}
    preview = client.post("/replace/preview", data=form).text
    assert re.search(r"data-mapping-missing[^>]*hidden", preview) and "data-run-button hx-post" in preview
    html = client.post("/replace/run", data=form).text
    job_id = int(re.search(r'id="job-(\d+)"', html).group(1))
    for _ in range(500):
        job = client.get(f"/api/jobs/{job_id}").json()
        if job["status"] != "running":
            break
        time.sleep(0.01)
    assert job["status"] == "ok", job["error"]


def test_device_page_links_to_replace(client, ctx):
    inventory(ctx, "aa:aa:aa:00:00:01", "Kueche")
    page = client.get("/devices/aa:aa:aa:00:00:01").text
    assert 'href="replace?mac=aa%3Aaa%3Aaa%3A00%3A00%3A01"' in page
