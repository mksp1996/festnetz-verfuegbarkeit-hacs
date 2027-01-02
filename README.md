# Festnetz-Verfügbarkeit für Home Assistant (HACS)

**Beta 0.4.1** — separate Integration für die adressbezogene Beobachtung von DSL, Kabel und Glasfaser in Deutschland. Kein Routerzugriff; keine Vertragsbestellung.

## Automatische Direktabfragen (ohne Vergleichsdienst)

| Anbieter | Methode / Stand 01.01.2027 |
| --- | --- |
| Telekom | ACE / T-Map, adressbezogene Festnetz- und Glasfaserabfrage |
| Vodafone | Offizieller Privatkundencheck fordert einen Sicherheitscode; Immobilienwirtschaft prüft Ausbau/Objektleistungen ebenfalls mit CAPTCHA und ersetzt keinen Privatkundentarif |
| 1&1 | DSL- und Glasfaserprüfformulare untersucht; direkter Zugriff auf die Abfrageschnittstelle mit HTTP 403 abgewiesen |
| O2 | **Neu:** offizieller Privatkunden-Tarifcheck; DSL, Kabel, FTTH; keine Mobilfunktarife oder Reservierungen |
| Deutsche Glasfaser | Exakte Adressauswahl und Tarifabfrage; Buchbarkeitsmerkmale in den Statusattributen |
| Stiegeler | Dokumentierte regionale Verfügbarkeits-API |
| PŸUR | Offizieller Check durch CAPTCHA bzw. Zugriffsschutz geschützt |
| NetCologne | Adress-ID und tatsächliche Privatkunden-Angebote; zusätzlicher PLZ-/Straßen-/Hausnummern-Index als Rückfall, keine synthetischen Angebote |
| M-net | Geführte Adresssuche und Shop untersucht; benötigte öffentliche Ressourcen antworteten im Test mit HTTP 503 |
| EWE | Tarifcheck mit Orts-/Straßenauswahl; ggf. Ortsteil ergänzen |
| DNS:NET | Öffentlicher Shop besitzt Adress- und Produktschnittstellen; Zugriff auf die Adress-API im Test mit HTTP 403 abgewiesen |
| htp | PLZ, Straße, Hausnummer, buchbare Privatkundentarife und Bandbreiten |
| wilhelm.tel | **Neu:** normales öffentliches Verfügbarkeitsformular, exakte Ergebnisadresse, Tarifkarten mit Down- und Upload |
| inexio | Exakte Adressauswahl, Buchbarkeit und Technik; höchster nach Adressprüfung auswählbarer DSL-Tarif mit Download/Upload, falls gemeldet |
| Easybell | DSL/Glasfaser; Vorleistungsnetz ist kein Nachweis für andere Verkaufsmarken |
| energis | Tarifcheck erfordert CAPTCHA; Ausbauübersicht und VSE NET Vertriebspartnerliste bestätigen keine Adressbuchbarkeit |

**Zehn bisher verifizierte automatische Adressabfragen**; ab 0.4.1 laufen für alle 16 Anbieter direkte Prüfversuche bzw. Erreichbarkeitsdiagnosen. Kein Login, API-Token oder Vergleichsdienst. Die neuen O2-, NetCologne- und wilhelm.tel-Abfragen wurden mit öffentlichen Beispieladressen erfolgreich getestet. O2 liefert im Tarifobjekt zusätzlich `tariffUploadBandWidth`: ab 0.4.0 wird der Wert ausgewertet. Ist die adressbezogene Downloadrate kleiner als die Tarifrate, bleibt der adressbezogene Upload unbekannt und die tarifliche Upload-Obergrenze wird in `evidence.tariff_upload_max_mbps` ausgewiesen; sonst kann der Tarif-Upload als entsprechend gekennzeichnete Höchstrate erscheinen. NetCologne liefert weiterhin keinen bestätigten Upload. Die bislang nicht automatisch prüfbaren Anbieter werden bei jedem regulären Prüfzyklus erneut diagnostiziert. Vodafone, PŸUR, energis und M-net: öffentliche Seite ohne Adressdaten; 1&1: öffentlicher PLZ-Autocomplete; DNS:NET: experimentelle anonyme Shop-Adress- und Produktabfrage, geprüft wird auch der Hausnummern- und Produktabgleich. Die DNS:NET-Schnittstelle antwortete im Live-Test weiterhin mit HTTP 403; ein positiver Live-Tarif konnte nicht verifiziert werden. Schutzmaßnahmen werden nicht umgangen. Bei Fehlschlägen bleiben die Anbieter als Geräte sichtbar und unbestätigt. Bei jedem Anbieter verlinkt das Statusattribut `check_url` auf die offizielle manuelle Prüfung bzw. Anbieterwebsite. HTTP-Fehler bei der Recherche sind keine Aussage zur Verfügbarkeit an der Anschlussadresse.

