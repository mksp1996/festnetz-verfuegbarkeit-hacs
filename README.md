# Festnetz-Verfügbarkeit für Home Assistant (HACS)

**Beta 0.1.1** — separate Integration für die adressbezogene Beobachtung von DSL, Kabel und Glasfaser in Deutschland. Kein Routerzugriff; keine Vertragsbestellung.

## Was wird automatisch geprüft?

| Quelle | Abdeckung | Voraussetzung |
| --- | --- | --- |
| Telekom ACE / T-Map | Telekom, inkl. Glasfaser-Angebote | standardmäßig aktiv |
| Stiegeler | Regionaler Anbieter, DSL/Glasfaser | optional aktivieren |
| CHECK24-Vergleich über Apify | Vom Drittanbieter gemeldete Tarife mehrerer Anbieter, z. B. Vodafone, 1&1, O2, regionale Anbieter | optional, API-Token und ausdrückliche Kosten-/Datenschutz-Zustimmung |

Der Vergleichs-Actor ist **nicht** eine offizielle CHECK24-API. Er ist ein Community-Dienst mit möglichen Gebühren pro Abfrage und Tarif. Keine Gebühren entstehen durch diese Integration, solange der Vergleich nicht aktiviert wird. Die Drittanbieter-Anbindung beruht auf der öffentlich beschriebenen Schnittstelle; ein Live-Test mit einem API-Token wurde nicht durchgeführt. Der Anbieter liefert im Ergebnis keine Hausnummer zur unabhängigen Kontrolle zurück. Die angebotenen Tarife sind daher unverbindliche Hinweise, keine Bestellgarantie.

**Keine Vollständigkeitsgarantie:** Eine frei zugängliche, adressgenaue API für sämtliche deutschen Festnetzanbieter gibt es nach bisheriger Recherche nicht. Der Breitbandatlas veröffentlicht aggregierte Festnetzabdeckung, nicht alle buchbaren Tarife. Nicht im Vergleich gefundene Anbieter werden nie automatisch als nicht verfügbar markiert. Vodafone, 1&1, O2, Deutsche Glasfaser, PŸUR, NetCologne, M-net, EWE, DNS:NET, htp, wilhelm.tel, inexio und energis erhalten vorab Statussensoren; neue Anbieter aus dem Vergleich werden automatisch ergänzt. Regionale Direktabfragen können ergänzt werden.

## HACS-Installation

1. HACS → Menü ⋮ → Benutzerdefinierte Repositories.
2. URL `https://github.com/mksp1996/festnetz-verfuegbarkeit-hacs` hinzufügen; Kategorie Integration.
3. **Festnetz-Verfügbarkeit** herunterladen und Home Assistant neu starten.
4. Einstellungen → Geräte & Dienste → Integration hinzufügen → Festnetz-Verfügbarkeit.
5. Anzeigenamen, PLZ, Ort, Straße und Hausnummer angeben und Datenquellen aktivieren. Standardmäßig alle 24 Stunden, mindestens alle 6 Stunden.
6. Optional: Apify-Konto und API-Token selbst beschaffen, Preise prüfen und Vergleich aktivieren. Die drei Felder (Aktivieren, Token, Zustimmung) sind dafür erforderlich. Die erste Abfrage läuft beim Einrichten, weitere beim regulären Intervall und nach HA-Neustarts.

Bei manueller Installation den Ordner `custom_components/festnetz_verfuegbarkeit` nach `config/custom_components/` kopieren.

## Geräte und Entitäten

Seit 0.1.1 werden je Standort die 15 bekannten Anbieter als separate virtuelle Home-Assistant-Geräte mit je vier Entitäten registriert. Neue Anbieter erhalten ebenfalls ein eigenes Gerät. Das Gerät **Festnetz Übersicht** (bzw. der gewählte Anzeigename) enthält die drei Übersichtssensoren und den Aktualisierungsbutton. Bestehende Entitäts-IDs und Konfiguration bleiben unverändert. Für das Update in HACS erneut herunterladen und Home Assistant neu starten; die Integration nicht löschen oder neu einrichten. Die Geräte werden beim erneuten Laden automatisch zugeordnet.


- Anbieter mit Angebot: Anzahl gemeldeter Anbieter, mit Anbieter-/Tarifdaten in Attribut `providers`; unbekannt, wenn alle Quellen fehlschlagen.
- Datenquellen: ok / partial / error; je Quelle ein technischer Status in Attributen.
- Letzter Prüfversuch: Zeitstempel (auch bei Fehlern).
- Je Anbieter: Status, höchste gemeldete Downloadrate, dazugehöriger Upload, Technik.
- Jetzt prüfen: manueller Refresh (frühestens eine Stunde seit dem letzten Versuch).
- Statuswerte: `offered` (Angebot gemeldet), `not_available` (explizit negativ), `unknown` (unklar/Fehler), `not_checked` (keine aktivierte Quelle oder kein Nachweis). Fehlende Geschwindigkeit bleibt unbekannt; es wird kein Upload geschätzt. Technik `fixed_line` bedeutet Festnetz ohne sicher bestimmte Technologie.

Beispiel für eine Benachrichtigung, wenn ein Anbieter neu ein Angebot meldet (Entitäts-ID in HA anpassen):

```yaml
alias: Neues Vodafone-Angebot
triggers:
  - trigger: state
    entity_id: sensor.festnetz_vodafone_status
    to: offered
conditions:
  - condition: template
    value_template: "{{ trigger.from_state is not none and trigger.from_state.state in ['not_available', 'not_checked', 'unknown'] }}"
actions:
  - action: persistent_notification.create
    data:
      title: Festnetz-Verfügbarkeit
      message: Vodafone meldet ein Angebot. Bitte offiziellen Check zur Bestätigung nutzen.
```

## Datenschutz

Nur aktivierte Anbieter erhalten die Adresse. Der optionale Apify-Dienst kann sie an das Vergleichsportal weitergeben. Das Token wird lokal in der HA-Konfiguration gespeichert (wie andere Integrationseinstellungen; Backups schützen). Keine Adressdaten, Tokens oder Rohantworten in veröffentlichten Dateien, Entitätsattributen oder absichtlichen Protokollmeldungen. Kein CAPTCHA-Bypass. Keine Bestellung. Die bestehenden Telekom-Festnetz-Entitäten werden nicht geändert.

## Datenquellen

- Telekom-Client übernommen aus dem eigenen Projekt [telekom-festnetz-hacs](https://github.com/mksp1996/telekom-festnetz-hacs) (ACE und T-Map, undokumentiert; eigener Client).
- [Stiegeler Verfügbarkeits-API](https://stiegeler.com/stiegeler-order-doc/)
- [Apify Community CHECK24 Actor](https://apify.com/mou_s/check24-dsl-internet-vergleich) (optionaler Drittanbieter, Preise beachten)
- [Breitbandatlas](https://gigabitgrundbuch.bund.de/GIGA/DE/Breitbandatlas/start.html) (Hintergrund, keine direkte Anbieterquelle)

## Tests

`python -m unittest discover -s tests -v` (benötigt aiohttp). Synthetische Antworten, keine echten Adressen und keine API-Kosten. Kein laufendes Home Assistant in diesen Tests; Beta zunächst in Testinstallation erproben.
