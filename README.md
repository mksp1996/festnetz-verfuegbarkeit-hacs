# Festnetz-Verfügbarkeit für Home Assistant (HACS)

**Beta 0.2.1** — separate Integration für die adressbezogene Beobachtung von DSL, Kabel und Glasfaser in Deutschland. Kein Routerzugriff; keine Vertragsbestellung.

## Automatische Direktabfragen (ohne Vergleichsdienst)

- Telekom (ACE / T-Map)
- Stiegeler (dokumentierte regionale API)
- Easybell (DSL/Glasfaser; Vorleistungsnetz ist kein Nachweis für andere Verkaufsmarken)
- Deutsche Glasfaser (exakte Adressauswahl und Tarifabfrage)
- inexio (exakte Adressauswahl, Buchbarkeit und Technik; keine verlässlichen adressgenauen Bandbreiten im Ergebnis)

- EWE (Tarifcheck mit Orts-/Straßenauswahl; ggf. Ortsteil ergänzen)
- htp (PLZ, Straße, Hausnummer, buchbare Privatkundentarife und Bandbreiten)

Alle sieben Abfragen sind automatisch aktiv, ohne Login oder API-Token. Die neuen Easybell-, Deutsche-Glasfaser-, inexio- EWE- und htp-Schnittstellen wurden mit öffentlichen Beispieladressen geprüft. Nicht unterstützte Anbieter bleiben als Geräte mit Status `not_checked` und Grund sichtbar, beispielsweise Vodafone/PŸUR/energis (CAPTCHA) oder 1&1 (HTTP 403). Weitere Anbieter wie O2, DNS:NET, M-net, NetCologne und wilhelm.tel sind noch nicht zuverlässig automatisch abfragbar. Keine vollständige Marktabdeckung und kein CAPTCHA-Bypass. Nicht gefundene Adressen gelten als unbekannt, nicht automatisch als nicht verfügbar.

## HACS-Installation

1. HACS → Menü ⋮ → Benutzerdefinierte Repositories.
2. URL `https://github.com/mksp1996/festnetz-verfuegbarkeit-hacs` hinzufügen; Kategorie Integration.
3. **Festnetz-Verfügbarkeit** herunterladen und Home Assistant neu starten.
4. Einstellungen → Geräte & Dienste → Integration hinzufügen → Festnetz-Verfügbarkeit.
5. Anzeigenamen, PLZ, Ort, Straße und Hausnummer angeben. Standardmäßig alle 24 Stunden, mindestens alle 6 Stunden.

Bei manueller Installation den Ordner `custom_components/festnetz_verfuegbarkeit` nach `config/custom_components/` kopieren.

## Geräte und Entitäten

Seit 0.1.1 werden je Standort die bekannten Anbieter (16 in 0.2.1) als separate virtuelle Home-Assistant-Geräte mit je vier Entitäten registriert. Jeder unterstützte Anbieter erhält ein eigenes Gerät. Das Gerät **Festnetz Übersicht** (bzw. der gewählte Anzeigename) enthält die drei Übersichtssensoren und den Aktualisierungsbutton. Bestehende Entitäts-IDs und Konfiguration bleiben unverändert. Für das Update in HACS erneut herunterladen und Home Assistant neu starten; die Integration nicht löschen oder neu einrichten. Die Geräte werden beim erneuten Laden automatisch zugeordnet.


- Anbieter mit Angebot: Anzahl gemeldeter Anbieter, mit Anbieter-/Tarifdaten in Attribut `providers`; unbekannt, wenn alle Quellen fehlschlagen.
- Datenquellen: ok / partial / error; je Quelle ein technischer Status in Attributen.
- Letzter Prüfversuch: Zeitstempel (auch bei Fehlern).
- Je Anbieter: Status, höchste gemeldete Downloadrate, dazugehöriger Upload, Technik.
- Jetzt prüfen: manueller Refresh (frühestens eine Stunde seit dem letzten Versuch).
- Statuswerte: `offered` (Angebot gemeldet), `not_available` (explizit negativ), `unknown` (unklar/Fehler), `not_checked` (keine verifizierte automatische Schnittstelle). Fehlende Geschwindigkeit bleibt unbekannt; es wird kein Upload geschätzt. Deutsche Glasfaser meldet aktuell nur Download als strukturiertes Bandbreitenfeld, inexio nur Buchbarkeit und Technik. Bei EWE unterscheiden sich `city_not_found` (Ort nicht gefunden), `district_not_found` und `district_required` (mehrere Ortsteile). Bei Deutscher Glasfaser zeigen die Statusattribute `evidence` die Buchbarkeitsmerkmale und die Anzahl gemeldeter Tarife, ohne die konkrete Adresse offenzulegen. Technik `fixed_line` bedeutet Festnetz ohne sicher bestimmte Technologie.

Beispiel für eine Benachrichtigung, wenn ein Anbieter neu ein Angebot meldet (Entitäts-ID in HA anpassen):

```yaml
alias: Neues Easybell-Angebot
triggers:
  - trigger: state
    entity_id: sensor.festnetz_easybell_status
    to: offered
conditions:
  - condition: template
    value_template: "{{ trigger.from_state is not none and trigger.from_state.state in ['not_available', 'not_checked', 'unknown'] }}"
actions:
  - action: persistent_notification.create
    data:
      title: Festnetz-Verfügbarkeit
      message: Easybell meldet ein Angebot. Bitte offiziellen Check zur Bestätigung nutzen.
```

## Datenschutz und Update

Die lokal gespeicherte Anschlussadresse wird bei der Prüfung an die sieben genannten Anbieter gesendet. Es werden keine Bestellungen ausgelöst oder CAPTCHA-Schutzmaßnahmen umgangen. Bei einem Update werden die alten Vergleichs-Einstellungen und der gespeicherte Apify-Token aus der aktiven Konfiguration entfernt (alte Backups können ihn noch enthalten). Bestehende Entitäts-IDs und Geräte bleiben erhalten; HACS neu herunterladen und Home Assistant neu starten.

## Datenquellen

- Telekom-Client übernommen aus dem eigenen Projekt [telekom-festnetz-hacs](https://github.com/mksp1996/telekom-festnetz-hacs) (ACE und T-Map, undokumentiert; eigener Client).
- [Easybell](https://www.easybell.de/), [Deutsche Glasfaser](https://www.deutsche-glasfaser.de/glasfaser/verfuegbarkeitscheck), [inexio](https://www.inexio.net/) [EWE](https://www.ewe.de/internet) und [htp](https://www.htp.net/internet-verfuegbarkeit-pruefen) – öffentliche, undokumentierte Webschnittstellen
- [Stiegeler Verfügbarkeits-API](https://stiegeler.com/stiegeler-order-doc/)
- [Breitbandatlas](https://gigabitgrundbuch.bund.de/GIGA/DE/Breitbandatlas/start.html) (Hintergrund, keine direkte Anbieterquelle)

## Tests

`python -m unittest discover -s tests -v` (benötigt aiohttp). Synthetische Antworten, keine echten Adressen und keine API-Kosten. Kein laufendes Home Assistant in diesen Tests; Beta zunächst in Testinstallation erproben.
