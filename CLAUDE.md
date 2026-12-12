# CLAUDE.md – Device Manager

## Projektziel
Device Manager (bis 0.3.x „Shelly Manager“): Geräteverwaltung im Heimnetz, später auch herstellerunabhängige Funktionen
(z. B. Gerät austauschen). Bisher: Verwaltung von Shelly-Geräten (Gen2/3/4): übernehmen, DHCP-Reservierung in OPNsense (Kea), Firmware-Updates,
HTTPS-Zertifikate (OPNsense-CA → Shelly), Gen4-Zigbee-Geräte per Zigbee2MQTT kurz ins WLAN holen, um sie zu aktualisieren.
Läuft lokal (Entwicklung) und als Home-Assistant-App (Ingress).

## Stand (2026-12-12)
- v0.8.3: Supervisor-Token auch aus `/run/s6/container_environment` (`config.supervisor_token`): Der per CMD
  gestartete Prozess bekommt die Container-Umgebung von s6 nicht in `os.environ`.
- v0.8.2: App-Logo `logo.png` (500×200), ebenfalls aus `scripts/make_icon.py`.
- v0.8.1: App-Icon (`addon/device_manager/icon.png`, erzeugt mit `scripts/make_icon.py`), Beschreibung englisch,
  App-Repository heißt „MacPo-Homelab“ (`publish_addon.REPO_NAME`).
- v0.8.0: Austauschen: „wichtig“ per Klick umschaltbar (`EntityMatch.optional`, Formular `judged`/`important`),
  Zuordnung beste Paare zuerst, ohne freien Partner „– bitte wählen –“ (`replace.UNASSIGNED`).
- v0.7.9: Austauschen: Zuordnung wird im Browser geprüft (`checkMapping` in `forms.js`), kein Neuladen der Vorschau.
- v0.7.7: Austauschen: Suche per WS `automation/config`,
  nur Treffer per REST (REST liest je Aufruf die ganze YAML-Datei).
- v0.7.5: Austauschen: gleich breite Auswahlen, wichtige Entitäten hervorgehoben und bewusst „entfällt“ möglich.
- v0.7.4: Übernahme auch per DNS-Name (`identity.resolve_host`, `ctx.host_resolver`; danach nur noch die IP).
- v0.7.1: Zweiter Firmware-Update-Versuch, Gerätedetails laden nach erfolgreichem Job neu (`device-changed`).
- v0.7.0: F15 Gerät in Home Assistant austauschen (`services/replace.py`, `ha/client.py`, Seite „Austauschen“).
- v0.6.5: Suchtreffer mit Spalten der Geräteliste, Reservierungs-Symbol, DNS-Name (PTR) und HTTPS-Zertifikat.
- v0.6.0: Gerätedetails mit „Standardwerte setzen“, Passwort-Icons (Auge/Kopieren), DHCP-Client-ID aus der Kea-Lease.
- v0.5.0: F13 Passwort setzen/nachfragen (`PasswordRequired`, Job-`Retry`), F14 Seite „Einstellungen“
  (`EDITABLE_GROUPS`, Tabelle `settings`, `ctx.save_settings`/`reload_settings`), DNS-Link in den Gerätedetails.
- v0.4.2: Gerätesuche zeigt nur neue Geräte, Listen nach Übernahme aktualisiert (HX-Trigger `device-adopted`).
- v0.4.1: Öffentliches GitHub-Repo `macpo-homelab/device-manager` vorbereitet, SECURITY.md.
- v0.4.0: Umbenennung in Device Manager (Paket `device_manager`, Slug `device_manager`, Präfix `DM_`).
- v0.3.2: Veröffentlichung auf GitHub vorbereitet (URLs, Lizenzhinweise, FUNDING.yml, Koordinaten optional).
- v0.3.1: Verteilung über eigenes App-Repository (F9b, `scripts/publish_addon.py`).
- v0.3.0: Oberfläche überarbeitet (Skills `web-design-guidelines` + `frontend-design`), F12 Gerätestatus.
- Analyse, Technologieauswahl und Umsetzung v0.1 sind fertig. Alle Anforderungen F1–F10 sind implementiert und durch Simulatoren getestet.
- Das Security-Review ist umgesetzt (Identitätsprüfung, Passwort pro Gerät, CSRF- und Rebinding-Schutz).
- Secrets in der `.env` per DPAPI verschlüsselbar. Schritt-Logging mit Fehlerdiagnose (F10a).
- Nicht an echter Hardware verifiziert, siehe „Offene Punkte“.
- Doku: [docs/01-anforderungsanalyse.md](docs/01-anforderungsanalyse.md) (inkl. Entscheidungen O1–O8),
  [docs/02-technologieauswahl.md](docs/02-technologieauswahl.md), [docs/03-testkonzept.md](docs/03-testkonzept.md) (Traceability).

