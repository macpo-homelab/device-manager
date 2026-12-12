# Änderungen

## 0.8.3

- „Austauschen“ in der App: Die Verbindung zu Home Assistant wird jetzt gefunden, die Meldung „Home Assistant ist
  nicht verbunden“ entfällt. Auch die MQTT-Zugangsdaten vom Supervisor werden dadurch zuverlässig übernommen.

## 0.8.2

- Die App zeigt im App-Store ein Logo.

## 0.8.1

- Die App hat ein eigenes Icon und eine kürzere Beschreibung im App-Store.
- Das App-Repository heißt in Home Assistant jetzt „MacPo-Homelab“.

## 0.8.0

- Seite „Austauschen“: Ein Klick auf „wichtig“ schaltet die Einstufung je Entität um. Eine nicht wichtige Entität
  ohne passenden Partner verhindert den Austausch nicht mehr und entfällt wie eine Diagnose-Entität. Die Einstufung
  gilt nur für diesen Austausch.
- Bessere automatische Zuordnung: Die am besten passenden Entitäten werden zuerst einander zugeordnet (z. B. Energie
  zu Energie). Bleibt für eine wichtige Entität kein Partner übrig, steht dort „– bitte wählen –“ statt „entfällt“.

## 0.7.9

- Seite „Austauschen“: Eine geänderte Zuordnung wird sofort übernommen, die Vorschau lädt nicht mehr verzögert
  neu. Hinweise (entfallende wichtige Entitäten, doppelt gewählte Entität) erscheinen direkt beim Auswählen.

## 0.7.8

- Keine Änderung an der App; nur das Veröffentlichungsskript gibt seine Meldungen unter Windows korrekt aus.

## 0.7.7

- Seite „Austauschen“: Werden mehrere Zuordnungen kurz nacheinander geändert, springt keine Auswahl mehr
  zurück. Während die Vorschau aktualisiert wird, erscheint ein Hinweis.
- Die Vorschau ist deutlich schneller: Automationen und Skripte werden über die WebSocket-Verbindung durchsucht;
  nur betroffene werden einzeln geladen.

## 0.7.6

- Seite „Austauschen“: Der Button „Vorschau“ steht auf Höhe der Auswahl, die Beschreibungen in Auswahl und
  Vorschau nutzen die ganze Breite.

## 0.7.5

- Seite „Austauschen“: Alle Auswahlen sind gleich breit, die Spalte „Art“ zeigt nur Typ und Einheit.
- Wichtige Entitäten sind hervorgehoben. Auch ihnen kann bewusst „entfällt“ zugeordnet werden; die Vorschau
  warnt dann, dass ihre Statistik endet und Automationen damit nicht mehr funktionieren.

## 0.7.4

- Geräte: „Gerät per IP übernehmen“ heißt jetzt „Gerät übernehmen“ und akzeptiert neben der IP-Adresse auch
  einen DNS-Namen.

## 0.7.3

- Seite „Austauschen“: Suchfeld über der Auswahl von altem und neuem Gerät filtert die Liste nach Name,
  Hersteller und Modell.

## 0.7.2

- Seite „Austauschen“: Die Beschreibung unter der Überschrift nutzt die ganze Breite.

## 0.7.1

- Firmware-Update: Startet ein Gerät nach dem Update mit der alten Firmware neu, wird das Update automatisch ein
  zweites Mal angestoßen.
- Gerätedetails zeigen nach einem erfolgreichen Firmware-Update, einer Zertifikatsinstallation oder einer anderen
  Aktion sofort die neuen Werte (z. B. Firmware-Version, Zertifikat), ohne die Seite neu zu laden.

## 0.7.0

- **Neu: Gerät austauschen.** Unter „Austauschen“ (oder in den Gerätedetails) ein Gerät in Home Assistant durch ein
  anderes ersetzen – auch eines anderen Herstellers. Die Entitäten des neuen Geräts übernehmen die entity_ids des
  alten, damit Statistiken, Energie-Dashboard und Automationen weiterlaufen. Automationen und Skripte mit
  Geräte-Triggern oder -Aktionen werden auf das neue Gerät umgestellt.
- Vor dem Austausch zeigt eine Vorschau, welche Entität welche übernimmt (änderbar), welche Automationen angepasst
  werden und ob das neue Gerät kompatibel ist.
- Vorher legt die App automatisch ein Backup von Home Assistant an. Sind beide Geräte Shellys, zieht auf Wunsch auch
  die IP-Reservierung mit um.
- Die App braucht dafür Zugriff auf Home Assistant und das Recht, Backups anzulegen (neu in der App-Konfiguration).

## 0.6.6

- Geräteliste und neue Geräte: Statt des DNS-Namens öffnet ein Symbol in der Spalte „Web“ die Weboberfläche des
  Geräts in einem neuen Tab (über den DNS-Namen, sonst über die IP).

## 0.6.5

- Gefundene neue Geräte: Ist die aktuelle IP in Kea für das Gerät reserviert, zeigt die Spalte Verbindung ein
  Pin-Symbol. Ist eine andere IP reserviert, steht sie darunter.