**Alternative Orientierung:** Der öffentliche [Breitbandatlas](https://gigabitgrundbuch.bund.de/GIGA/DE/Breitbandatlas/start.html) zeigt die Breitbandversorgung in einem 100-Meter-Raster. Die Kartenansicht ist nicht adressgenau und nicht tagesaktuell; eine Rastermeldung ist kein bestellbarer Tarif. Der direkte Zugriff auf die Karten-Anbieterdaten war im Test mit HTTP 403 blockiert. Deshalb werden daraus keine automatischen Statuswerte abgeleitet. Auch Ausbaukarten, Vorleistungsnetze und Geschäftskundenangebote ersetzen keine Privatkunden-Abfrage.

## Fehlende Angaben ergänzen (ab 0.4.0)

Bei unvollständigen Abfragen enthält `evidence` die offizielle Prüfseite und, wo vorhanden, eine offizielle regionale Ausbau-/Netzgebietsreferenz. Diese Referenzen sind allgemeine Hinweise, keine automatischen Adressresultate. Deutsche Glasfaser zeigt zusätzlich die im Projekt gelisteten Download-Tarifstufen in `listed_tariff_download_mbps`, auch wenn die Adresse nicht buchbar ist. Die Geschwindigkeitssensoren bleiben in diesem Fall unbekannt.

1. Einstellungen → Geräte & Dienste → Festnetz-Verfügbarkeit → Konfigurieren.
2. Anbieter auswählen und die verlinkte offizielle Verfügbarkeitsprüfung für die eingerichtete Adresse durchführen (ggf. CAPTCHA im eigenen Browser lösen).
3. Bestätigtes Angebot oder ausdrückliche Nichtverfügbarkeit eintragen. Technik, Download und Upload angeben, soweit bekannt. Unbekannte Geschwindigkeiten leer lassen.
4. Bestätigung aktivieren und speichern. Die Geräte werden ohne erneute externe Abfrage aktualisiert.

Ein manuell bestätigtes Ergebnis gilt 30 Tage. Es wird nur verwendet, wenn die automatische Prüfung unbekannt oder nicht durchgeführt ist, oder als Ergänzung einer fehlenden Rate bei übereinstimmender Technik und Downloadstufe. Es überschreibt nie eine aktuelle bestätigte automatische Verfügbarkeitsentscheidung. Quelle `manual` bzw. Detail `auto_offer_with_user_confirmed_rates` und `evidence.manual_result` kennzeichnen solche Angaben. Die ursprüngliche automatische Fehlermeldung bleibt als `auto_detail` erhalten. Manuelle Daten können jederzeit in den Optionen entfernt werden.

Keine vollständige Marktabdeckung und kein CAPTCHA-Bypass. Nicht gefundene Adressen gelten als unbekannt, nicht automatisch als nicht verfügbar.

## HACS-Installation

1. HACS → Menü ⋮ → Benutzerdefinierte Repositories.
2. URL `https://github.com/mksp1996/festnetz-verfuegbarkeit-hacs` hinzufügen; Kategorie Integration.
3. **Festnetz-Verfügbarkeit** herunterladen und Home Assistant neu starten.
4. Einstellungen → Geräte & Dienste → Integration hinzufügen → Festnetz-Verfügbarkeit.
5. Anzeigenamen, PLZ, Ort, Straße und Hausnummer angeben. Standardmäßig alle 24 Stunden, mindestens alle 6 Stunden.

Bei manueller Installation den Ordner `custom_components/festnetz_verfuegbarkeit` nach `config/custom_components/` kopieren.

## Geräte und Entitäten

Seit 0.1.1 werden je Standort die bekannten Anbieter (16 in 0.4.1) als separate virtuelle Home-Assistant-Geräte mit je vier Entitäten registriert. Jeder unterstützte Anbieter erhält ein eigenes Gerät. Das Gerät **Festnetz Übersicht** (bzw. der gewählte Anzeigename) enthält die vier Übersichtssensoren und den Aktualisierungsbutton. Bestehende Entitäts-IDs und Konfiguration bleiben unverändert. Für das Update in HACS erneut herunterladen und Home Assistant neu starten; die Integration nicht löschen oder neu einrichten. Die Geräte werden beim erneuten Laden automatisch zugeordnet.


- Anbieter mit Angebot: Anzahl gemeldeter Anbieter, mit Anbieter-/Tarifdaten in Attribut `providers`; unbekannt, wenn alle Quellen fehlschlagen.
- Datenquellen: ok / partial / error; je Quelle der konkrete technische Status in Attributen (z. B. timeout, HTTP-Fehler, PLZ nicht im Anbieterindex, CAPTCHA), einschließlich manual für manuell bestätigte Ergebnisse.
- Anbieter ohne Prüfergebnis: Anzahl und Liste der fehlgeschlagenen bzw. nicht abschließend geprüften Anbieter mit Fehlergrund und Prüf-Link; eine bestätigte Nichtverfügbarkeit gilt nicht als Fehler.
- Letzter Prüfversuch: Zeitstempel (auch bei Fehlern).
- Je Anbieter: Status, höchste gemeldete Downloadrate, dazugehöriger Upload, Technik.
- Jetzt prüfen: manueller Refresh (frühestens eine Stunde seit dem letzten Versuch).
- Statuswerte: `offered` (Angebot gemeldet), `not_available` (explizit negativ), `unknown` (unklar/Fehler), `not_checked` (keine verifizierte automatische Schnittstelle). Fehlende Geschwindigkeit bleibt unbekannt; es wird kein Upload geschätzt. Deutsche Glasfaser meldet aktuell nur Download als strukturiertes Bandbreitenfeld. inexio ruft ab 0.3.2 nach bestätigter DSL-Verfügbarkeit die gefilterte Tarifliste in derselben Adresssitzung ab. Nur auswählbare Tarife mit expliziten Bandbreiten werden berücksichtigt. Der Detailwert `address_specific_tariff_maximum_not_line_rate` kennzeichnet tarifliche Höchstgeschwindigkeiten, keine Messung oder garantierte Leitungsgeschwindigkeit. Ohne auswählbaren Tarif oder bei Glasfaser bleibt die Bandbreite unbekannt. Bei EWE unterscheiden sich `city_not_found` (Ort nicht gefunden), `district_not_found` und `district_required` (mehrere Ortsteile). Bei Deutscher Glasfaser zeigen die Statusattribute `evidence` die Buchbarkeitsmerkmale, die Anzahl gelisteter Tarife und (wenn bekannt) die Projektphase, ohne die konkrete Adresse offenzulegen. Eine exakt bestätigte Adresse mit `is_happy_flow: false` oder einem nicht buchbaren Projekt wird seit 0.3.1 gemäß dem öffentlichen Privatkunden-Bestellablauf als `not_available` (derzeit nicht online buchbar) eingestuft, selbst wenn Tarife gelistet sind. Das bedeutet nicht, dass kein Ausbau geplant ist oder kein physischer Anschluss existiert. Technik `fixed_line` bedeutet Festnetz ohne sicher bestimmte Technologie.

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

Die lokal gespeicherte Anschlussadresse wird bei der Prüfung an die zehn bisher automatisch abgefragten Anbieter und, falls sein öffentlicher Adressindex erreichbar ist, DNS:NET gesendet. 1&1 erhält nur die PLZ; die Erreichbarkeitsprüfung von Vodafone, PŸUR, energis und M-net erhält keine Adressdaten. Bei vorübergehenden Verbindungsfehlern der Direktabfragen ist ein einziger regulärer Wiederholungsversuch möglich; bei CAPTCHA, HTTP 401/403/429 und negativen Ergebnissen wird nicht erneut versucht. Es werden keine Bestellungen ausgelöst oder CAPTCHA-Schutzmaßnahmen umgangen. Bei einem Update werden die alten Vergleichs-Einstellungen und der gespeicherte Apify-Token aus der aktiven Konfiguration entfernt (alte Backups können ihn noch enthalten). Bestehende Entitäts-IDs und Geräte bleiben erhalten; HACS neu herunterladen und Home Assistant neu starten.

## Datenquellen

- Telekom-Client übernommen aus dem eigenen Projekt [telekom-festnetz-hacs](https://github.com/mksp1996/telekom-festnetz-hacs) (ACE und T-Map, undokumentiert; eigener Client).
- [Easybell](https://www.easybell.de/), [Deutsche Glasfaser](https://www.deutsche-glasfaser.de/glasfaser/verfuegbarkeitscheck), [inexio](https://www.inexio.net/), [EWE](https://www.ewe.de/internet) und [htp](https://www.htp.net/internet-verfuegbarkeit-pruefen) – öffentliche, undokumentierte Webschnittstellen
- [O2](https://www.o2online.de/e-shop/internet-festnetz), [NetCologne](https://www.netcologne.de/privatkunden/verfuegbarkeit/) und [wilhelm.tel](https://www.wilhelm-tel.de/privatkundinnen) – öffentliche Tarifchecks, undokumentierte Webschnittstellen
- [Stiegeler Verfügbarkeits-API](https://stiegeler.com/stiegeler-order-doc/)
- [Breitbandatlas](https://gigabitgrundbuch.bund.de/GIGA/DE/Breitbandatlas/start.html) (Hintergrund, keine direkte Anbieterquelle)

## Tests

`python -m unittest discover -s tests -v` (benötigt aiohttp). Synthetische Antworten, keine echten Adressen und keine API-Kosten. Kein laufendes Home Assistant in diesen Tests; Beta zunächst in Testinstallation erproben.