## Getroffene Entscheidungen (vom Nutzer)
- Onboarding: Gerät kommt per Shelly-App ins WLAN, der Manager *übernimmt* es (kein AP- oder BLE-Weg).
- DHCP: Kea. Zertifikat: nur HTTPS der Web-UI. Gen1: nicht unterstützt.
- Z2M direkt per MQTT. Firmware: stable, beta wählbar. Bietet ein Gerät im Kanal stable eine Vorabversion an, wird sie mit Hinweis installiert.
- Firmware-Update: nie selbst neu starten. Alle 10 s Version/Uptime/`restart_required` abfragen; ohne Neustart nach 5 min den Anwender
  per Button im Job bitten (`jobs.request_user_action`). Shelly hat keine abfragbare Update-Statusinformation.
  Kommt das Gerät nach dem Neustart mit alter Firmware zurück, wird das Update einmal wiederholt (`firmware.ATTEMPTS`).
- Neue Geräte (Assistent, nach Firmware): Standardeinstellungen F11 (`services/defaults.py`), AP-Passwort = Geräte-Passwort.
  NTP-Server (`DM_SHELLY_NTP_SERVER`) per Button „an alle Geräte verteilen“; übrige Standardwerte nur beim Einrichten.
  Eco/AP aus/Bluetooth aus/LED aus einzeln abschaltbar (aus = am Gerät nicht ändern; AP-Passwort immer).
- Einstellungen-Seite (F14): Werte in SQLite haben Vorrang vor .env/HA-Optionen, keine Secrets/Verbindungen.
  `ctx.base_settings` = .env/Optionen, `ctx.settings` = mit Overrides. Neue änderbare Felder in `config.EDITABLE_GROUPS`.
- Geräteaustausch (F15, Entscheidungen in docs/01 5.2): Vorschau, dann automatisch. Kompatibel = jede Hauptentität hat
  Partner (Domäne, Geräteklasse, Einheit) oder bewusst „entfällt“ (`EntityMatch.dropped`), auch andere Hersteller;
  „wichtig“ ist je Entität abwählbar, nur für diesen Austausch (`EntityMatch.optional`, dann wie Diagnose-Entität); Shellys müssen im Inventar sein. Reihenfolge:
  Backup → Verweise (device_id, Registry-IDs) in UI-Automationen/-Skripten ersetzen → altes Gerät entfernen →
  neue Entitäten in alte entity_ids umbenennen (Statistik läuft weiter, Recorder-Regel) → optional Reservierung umziehen.
- Fremdes Passwort (F13): Job fragt nach dem aktuellen Passwort (`PasswordRequired` + `Retry` am Job) und stellt
  auf das abgeleitete um; Eingabe nie speichern oder loggen. Die Umbenennung ändert die Ableitung nicht.
- Name: wie Hostname, aber Großbuchstaben erlaubt (`validate_name`); Kea-Hostname und Gerätename = Name,
  DNS-/Zertifikats-Hostname = Name klein (`Device.name` / `Device.hostname`).