- DNS-Name (per Reverse-DNS) und HTTPS-Zertifikat (Ablaufdatum, ausgestellt für …) werden bei der Suche abgefragt
  und in der Liste angezeigt.

## 0.6.4

- Gefundene neue Geräte haben dieselben Spalten wie die Geräteliste: Hersteller, Name (mit Modell und MAC),
  Firmware, DNS-Name, Zertifikat und Verbindung (IP und Fundort).

## 0.6.3

- Geräteliste mit den Spalten Hersteller, Name, Firmware, DNS-Name (Link zur Weboberfläche des Geräts),
  Zertifikat und Verbindung (WLAN mit IP bzw. Zigbee). IP und MAC stehen in den Gerätedetails.

## 0.6.2

- Passwort im Steckbrief: „Passwort setzen“ ist jetzt ein Stift-Symbol neben Anzeigen und Kopieren.

## 0.6.1

- Gerätedetails, Firmware: installierte Version, stable und beta stehen nebeneinander. Der Hinweis zum
  Aktualisieren erscheint nur, wenn ein Update verfügbar ist.
- Name und IP-Reservierung: Entspricht die Kea-Reservierung (über MAC oder Client-ID) der aktuellen IP, ist die
  IP-Adresse schon eingetragen. Weicht sie ab oder fehlt sie, steht ein Hinweis unter dem Feld.

## 0.6.0

- Gerätedetails: neuer Abschnitt „Standardwerte setzen“ unter dem HTTPS-Zertifikat. Er setzt die Werte aus den
  Einstellungen (NTP, Zeitzone, Eco-Modus, AP, Bluetooth, LED …) auch auf bereits eingerichteten Geräten.
- Passwort im Steckbrief: Auge-Symbol zum Ein- und Ausblenden, Kopieren-Symbol legt das Passwort direkt in die
  Zwischenablage.
- Steckbrief zeigt die DHCP-Client-ID aus der Kea-Lease in OPNsense, falls vorhanden.

## 0.5.2

- Die Abfrage verfügbarer Firmware-Versionen wartet bis zu 30 s auf das Gerät. Kurz nach einem Neustart (z. B.
  nach dem Installieren des Zertifikats) brauchte das Gerät dafür länger als 10 s, die Abfrage schlug dann fehl.

## 0.5.1

- Einstellungen: kürzere Beschriftungen im Bereich „Assistent „Neues Gerät““ und bei „Unbound nach Reservierung
  neu laden“.

## 0.5.0

- **Neue Seite „Einstellungen“:** NTP-Server, Zeitzone, Standort, Datumsformat und welche Standardeinstellungen
  gesetzt werden (Eco-Modus, AP aus, Bluetooth aus, LED aus), die Vorauswahl im Assistenten, DNS-Domain,
  IP-Bereich, CA und Zeitlimits lassen sich direkt in der App ändern. Die Werte haben Vorrang vor den Optionen
  der App und lassen sich einzeln zurücksetzen.
- **Passwort setzen:** In den Gerätedetails stellt „Passwort setzen“ ein Gerät auf sein gerätespezifisches
  Passwort um. Passt das bisherige Passwort nicht, fragt die App danach.
- Lehnt ein Gerät beim Übernehmen oder Einrichten die bekannten Passwörter ab, fragt die App nach dem aktuellen
  Passwort und fährt damit fort, statt abzubrechen. Das eingegebene Passwort wird nicht gespeichert.
- Der DNS-Name in den Gerätedetails ist ein Link auf die Weboberfläche des Geräts (HTTPS, sobald ein Zertifikat
  installiert ist).

## 0.4.2

- Geräte im Netz suchen (OPNsense-Leases, mDNS) zeigt nur noch neue Geräte; Geräte aus dem Inventar werden
  ausgeblendet.
- Nach „Nur übernehmen“ verschwindet das Gerät aus der Liste der gefundenen Geräte und erscheint sofort in der
  Geräteliste, ohne die Seite neu zu laden.

## 0.4.1

- Der Quellcode ist jetzt öffentlich: https://github.com/macpo-homelab/device-manager. Fehler und Ideen gerne
  als Issue, Sicherheitslücken vertraulich über „Report a vulnerability“ (siehe `SECURITY.md`).

## 0.4.0

- **Neuer Name: Device Manager.** Die App bekommt künftig auch Funktionen, die nicht nur Shelly-Geräte betreffen
  (z. B. ein Gerät austauschen). Slug der App: `device_manager`.
- Wer die App bisher als lokale App „Shelly Manager“ installiert hatte: Device Manager neu installieren, Optionen
  übernehmen und die alte App deinstallieren. Das Inventar der alten App wird dabei nicht übernommen.
- Lokaler Betrieb: Die Einstellungen in der `.env` heißen jetzt `DM_…` statt `SM_…`. Verschlüsselte Werte
  (`dpapi:…`) bleiben gültig, nur der Name ändert sich. Die bisherige Datenbank wird automatisch übernommen.