- DHCP-Beschreibung = Produktname mit Generation („Shelly Plug M Gen 3“, `product_name`). Nach Reservierungsänderung Unbound neu laden.
- Passwörter: `DM_SHELLY_PASSWORD` ist das Master-Passwort, pro Gerät `derive_password(master, mac)` (HMAC). `auth_mode` im Inventar: device | shared (Altbestand) | none.
- IP = nächste freie aus dem Bereich (überschreibbar). Hostname immer manuell. CA existiert in OPNsense (Auswahl per Name).
- UI: FastAPI + Jinja2 + htmx (htmx lokal ausgeliefert).
- Verteilung (F9b): öffentliches App-Repo auf GitHub (`macpo-homelab/ha-apps`, Organisation des Nutzers; Maintainer und Copyright `macpo`), HA baut lokal
  (keine Registry/CI). Inhalt erzeugt `scripts/publish_addon.py <klon> --commit`, danach pushen. Lizenz MIT,
  Fremdlizenzen in `THIRD_PARTY_NOTICES.md`, Spenden über `.github/FUNDING.yml` (GitHub Sponsors `macpo`).
- Keine privaten Daten im Repo (wird öffentlich): keine Standortkoordinaten als Standard, keine internen Hostnamen.

## Befehle (Windows, Git Bash)
```bash
.venv/Scripts/python -m pip install -e ".[dev]"
.venv/Scripts/python -m device_manager                 # http://127.0.0.1:8099, Konfig über .env (DM_*)
.venv/Scripts/python -m pytest                         # Standard-Suite (ohne docker/live)
.venv/Scripts/python -m pytest -m docker               # Docker-Daemon nötig
.venv/Scripts/python -m pytest -m live                 # echte OPNsense, nur lesend
.venv/Scripts/ruff check src tests scripts && .venv/Scripts/ruff format src tests scripts && .venv/Scripts/mypy
python scripts/build_addon.py                          # HA-App-Build-Kontext erzeugen
python scripts/publish_addon.py ../ha-apps --commit   # App-Repo füllen (danach push)
```
`uv` ist nicht installiert → venv + pip.

## Architektur
- `src/device_manager/`
  - `config.py`: Settings (Präfix `DM_`, `.env`; in HA `/data/options.json` mit Vorrang)
  - `context.py`: Fabrik für Adapter. Tests setzen hier Transporte, Bus, TLS-Verifier, `cert_fetcher`
    (HTTPS-Zertifikat gefundener Geräte), `resolver` (Reverse-DNS) und `sleep` ein.
  - `shelly/client.py` (RPC, Digest SHA-256), `opnsense/client.py` (Kea + Trust), `z2m/bus.py` (PahoBus/InMemoryBus), `z2m/client.py`
  - `ha/client.py`: Home Assistant (WebSocket: Registry, Zustände; REST: Integrationen, Automationen, Skripte;
    Supervisor-Backup). In der App über den Supervisor, lokal `ha_url`/`ha_token` (`ctx.ha()`).
  - `services/identity.py`: Identitätsprüfung (IP/ID/MAC/Lease), Passwörter setzen, prüfen und umstellen
    (`set_device_password`, `switch_to_device_password`)
  - `services/`: `inventory` F1 + F12 (`check_status`), `adopt` F2, `reservation` F3, `firmware` F4, `certificate` F5, `zigbee` F6, `provision` F7
  - `jobs.py`: Hintergrund-Jobs und Protokolleintrag (F10). `store.py`: SQLite. `tls.py`: Zertifikatsprüfungen.
  - `steps.py`: Schritt-Logging (`with step("…")`, ContextVar), `failed_step`, `describe_error` (F10a).
    `logsetup.py`: Konsole + rotierende Datei `<data_dir>/logs/device_manager.log`, Level `DM_LOG_LEVEL`, Secrets geschwärzt.
  - `envcrypt.py`: DPAPI-Verschlüsselung von `.env`-Secrets (Windows).
  - `web/`: FastAPI-App, Templates, Static. **Nur relative Links** (Ingress über `<base href>`).
    `web/view.py`: Gerätezustand/LED (F12), Zertifikatsstatus, Protokolleinträge. Design „Verteilerkasten“: Farb-Tokens
    in `static/style.css` (hell/dunkel), IBM Plex lokal in `static/fonts/` (OFL). Buttons: Standard umrandet,
    `.primary` = eine Hauptaktion je Bereich, `.danger-link` zum Entfernen; `hx-disabled-elt` an Aktionen.
    Zeiten als `<time datetime data-local>`, Formatierung im Browser (`forms.js`, Intl; kein tzdata unter Windows).
    `static/`-Links mit `?v={{ asset_version }}` (Cache-Buster).
- `tests/simulators/`: ShellySim, OPNsenseSim (echte PKI), Z2MSim, SimNetwork (Routing, Neustarts, DHCP)
- `addon/device_manager/`: HA-App (config.yaml, build.yaml, Dockerfile, translations, DOCS.md)

## Altlasten aus der Umbenennung (nicht ändern)
- `envcrypt._ENTROPY = b"shelly-manager/v1"`: sonst lassen sich bestehende `dpapi:`-Werte nicht mehr entschlüsseln.
- `certificate.LEGACY_DESCR_PREFIXES = ("Shelly-Manager",)`: alte Zertifikate in OPNsense werden beim Erneuern ersetzt.
- `Settings.db_path` übernimmt `shelly_manager.sqlite3` einmalig als `device_manager.sqlite3`.
- Shelly-spezifische Namen (`shelly/`, Optionen `shelly_*`, `DM_SHELLY_*`) bleiben, weil sie wirklich Shelly betreffen.

## Sicherheitsregeln (Security-Review, [docs/04-security-review.md](docs/04-security-review.md))
- Zugangsdaten **nie** an ungeprüfte Hosts: Shelly-Clients nur über `ctx.shelly(host)` (Inventar) oder nach `verify_identity` über `ctx.shelly_with(...)` mit `expected_realm`.
- Private Schlüssel nur an Geräte mit Inventar-Eintrag und Kea-Reservierung (IP + Hostname); vorher `verify_inventory_device`.
- Das Inventar-`Device` in Services durchreichen (`update_firmware(..., device)`, `install_certificate(..., device)`), statt es über die IP zu suchen.
- `auth_mode` None/unbekannt → keine Zugangsdaten. Das Master-Passwort nie anzeigen oder loggen.
- Logs: nie Request-/Response-Bodies loggen (enthalten ha1, private Schlüssel, WLAN-Passwort), nur Methode/Pfad/Status.
- Neue zustandsändernde Endpunkte müssen POST sein, damit der Request-Guard greift (HX-Request, Origin, Host). Formulare nur über htmx (`hx-post`).

## Arbeitsregeln
- Öffentliches Repo `macpo-homelab/device-manager` (seit 0.4.1, frische Historie). Commits mit der Noreply-Adresse
  des Nutzers (lokal in `.git/config` gesetzt), keine privaten Daten (Mailadressen, interne Hostnamen, Standort,
  Secrets) in Code, Doku, Tests oder Commit-Messages.
- Doku, UI-Texte und Commit-Messages auf Deutsch, Code-Bezeichner auf Englisch.
- **Versionsnummer bei jeder Änderung hochzählen** (vom Nutzer gefordert), in `pyproject.toml` und
  `addon/device_manager/config.yaml` (Test prüft Gleichheit): kleine Anpassung → dritte Stelle, größere Änderung →
  zweite Stelle (dritte auf 0), „Release“ → erste Stelle (nur auf Ansage des Nutzers). Version in der Commit-Message nennen.
- **Bei jeder Änderung einen Eintrag in `addon/device_manager/CHANGELOG.md`** (neueste Version oben, `## x.y.z`,
  kurze Stichpunkte aus Anwendersicht auf Deutsch). Home Assistant zeigt ihn beim Update an; ein Test prüft den Eintrag.