- Bereits ausgestellte Zertifikate („Shelly-Manager …“ in OPNsense) werden weiter erkannt und beim Erneuern ersetzt.

## 0.3.2

- **Neues Zuhause auf GitHub:** Das App-Repository ist jetzt `https://github.com/macpo-homelab/ha-apps`.
- **Standort optional:** Breiten- und Längengrad sind nicht mehr vorbelegt. Bleiben sie leer, setzt der Assistent nur
  die Zeitzone und lässt den Standort am Gerät unverändert.
- Lizenzhinweise für mitgelieferte Schriften und htmx ergänzt.

## 0.3.1

- **Installation über den App-Store:** Der Shelly Manager kommt jetzt aus einem eigenen App-Repository.
  Einmal unter Repositories eintragen, danach meldet Home Assistant neue Versionen samt Änderungen selbst.
  Das manuelle Kopieren nach `/addons` entfällt.

## 0.3.0

- **Neue Oberfläche:** Ruhigeres, übersichtlicheres Design mit heller und dunkler Darstellung (nach Systemeinstellung),
  eigener Schrift (IBM Plex) und klarer Hierarchie: eine Hauptaktion je Bereich, Wartungsaktionen für alle Geräte
  abgesetzt. Läuft eine Aktion, ist ihr Button gesperrt und zeigt „…“.
- **Gerätestatus:** „Status aller Geräte abfragen“ prüft Erreichbarkeit, verfügbare Firmware und Zertifikat und
  speichert das Ergebnis. Eine LED je Gerät zeigt auf einen Blick, wo etwas zu tun ist.
- **Geräteseite:** Steckbrief links, Aufgaben rechts. Ein gemeinsames Namensfeld für IP-Reservierung und Zertifikat.
  Gibt es keine neuere Firmware, steht das als Text da statt als gesperrter Button. Passwort mit „Kopieren“.
- **Assistent:** Die fünf Schritte sind oben sichtbar; abgewählte Schritte werden ausgegraut, der laufende Schritt
  wird hervorgehoben. Das Formular ist neu geordnet.
- **Protokoll:** Zeiten in lokaler Zeit, Gerätename statt MAC (verlinkt), lange Fehlerketten gekürzt mit „Details“,
  Protokoll je Gerät über die Geräteseite.
- Gefundene Geräte lassen sich direkt mit dem Assistenten einrichten.

## 0.2.0

- **Standardeinstellungen für neue Geräte:** Der Assistent setzt nach dem Firmware-Update Gerätename, Zeitzone,
  Standort, NTP-Server, Datumsformat und Eco-Modus. Er sichert den Access Point mit dem Geräte-Passwort und
  schaltet ihn ab, schaltet Bluetooth (ab FW 2.0.0 BLE-RPC) und die LED-Anzeige (Plug M Gen 3) aus.
  Der Schritt lässt sich abwählen.
- **Name statt Hostname:** Der Name darf Großbuchstaben enthalten (z. B. „Kueche-Licht“). Er wird gespeichert und
  als Gerätename und in der DHCP-Reservierung verwendet. DNS-Name und Zertifikat nutzen ihn in Kleinbuchstaben.
- **NTP-Server verteilen:** Neuer Button in der Geräteliste, der den eingestellten NTP-Server auf alle Geräte
  schreibt.
- Neue Optionen: `shelly_ntp_server`, `shelly_timezone`, `shelly_date_format`, `shelly_latitude`,
  `shelly_longitude`.

## 0.1.1

- **Geräteseite:** „Passwort anzeigen“ steht in der Passwortzeile, das Passwort erscheint direkt dort.
- **Firmware:** Installierte und verfügbare Versionen je Kanal werden angezeigt. Der Button nennt die Zielversion.
- „Sofort anwenden“ statt „Sofort anwenden (Neustart)“ bei der IP-Reservierung.

## 0.1.0

- **Geräte verwalten:** Gen2/3/4-Shellys übernehmen und dabei Geräte-ID, MAC und DHCP-Lease prüfen; Passwort pro Gerät.
- **IP-Reservierung** in OPNsense (Kea). Beschreibung = Produktname (z. B. „Shelly Plug M Gen 3“). Unbound wird
  neu geladen, damit der DNS-Name sofort auflösbar ist.
- **Firmware-Update** (stable/beta). Startet ein Gerät danach nicht von selbst neu, bittet die App nach 5 Minuten
  um einen Neustart per Button. Sie startet nie selbst mitten im Update neu.
- **HTTPS-Zertifikat** von der OPNsense-CA ausstellen und installieren.
- **Gen4 im Zigbee-Modus:** WLAN über Zigbee2MQTT ein, Firmware aktualisieren, WLAN aus.
- **Assistent** „Neues Gerät“ für alle Schritte in einem Durchlauf.
- **Protokoll:** Jeder Arbeitsschritt wird protokolliert. Fehler zeigen Schritt, Ursache und Details. Log-Level
  einstellbar, Passwörter werden nie geloggt.
- **Sicherheit:** Schutz vor CSRF und DNS-Rebinding. Zugangsdaten gehen nur an geprüfte Geräte.