- Bei offenen fachlichen Fragen den Nutzer fragen statt Annahmen zu treffen.
- Keine Secrets im Repo oder in Logs. Neue geheime Settings als `SecretStr` anlegen und in `Settings.secrets()` aufnehmen (der N1-Test prüft das).
  Außerdem in den `_decrypt_secret`-Validator (`config.py`) aufnehmen, damit `dpapi:`-Werte aus der `.env` funktionieren
  (`envcrypt.py`, Windows DPAPI; Verschlüsseln mit `python -m device_manager.envcrypt DM_NAME`).
- Jede neue Anforderung bekommt einen Akzeptanztest und einen Eintrag in der Traceability-Matrix (`docs/03-testkonzept.md`).
- Neue Settings-Felder auch in `.env.example`, `addon/.../config.yaml` (options/schema) und `translations/de.yaml` eintragen (Tests prüfen das).
- Arbeitsschritte in Services mit `with step("…")` markieren. Fehlermeldungen nennen Host, Aufruf und Ursache und
  verketten die Original-Ausnahme mit `raise … from exc`.
- Externe Systeme nur über Adapter ansprechen. Das Verhalten im passenden Simulator nachbilden.
- Diese Datei bei jeder Architektur- oder Phasenänderung aktualisieren.

## Externe APIs (verifiziert über Doku bzw. OPNsense-Quellcode)
- Shelly: `GET /shelly`, `POST /rpc` (`Shelly.CheckForUpdate`, `Shelly.Update {stage}`, `Sys.GetStatus` (`uptime`, `restart_required`),
  `Sys.SetConfig {device.name, device.eco_mode, location.tz/lat/lon, sntp.server, ui_data.df}`
  (`ui_data.df` = Datumsformat der Weboberfläche, nicht dokumentiert, am Plug M Gen3 ausgelesen; übrige ui_data-Werte erhalten), `WiFi.SetConfig {ap.enable, ap.pass}`,
  `BLE.SetConfig {rpc.enable}` (ab 2.0.0 kein `enable`), `PLUGS_UI.SetConfig {leds.mode: off}` (nur Plug M Gen3), `Shelly.SetAuth {user,realm,ha1}`,
  `Shelly.PutHTTPServerCert/Key {data,append}` ab FW 2.0.0, danach `Shelly.Reboot`).
- Home Assistant (HA-Core-Quellcode): WS `config/device_registry/list|update|remove`, `config/entity_registry/list|update
  {new_entity_id}|remove`, `get_states` (device_class/Einheit/state_class nur im Zustand); REST
  `GET/DELETE /api/config/config_entries/entry[/<id>]`, `GET/POST /api/config/automation/config/<id>` (id = unique_id der
  Registry-Entität), `/api/config/script/config/<key>`; Supervisor `POST /backups/new/partial {homeassistant: true}`.
- Z2M (Gen4): `zigbee2mqtt/<name>/set {"wifi_config": {enabled, ssid, password}}`, `/get {"ip_address": ""}`. Keine MAC über Zigbee.
- OPNsense: `kea/dhcpv4/{search_subnet,search_reservation,add_reservation,set_reservation/<uuid>}`, `kea/leases4/search`,
  `kea/service/reconfigure`, `unbound/service/reconfigure`, `trust/ca/search`, `trust/{ca,cert}/generate_file/<uuid>/<crt|prv>`, `trust/cert/{add,search,del/<uuid>}`.
  Zertifikat: `{"cert": {action: internal, caref, key_type: prime256v1, digest: sha256, cert_type: server_cert, ...}}`.

## Offene Punkte
- Kea-Hostname mit Großbuchstaben an echter OPNsense prüfen (Validierung des Felds).
- Live-Verifikation: Format von `altnames_dns`/`altnames_ip` (zeilengetrennt?), Z2M-`wifi_config` an echter Gen4-Hardware,
  Ingress-Quell-IP bei `host_network`.
- F15 an echtem Home Assistant prüfen: Statistik-Fortsetzung, Entfernen von MQTT-/Z2M-Geräten, Supervisor-Backup,
  Kea `del_reservation`, Shelly-Integration nach IP-Wechsel.
- GitHub-Repos `macpo-homelab/device-manager` und `macpo-homelab/ha-apps` anlegen und erstmals pushen.
