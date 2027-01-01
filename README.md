# BYD HVS/HVM Logger – Begleit-Integration

<!-- ha-marketplace:exclude-start -->
[![HACS Default](https://img.shields.io/badge/HACS-Default-41BDF5)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=jdeixi&repository=ha-byd-hvs-hvm-logger-integration)
[![HACS + hassfest](https://img.shields.io/github/actions/workflow/status/jdeixi/ha-byd-hvs-hvm-logger-integration/pruefung.yml?branch=main&label=HACS%20%2B%20hassfest&logo=github)](https://github.com/jdeixi/ha-byd-hvs-hvm-logger-integration/actions/workflows/pruefung.yml)
[![Release](https://img.shields.io/github/v/release/jdeixi/ha-byd-hvs-hvm-logger-integration)](https://github.com/jdeixi/ha-byd-hvs-hvm-logger-integration/releases)
[![Downloads](https://img.shields.io/github/downloads/jdeixi/ha-byd-hvs-hvm-logger-integration/total?label=downloads)](https://github.com/jdeixi/ha-byd-hvs-hvm-logger-integration/releases)
[![Home Assistant](https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fraw.githubusercontent.com%2Fjdeixi%2Fha-byd-hvs-hvm-logger-integration%2Fmain%2Fhacs.json&query=%24.homeassistant&prefix=%E2%89%A5%20&label=Home%20Assistant&logo=homeassistant&logoColor=white&color=18BCF2)](hacs.json)
[![License](https://img.shields.io/github/license/jdeixi/ha-byd-hvs-hvm-logger-integration)](LICENSE)
[![donate: PayPal](https://img.shields.io/badge/donate-PayPal-00457C?logo=paypal&logoColor=white)](https://paypal.me/jdeixi)
<!-- ha-marketplace:exclude-end -->

> **AI disclosure:** The code and the documentation in this repository were written with Claude (Anthropic's AI). I
> decide what gets built and use it every day with my own battery.
>
> **KI-Hinweis:** Der Code und die Anleitungen in diesem Repository wurden mit Claude (KI von Anthropic) geschrieben. Ich
> entscheide, was gebaut wird, und nutze es täglich mit meinem eigenen Akku.

**🌐 Deutsch · [English ↓](#english)**

Home-Assistant-Integration für die **BYD Battery-Box Premium HVS/HVM**, als Ergänzung zu den Karten
**[HA BYD HVS/HVM Logger](https://github.com/jdeixi/ha-byd-hvs-hvm-logger)**. Sie hebt jeden Tag des Akkus auf, liest
das Ereignislog des BMS aus und zeigt früh, wenn ein Modul schwächer wird.

Die Karten laufen auch ohne sie. Mit ihr kommen ältere Tage in „Tag abspielen“, „Verlauf & Bericht“, das Fenster
„BMS-Log“ und die Frühwarnung dazu. Den Akku selbst fragt weiter die Integration
[byd_hvs](https://github.com/bbr111/byd_hvs) ab.

| Tag abspielen | BMS-Log | Verlauf & Bericht |
|---|---|---|
| ![Tag abspielen](https://raw.githubusercontent.com/jdeixi/ha-byd-hvs-hvm-logger/main/docs/bilder/de/03-tag-abspielen.png) | ![BMS-Log](https://raw.githubusercontent.com/jdeixi/ha-byd-hvs-hvm-logger/main/docs/bilder/de/06-bms-log.png) | ![Verlauf & Bericht](https://raw.githubusercontent.com/jdeixi/ha-byd-hvs-hvm-logger/main/docs/bilder/de/13-verlauf-bericht.png) |

Die Bilder zeigen die Karten des Pakets mit den Daten der Integration (Testdaten).

## Auf einen Blick

| Funktion | Was du davon hast |
|---|---|
| 📅 **Tagesarchiv** | Jede Nacht wird der Vortag gesichert. Die Karten spielen damit auch Tage ab, die Home Assistant längst gelöscht hat. |
| 📋 **BMS-Ereignislog** | Alle 3 Stunden direkt aus dem Akku gelesen: Kalibrierungen, Ausgleich, Laden und Entladen, Fehler. |
| 🔔 **Frühwarnung** | Drei Sensoren: Wird ein Modul schwächer? Wie viel Kapazität ist nutzbar? Wie weit liegt die Ladestand-Anzeige daneben? |
| 📊 **Kennzahl-Sensoren** | Zellen-Spreizung, schwächste Zelle, tiefste und höchste Zellspannung, ohne YAML und ohne Neustart. |
| ⏱ **Abfrageintervall** | Fragt byd_hvs öfter ab (10–600 s), ohne dessen Einstellungen zu ändern. |
| 🩺 **Sagt, was fehlt** | Hinweise unter „Reparaturen“, Prüfliste beim Einrichten, Diagnosedaten ohne Seriennummer und Adressen. |
| 🔒 **Nur mit Anmeldung** | Archiv und BMS-Log liegen nicht unter `/config/www`, wo sie jeder im Netz abrufen könnte. |

**Auf Wunsch:** Tageslogs im Format des BYD-Loggers · Akku-Energie aus den Zählern des Wechselrichters · alte Tage aus
dem BYD-Logger übernehmen · experimentell: Ausgleich und Rückstand je Modul.

## Was du brauchst

- **Home Assistant 2024.11** oder neuer
- eine **BYD Battery-Box Premium HVS oder HVM** mit 1 bis 3 Türmen, eingerichtet über
  **[byd_hvs](https://github.com/bbr111/byd_hvs)** mit eingeschaltetem „Zelldaten pro Modul aggregieren“
- die Karten **[HA BYD HVS/HVM Logger](https://github.com/jdeixi/ha-byd-hvs-hvm-logger)**: Die Integration hat keine
  eigene Oberfläche, ihre Werte erscheinen in den Karten und als Entitäten
- als Datenbank von Home Assistant SQLite, MariaDB/MySQL oder PostgreSQL

Fehlt etwas, sagt es die Integration selbst: beim Einrichten und unter **Einstellungen → Reparaturen**.

## Installieren

1. **Einstellungen → Marketplace** → nach **„BYD HVS/HVM Logger“** suchen → den Eintrag **„BYD HVS/HVM Logger –
   Begleit-Integration“** (Typ Integration) öffnen → **Installieren**.
   <br>[![Im Marketplace öffnen](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=jdeixi&repository=ha-byd-hvs-hvm-logger-integration)
2. **Einstellungen → Geräte & Dienste → Integration hinzufügen** → „BYD HVS/HVM Logger“.
   <br>[![Einrichtung starten](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=byd_hvs_logger)
3. Im Dialog die Vorgaben bestätigen, siehe „Einrichten“. Es gibt nur eine Instanz.
4. **Im letzten Fenster („Benennen und zuordnen“) keinen Bereich wählen und den Gerätenamen lassen**, einfach auf
   „Überspringen und fertigstellen“. Sonst stellt Home Assistant den Bereich vor die Namen der Sensoren: Aus
   `sensor.byd_hvs_hvm_logger_…` wird zum Beispiel `sensor.keller_byd_hvs_hvm_logger_…`, und die Automationen des
   Kartenpakets finden sie nicht von selbst. Den Bereich kannst du danach am Gerät setzen. Fragt Home Assistant dabei, ob
   es Entitäts-IDs neu erstellen soll, lehne ab.

Ein Neustart ist beim ersten Einbau nicht nötig. Erscheint die Integration in Schritt 2 nicht, Home Assistant einmal
neu starten. **Nach einem Update** Home Assistant neu starten.

<details>
<summary>Andere Wege: über Link, mit HACS, von Hand</summary>

- **Die Suche findet sie nicht:** Marketplace → **Über Link hinzufügen** →
  `https://github.com/jdeixi/ha-byd-hvs-hvm-logger-integration` → **Hinzufügen** → in der Liste öffnen →
  **Installieren**. Das verlangt einmal die Verbindung mit einem GitHub-Konto.
- **Home Assistant vor 2026.11 (HACS):** HACS → Suche „BYD HVS/HVM Logger“, sonst ⋮ → **Benutzerdefinierte
  Repositories** → dieselbe Adresse, Typ **Integration** → herunterladen → Home Assistant neu starten.
- **Von Hand:** `byd_hvs_logger.zip` aus dem
  [neuesten Release](https://github.com/jdeixi/ha-byd-hvs-hvm-logger-integration/releases/latest) nach
  `/config/custom_components/byd_hvs_logger/` entpacken (die Dateien liegen in der Zip ganz oben), dann Home Assistant
  neu starten. Marketplace und HACS laden dieselbe Datei, daher die Download-Zahl.

</details>

## Einrichten

Der Dialog fragt vier Dinge. Die Vorgaben passen für die meisten Anlagen.

| Feld | Vorgabe | Bedeutung |
|---|---|---|
| Abfrageintervall (s) | 0 | 0 = aus, dann gilt das Intervall von byd_hvs. Sonst 10–600 s. |
| BMS-Log lesen alle (h) | 3 | 0 = aus, sonst 2, 3, 6, 12 oder 24 Stunden. |
| Adresse des Akkus | wie in byd_hvs | IP-Adresse oder Name des Akkus im Netzwerk. Nötig für das BMS-Log. |
| Port des Akkus | 8080 | Die Vorgabe passt fast immer. |

Über den Feldern steht die **Prüfliste**: ✓ gefunden, ✗ fehlt, – noch nicht prüfbar. Einrichten geht auch mit ✗; die
Integration erinnert dann unter „Reparaturen“ daran.

Alles Weitere steht unter **Einstellungen → Geräte & Dienste → BYD HVS/HVM Logger → Konfigurieren**:

| Einstellung | Wofür |
|---|---|
| BMS-Log lesen durch | „Integration (liest selbst)“ oder „Skript des Paketteils bmslog“ |
| Tagesarchiv schreiben durch | „Integration (schreibt selbst)“ oder „Skript des Paketteils archiv“ |
| Akku geladen – Energiezähler (Wechselrichter), Akku entladen – Energiezähler (Wechselrichter) | genauere Energie im Tagesarchiv, siehe „Akku-Energie vom Wechselrichter“ |
| Tageslogs – Ordner (Format des BYD-Loggers) | den feinen Verlauf als Dateien sichern, siehe „Tageslogs“ |
| Modul getauscht am | der Tag, an dem ein Modul getauscht wurde, siehe „Modul getauscht?“ |

Das Abfrageintervall lässt sich auch in der Karte Akku-Zellen („⏱ Abfrage“) und über die Entität „Abfrageintervall“
ändern, der Abstand für das BMS-Log über die Entität „BMS-Log lesen“.

## Entitäten

Alle hängen am Gerät „BYD HVS/HVM Logger“. Nur die vier Kennzahl-Sensoren hängen am Gerät des Akkus von byd_hvs.

| Entität | Art | Zeigt |
|---|---|---|
| Tagesarchiv | Sensor (Diagnose) | neuester Tag im Archiv; sollte gestern sein |
| BMS letzte Kalibrierung | Sensor | Zeitpunkt der letzten SOC-Feinkalibrierung laut BMS |
| BMS-Log nächster Lesevorgang | Sensor (Diagnose) | wann das BMS-Log das nächste Mal gelesen wird |
| BMS-Log zuletzt angestoßen | Sensor (Diagnose) | wann es zuletzt gelesen wurde |
| Schwächstes Modul | Sensor, mV | Abstand des schwächsten Moduls zu den anderen bei leerem Akku |
| Nutzbare Kapazität | Sensor, kWh | zuletzt gemessene Energie von voll bis leer |
| SOC-Sprung unten | Sensor, % | wie weit die Ladestand-Anzeige bei „leer“ danebenlag |
| Zellen-Spreizung | Sensor, mV | höchste minus tiefste Zelle |
| Schwächste Zelle Abweichung | Sensor, mV | tiefste Zelle minus Median aller Zellen |
| Tiefste Zellspannung | Sensor, V | tiefste Zelle aller Türme |
| Höchste Zellspannung | Sensor, V | höchste Zelle aller Türme |
| Ausgleich aufgeholt (experimentell) | Sensor, Ah | **ab Werk deaktiviert** |
| Rückstand je Modul (experimentell) | Sensor, Ah | **ab Werk deaktiviert** |
| Abfrageintervall | Zahl, s | 0 = aus, sonst 10–600 |
| BMS-Log lesen | Auswahl | aus, alle 2, 3, 6, 12 oder 24 h |
| BMS-Log jetzt lesen | Knopf | liest sofort, statt auf den nächsten Abstand zu warten |
| Tagesarchiv jetzt schreiben | Knopf | holt fehlende Tage der letzten 9 Tage nach |
| Tageslogs von heute schreiben | Knopf | nur verfügbar, wenn ein Ordner für die Tageslogs eingetragen ist |

## Einzelheiten

### <a id="tagesarchiv-ab-040"></a>Tagesarchiv

Jede Nacht ab 00:20 schreibt die Integration den Vortag aus der Datenbank von Home Assistant nach
`/config/byd_hvs_logger/archiv/`. Die Karte Akku-Zellen liest es für „Tag abspielen“ und „Verlauf & Bericht“.

- **Verpasste Nächte:** Alle 5 Minuten prüft die Integration, ob ein Lauf fällig ist. War Home Assistant um 00:20
  aus, läuft er kurz nach dem Start. Je Lauf werden fehlende Tage der letzten 9 Tage geschrieben und Kennzahlen
  älterer Tage bis zu 25 Sekunden lang nachgerechnet.
- **Von Hand:** Knopf „Tagesarchiv jetzt schreiben“.
- **Datenbank:** Die Integration liest nur, über den Recorder von Home Assistant, mit dessen eigener Verbindung. Darum
  geht es mit SQLite, MariaDB/MySQL und PostgreSQL, ohne Passwort und ohne eigenen Treiber. Die Datei der Datenbank
  öffnet sie nie selbst.
- **Mehrere Türme:** Das Archiv hat auch Ladestand und Link-Spannung je Turm (aus `tower_<t>_soc_diagnosis` und
  `tower_<t>_output_voltage` von byd_hvs). Die Karte zeigt damit je Turm eine Ladestand-Linie und „getrennt“. Tage,
  die eine Version vor 1.1.0 geschrieben hat, bleiben ohne diese Werte.
- **Leistung in kW oder MW:** Ab 1.6.0 rechnet die Integration das für Tagesarchiv und Tageslogs um. Schon geschriebene Tage
  ändern sich nicht.
- **Temperaturen in °F oder K:** Ab 1.6.2 stehen sie in Tagesarchiv und Tageslogs immer in °C, auch wenn Home Assistant °F
  oder K anzeigt. Schon geschriebene Tage ändern sich nicht.
- **Modul ausgebaut oder dazugebaut:** Ab 1.6.2 zählt für jeden Tag, welche Module es da gab. Bis 1.6.1 fehlten ab dem zweiten
  Tag nach einem Ausbau alle Tage. Was Home Assistant davon noch hat (höchstens 9 Tage), holt der nächste Lauf nach.
- **Sensoren von byd_hvs mit anderem Namen:** Ab 1.6.4 findet die Integration sie über ihre Kennung, auch nach einem Umbenennen. Bis 1.6.3
  schrieb sie dann Tage ohne Ladestand und Leistung und meldete Erfolg. Was Home Assistant noch hat (höchstens 9 Tage), holt der nächste Lauf
  nach. Fehlt der Ladestand oder die Leistung ganz (Sensor deaktiviert), sichert sie die Zellwerte und meldet einen Fehler. Das Skript des
  Kartenpakets kennt nur die üblichen Namen.
- **`index.json` beschädigt oder weg:** Ab 1.6.4 bricht der Lauf mit einer Meldung ab und überschreibt nichts. Die Datei aus einer Sicherung
  zurückholen. Bis 1.6.3 begann das Verzeichnis dann neu, und die Karte kannte nur noch die letzten Tage.
- **Fehler** (zum Beispiel keine Modul-Sensoren von byd_hvs, Recorder läuft nicht) erscheinen als Meldung „Akku-Tagesarchiv
  fehlgeschlagen“ in der Seitenleiste. Die Integration versucht es stündlich neu; bei Erfolg verschwindet die Meldung.
- **Sensor „Tagesarchiv“:** Zustand = neuester Tag im Archiv. Ist das nicht gestern, fehlt etwas.

<details>
<summary>Attribute des Sensors „Tagesarchiv“</summary>

| Attribut | Bedeutung |
|---|---|
| `tage`, `geaendert` | Zahl der Tage im Archiv, letzte Änderung |
| `archiv_quelle` | `intern` = die Integration schreibt, `skript` = das Skript des Kartenpakets |
| `letzter_lauf`, `letzter_lauf_ok`, `ergebnis`, `schreibt_gerade` | Stand des letzten Laufs |
| `energie_quelle`, `energie_zaehler`, `tage_energie_zaehler` | woher die Akku-Energie kommt (`bms` oder `wechselrichter`) |
| `tageslogs_ordner`, `tageslogs_heute` | Stand der Tageslogs |

</details>

### <a id="bms-ereignislog-ab-020"></a>BMS-Ereignislog

Die Integration liest das Ereignislog direkt aus dem Akku, schreibt es in eine SQLite-Datenbank und liefert die Liste
an das Fenster „BMS-Log“ der Karte.

- **Abstand:** Auswahl „BMS-Log lesen“ (aus, alle 2, 3, 6, 12 oder 24 h; Vorgabe 3 h) oder Knopf „BMS-Log jetzt
  lesen“. Kürzer als 2 h bringt meist nichts: Der Akku beginnt erst nach etwa 1,5 h Ruhe wieder bei den neuesten
  Einträgen.
- **Schonend:** Je Lauf nur bis zu schon Bekanntem, höchstens 25 Seiten, in Häppchen mit Pausen, damit byd_hvs weiter
  abfragen kann. Die eigene Abfrage („⏱ Abfrage“) setzt so lange aus. Die Karte zeigt währenddessen „Lesevorgang
  läuft seit …“.
- **Erster Lauf:** Er holt höchstens 500 Einträge je Turm. Ältere liest auch kein späterer Lauf nach. Den ganzen Verlauf holt einmal das Skript
  des Kartenpakets (`read --pages 5000`). Wird ein Lauf abgebrochen (Integration neu geladen, Akku nicht erreichbar), liest der nächste ab
  1.6.4 nach, was fehlt.
- **Mehrere Türme:** Haben zwei Türme genau denselben Eintrag, steht er nur beim ersten. Bis 1.6.3 hörte das Lesen des zweiten Turms dort auf, und
  ältere neue Einträge fehlten. Geprüft nur an einem nachgebauten Akku.
- **Fehlversuch:** Ist der Akku nicht erreichbar, versucht es die Integration einmal nach 30 Minuten wieder. Danach
  gilt der gewählte Abstand.
- **Uhr des Akkus:** Ihr Versatz wird gemessen und herausgerechnet. Wird sie gestellt (um mindestens eine Minute), stimmen ab 1.6.2 auch
  die Einträge von davor, die erst danach gelesen werden. Schon gespeicherte Einträge bleiben, wie sie sind.
- **Adresse des Akkus:** steht in den eigenen Einstellungen („Adresse des Akkus“, „Port des Akkus“). Vorgeschlagen
  wird die Adresse, die byd_hvs abfragt. Bekommt der Akku eine andere Adresse, hier **und** in byd_hvs ändern.
  Geprüft wird beim Speichern nur die Form, verbunden wird erst beim Lesen.
- **Sensor „BMS letzte Kalibrierung“:** Zeitpunkt der letzten SOC-Feinkalibrierung. Die Zusammenfassung in den
  Attributen wird stündlich und nach jedem Lesen neu berechnet.

Was die Integration entschlüsselt:

- **Fein- und Grobkalibrierung** des Ladestands mit angezeigtem Wert und Ziel, Spannungen, Strom, Zellen und
  Temperaturen. Der Zusatztext heißt „angezeigt 6 % · Ziel 9 %“, am Ende einer Kalibrierung mit „(Rest)“. Bei der
  Feinkalibrierung springt der Ladestand nicht: Das BMS führt die Anzeige danach schrittweise nach. Bei der
  Grobkalibrierung ist das nicht nachgemessen. Nur die Sprünge an den Enden (auf 1 oder 100 %) haben einen Pfeil.
- **„Events additional info“**, den Zusatzeintrag zu jedem „Events record“: SOC, SoH, Akku- und Ausgangsspannung,
  Nummer der höchsten und tiefsten Zelle, des wärmsten und kältesten Fühlers und die anstehenden Warnungen des BMS.
- Grobkalibrierungen bleiben über 90 Tage hinaus in der Liste. Der Sensor zählt nur Feinkalibrierungen.

<details>
<summary>Attribute des Sensors „BMS letzte Kalibrierung“</summary>

| Attribut | Bedeutung |
|---|---|
| `letzte_kalibrierung_soc`, `letzte_kalibrierung_umin_mv` | Ladestand vorher und Ziel („6 → 9 %“), tiefste Zellspannung dabei |
| `kalibrierungen`, `kalibrierungen_30_tage` | Liste und Zahl der Feinkalibrierungen; die Karten bauen ihren Text aus `kalibrierungen` |
| `ereignisse_24h`, `letzter_fehler` | Ereignisse des letzten Tages, letzter Fehler laut BMS |
| `akku_uhr_versatz_s` | Versatz der Akku-Uhr in Sekunden |
| `letzter_lauf`, `anzahl`, `von`, `bis` | Stand der Datenbank |
| `quelle`, `liest_gerade` | `intern` oder `skript`; ob gerade gelesen wird |

</details>

### <a id="frühwarnung-ab-030"></a>Frühwarnung

Drei Sensoren mit Langzeitstatistik. Der Blueprint `byd_akku_fruehwarnung.yaml` des Kartenpakets meldet sich damit.

- **„Schwächstes Modul“** (mV): tiefste Zelle des Moduls minus Median seines Turms beim tiefsten Ladestand des Tages.
  Gezeigt wird der Median der letzten 7 Tage, an denen der Ladestand bis 10 % fiel. So bleibt der Wert über die
  Jahreszeiten vergleichbar. Gesunde Module liegen bei −5 bis −20 mV.
- **„Nutzbare Kapazität“** (kWh): zuletzt gemessene Energie von voll bis leer, sonst von leer bis voll. Leer heißt:
  Die tiefste Zelle erreicht etwa 2,85 V und das BMS setzt 1 %. Voll heißt: Die höchste Zelle erreicht etwa 3,65 V
  und das BMS setzt 100 %. Ungefähre Messungen, bei denen der Akku nur fast leer wurde (ab 1.6.2 im Tagesarchiv, in der Karte mit „≈“),
  zählen hier nicht.
- **„SOC-Sprung unten“** (Prozentpunkte): Beim Erreichen von „leer“ zeigte das BMS zuletzt noch so viel und setzte
  dann auf 1 %. Ein großer Sprung heißt: Das BMS rechnet mit mehr Energie, als die schwächste Zelle hergibt.

Die ersten beiden kommen aus dem Tagesarchiv (`index.json`, nachts geschrieben), der dritte aus dem BMS-Log.

**Modul getauscht?** Trag den Tag unter „Konfigurieren“ bei „Modul getauscht am“ ein. „Schwächstes Modul“, „Ausgleich
aufgeholt“ und „Rückstand je Modul“ zählen dann nur, was nach diesem Tag kam. „Schwächstes Modul“ ist danach leer, bis
der Akku einmal auf höchstens 10 % war; „Rückstand je Modul“ lernt neu. Einen Tausch gegen ein gleiches Modul kann die
Integration nicht selbst erkennen. Das Datum gilt für alle Türme. Zum Löschen den Haken bei „Datum „Modul getauscht am“ löschen“ setzen. Hat sich die Zahl der Module geändert, lernt
„Rückstand je Modul“ von selbst neu, nach einem Ausbau etwa einen Tag später. Bis 1.6.2 kam nach einem Ausbau kein Wert, solange Home
Assistant den Sensor des alten Moduls noch kannte. Ab 1.6.3 zählt die Modulzahl, die der Akku selbst meldet; dafür muss der Recorder
`sensor.byd_modules` von byd_hvs aufzeichnen (die Vorgabe).

<details>
<summary>Attribute der drei Sensoren</summary>

| Sensor | Attribute |
|---|---|
| Schwächstes Modul | `turm`, `modul`, `letzter_tag`, `letzter_wert_mv`, `vergleich_mv` und `aenderung_mv` (gegenüber den vergleichbaren Tagen 30–60 Tage davor), `module_mv` (alle Module), `soc_grenze` (gezählt werden nur Tage, an denen der Ladestand bis höchstens so tief fiel, in %), `modul_getauscht_am` (das eingetragene Tauschdatum, ab 1.6.0, nur wenn gesetzt) |
| Nutzbare Kapazität | `entnommen_kwh`, `geladen_kwh` (je mit Datum), `kwh_je_100_soc` (Entladeenergie je 100 Punkte der SOC-Anzeige, gemessen zwischen 30 und 95 %), `nenn_kwh` und `anteil_nenn_prozent` (aus Akkutyp und Modulzahl von byd_hvs) |
| SOC-Sprung unten | `zeit`, `soc_vorher`, `ziel`, `umin_mv`, `mittel_letzte_5`, `oben_punkte` |

</details>

### <a id="kennzahl-sensoren-ab-090"></a>Kennzahl-Sensoren

Vier Sensoren über alle Zellen aller Türme. Die Integration legt sie an, ohne Datei, ohne `configuration.yaml` und
ohne Neustart. Das YAML-Paket `helfer/byd_akku_zellen.yaml` und die vier Template-Helfer des Kartenpakets braucht es
damit nicht mehr.

| Sensor | Entitäts-ID | Wert |
|---|---|---|
| Zellen-Spreizung | `sensor.akku_zellen_spreizung` | höchste − tiefste Zelle, mV |
| Schwächste Zelle Abweichung | `sensor.akku_schwachste_zelle_abweichung` | tiefste Zelle − Median aller Zellen, mV (negativ = die Zelle liegt darunter) |
| Tiefste Zellspannung | `sensor.akku_tiefste_zellspannung` | V |
| Höchste Zellspannung | `sensor.akku_hochste_zellspannung` | V |

- **Feste Entitäts-IDs**, auch wenn Home Assistant auf Englisch läuft: Karten, Blueprints und der Importer des Pakets
  erwarten genau diese.
- **Voraussetzung:** byd_hvs mit „Zelldaten pro Modul aggregieren“. Gerechnet wird wie in den Vorlagen des Pakets:
  dieselben Einheiten, dasselbe Runden, „nicht verfügbar“, sobald weniger als 90 % der Zellen da sind. Es gibt einen
  Wert je Abfrage von byd_hvs.
- **Du hast die Sensoren schon** (YAML-Paket oder Template-Helfer)? Dann ändert sich nichts. Ist eine der vier IDs
  belegt, legt die Integration diesen Sensor nicht an und fasst deinen nicht an. Es entsteht kein `…_2`.
- **Gerät:** Die vier hängen am Gerät des Akkus von byd_hvs und heißen darum z. B. „BYD Akku Zellen-Spreizung“. Gibt
  es kein Gerät von byd_hvs, hängen sie am Gerät der Integration. Schaltet man byd_hvs aus, sind die vier mit dem
  Gerät aus. Schaltet man es wieder ein, sind sie nach etwa 30 Sekunden zurück, ohne Neustart.
- **Ohne die byd_hvs-Sensoren „Modules“ und „Towers“:** Sind sie deaktiviert, zählt die Integration Türme und Module
  an den Modul-Sensoren ab (auch deaktivierte Module zählen mit, die 90-%-Prüfung bleibt). Fehlt auch „Module Cell
  Count“, ist das größte Modul das Maß. Andere Teile des Pakets brauchen diese Sensoren weiter; ein Hinweis unter
  „Reparaturen“ nennt sie.
- Unter „Diagnosedaten herunterladen“ steht je Sensor, ob er von der Integration kommt oder wem die ID sonst gehört.

Der Umstieg vom YAML-Paket steht unter „Umstieg von älteren Ständen“.

### Abfrageintervall

Alle N Sekunden ruft die Integration `homeassistant.update_entity` für eine aktivierte Entität von byd_hvs auf. Weil
byd_hvs alle Werte gemeinsam abfragt, kommen damit alle neu. An byd_hvs wird nichts geändert.

- **Einstellen:** in der Karte Akku-Zellen („⏱ Abfrage“), über die Entität „Abfrageintervall“ oder unter
  „Konfigurieren“. 0 = aus, dann gilt das Intervall von byd_hvs.
- **Nur häufiger, nicht seltener:** Die Integration kann die Abfrage nur häufiger machen als das Intervall von
  byd_hvs. Wer sie über die Karte steuern will, stellt byd_hvs selbst auf einen großen Wert (z. B. 600 s, die
  Vorgabe).
- **Nicht kürzer als nötig:** Das Akku-Steuergerät (BMU) verträgt meist nur eine Verbindung.
- **Schneller als etwa 20 s geht es nicht.** Gemessen an einer HVS 12,8: Ein Auslesen dauert rund 9 s. byd_hvs mit
  20 s lieferte alle 29 s, mit der Integration auf 10 s alle 19 s und auf 20 s alle 20 s. byd_hvs wartet je Turm 4 s,
  bei über 128 Zellen 8 s, Türme nacheinander, und Home Assistant lässt danach 10 s Pause. Daraus gerechnet: 3 Türme
  mit je höchstens 128 Zellen etwa alle 24 s, 2 oder 3 Türme mit mehr Zellen alle 28 bzw. 37 s.

### <a id="sagt-was-fehlt-ab-080"></a>Sagt, was fehlt

Die Integration prüft, ob alles da ist, was Karten, Tagesarchiv und BMS-Log brauchen. Sie liest dafür nur und ändert
nichts.

**Hinweise unter Einstellungen → Reparaturen.** Sechs Fälle, die sie sicher erkennt:

| Hinweis | Lösung |
|---|---|
| byd_hvs ist nicht eingerichtet | byd_hvs installieren und hinzufügen |
| byd_hvs: Modul-Sensoren fehlen | in byd_hvs „Zelldaten pro Modul aggregieren“ einschalten |
| byd_hvs: Balancing-Sensor ist deaktiviert | in byd_hvs den Sensor „Balancing Status“ aktivieren, je Turm einer |
| Adresse des Akkus fehlt | unter „Konfigurieren“ eintragen, oder „BMS-Log lesen alle (h)“ auf 0 stellen |
| Kennzahl-Sensoren liefern nichts mehr | die genannten Sensoren unter „Entitäten“ löschen; die Integration legt sie dann selbst an |
| byd_hvs: Sensoren für Türme oder Module sind deaktiviert | in byd_hvs „Modules“, „Module Cell Count“ und bei mehreren Türmen „Towers“ aktivieren |

- Jeder Hinweis nennt die Folge und den Weg, mit Links zu den richtigen Seiten. Er verschwindet **von selbst**, sobald
  die Ursache weg ist, ohne Neustart.
- Wer einen Hinweis nicht braucht, klickt darin auf **Ignorieren**. Das bleibt so, auch nach einem Neustart. Beim
  Balancing-Sensor und bei den Sensoren für Türme und Module ist das eine übliche Wahl.
- **Kein Fehlalarm:** Geprüft wird erst 2 Minuten nach dem Start von Home Assistant, und ein Befund muss eine Minute
  später noch gelten. Ist der Akku gerade nicht erreichbar, behauptet die Integration nicht, dass Sensoren fehlen.
- **Prüfliste in den Dialogen:** Beim Einrichten und unter „Konfigurieren“ steht dieselbe Prüfung: byd_hvs
  eingerichtet, liefert Werte, Modul-Sensoren, Balancing-Sensor, Recorder von Home Assistant läuft.
- **Was sie nicht meldet:** veraltete oder doppelt geladene Karten, ältere Blueprints und fehlende Helfer. Das sieht
  die Integration nicht sicher; die Karten zeigen fehlende Helfer selbst.

**Diagnosedaten** für einen Forenbeitrag oder ein GitHub-Issue: Einstellungen → Geräte & Dienste → BYD HVS/HVM Logger
→ ⋮ → **Diagnosedaten herunterladen**.

- **Drin stehen:** Versionen (diese Integration, byd_hvs, Home Assistant), das Ergebnis der Prüfung, die
  Einstellungen, welche Arten von byd_hvs-Sensoren es gibt, der Zustand von BMS-Log und Tagesarchiv mit der letzten
  Meldung, die Automationen des Pakets (ein/aus, zuletzt ausgelöst) und die Helfer `…akku_…` mit ihrem Zustand.
- **Nicht drin:** Seriennummer (auch nicht als Teil einer Entitäts-ID), volle MAC-Adressen und die meisten ähnlich
  langen Kennungen anderer Geräte in Entitäts-IDs, die Adresse des Akkus (nur, ob eine eingetragen ist), der Ordner
  der Tageslogs, Rechner- und Benutzername einer Datenbank im Netz, Namen eigener Automationen, der Inhalt von
  Text-Helfern.
- **Trotzdem kurz durchsehen:** Kurze Kennungen, wie die 6 Zeichen in `sensor.shellyplug_s_…`, und solche mit wenigen
  Ziffern können stehen bleiben. Wer mit einer Version vor 1.5.5 Diagnosedaten veröffentlicht hat, sollte die Datei
  dort prüfen.

### <a id="akku-energie-vom-wechselrichter-ab-050"></a>Akku-Energie vom Wechselrichter

Das BMS kann bei kleiner Last zu wenig Strom melden. Gemessen an einer HVS 12,8: nachts bis etwa 0,08 A, übers Jahr
etwa 7 % der Akku-Energie; Energiebilanz des Wechselrichters und Smart Meter bestätigen die Zähler. Die Energiezähler
des Wechselrichters sind genauer.

- **Einstellen:** „Akku geladen – Energiezähler (Wechselrichter)“ und „Akku entladen – Energiezähler
  (Wechselrichter)“, beide oder keiner. Es müssen Energie-Sensoren mit Langzeitstatistik sein. Gilt, wenn die
  Integration das Archiv schreibt.
- **Fronius:** mit fronius_modbus „Speicher-Ladeenergie gesamt“ und „Speicher-Entladeenergie gesamt“. Mit der
  Integration „SunSpec“ gehen auch `…_mppt_module_2_lifetime_energy` und `…_mppt_module_3_lifetime_energy` (an einer
  Anlage verglichen: Stunde für Stunde gleich).
- **Prüfung beim Speichern:** Zähler gegen BMS über die letzten 30 Archivtage. Erwartet wird ein Verhältnis von 0,8
  bis 1,3 (typisch 1,0–1,1) und höchstens 30 % der Zählerenergie in Stunden, in denen das BMS klar in die andere
  Richtung arbeitet. Sonst meldet der Dialog einen Fehler (vertauscht, falscher Sensor).
- **Danach** rechnet die Integration sofort alle Archivtage neu (Sekunden): geladen und entladen, Kapazitäts-Messungen,
  kWh je 100 %, also auch „Nutzbare Kapazität“. Quelle sind die Stundenwerte der Langzeitstatistik; innerhalb der
  Stunde wird nach dem Leistungsverlauf des BMS verteilt (gegen 5-Minuten-Werte aus Solar.web: Kapazitätsfenster
  ±0,1 kWh). Stunden mit Lücke oder Ausreißer bleiben beim BMS.
- **Zurück:** Felder leeren = wieder Energie vom BMS. Die BMS-Werte bleiben im Index (`ein_b`, `eout_b`), `es` sagt
  die Quelle des Tages.
- **Zähler nicht lesbar** (umbenannt, entfernt, andere Einheit): Der Lauf schreibt den Tag trotzdem mit BMS-Energie,
  meldet „Akku-Tagesarchiv fehlgeschlagen“ mit dem Grund und versucht es stündlich neu. Ältere Tage bleiben
  unverändert.

### <a id="tageslogs-im-format-des-byd-loggers-ab-070-optional"></a>Tageslogs im Format des BYD-Loggers

Das Tagesarchiv hat alle 2 Minuten einen Wert, ohne Strom, Zählerstände und einzelne Temperaturen. Den feinen Verlauf
(jede Abfrage, etwa alle 20 s) löscht Home Assistant nach etwa 10 Tagen. Mit dieser Option schreibt der Nachtlauf ihn
vorher als Dateien weg, aufgebaut wie die Tageslogs des „BYD-Logger mit Ladeleistungsbegrenzung“. Der BYD-Logger lädt
sie über „Logdatei laden“ → `JJJJMMTT_BATT.log`.

- **Voraussetzung:** HVS mit 1 bis 3 Türmen, und die Integration schreibt das Archiv. Bei HVM, mehr als drei Türmen
  oder Türmen mit verschieden vielen Modulen geht es nicht; der Dialog sagt, woran es liegt.
- **Einschalten:** Konfigurieren → „Tageslogs – Ordner (Format des BYD-Loggers)“ → den vollständigen Pfad
  **eintippen**. Leer = aus. Den Ordner muss es schon geben; beim Speichern prüft der Dialog, ob er da und
  beschreibbar ist.
- **Ablauf:** gleich nach dem Speichern die letzten 9 Tage, danach jede Nacht ab 00:20 der Vortag. Der Knopf
  „Tageslogs von heute schreiben“ schreibt den laufenden Tag bis jetzt; der Nachtlauf ersetzt ihn durch den ganzen
  Tag. Die Tageslogs kommen erst, wenn das Tagesarchiv geschrieben ist, und können es nicht stören.
- **Die Seriennummer des Akkus steht in der Kopfzeile**, wie beim Logger: die Dateien nicht öffentlich teilen.

Welcher Ordner:

| System | Ordner |
|---|---|
| Home Assistant OS | eine eingebundene Freigabe: Einstellungen → System → Speicher → Netzwerkspeicher hinzufügen, Verwendung „Freigabe“ → `/share/<Name>` |
| Home Assistant Container (Docker) | die Freigabe am Rechner einhängen, den Ordner als Volume in den Container geben (z. B. `/mnt/nas/akkulogs:/media/akkulogs`) und einen **Unterordner** aus Sicht des Containers eintragen, z. B. `/media/akkulogs/byd` |
| Home Assistant Core | der Pfad am Rechner selbst |
| ohne Netzwerkspeicher | `/config/byd_hvs_logger/tage` wird von selbst angelegt, landet aber in jeder Sicherung (rund 6 MB je Tag, 2,2 GB im Jahr) |

Unter `/config/www` schreibt die Integration nicht: Dort wäre alles ohne Anmeldung abrufbar.

<details>
<summary>Dateien, mehrere Türme, Fehlerfälle und Grenzen</summary>

- **Dateien je Tag:** `JJJJMMTT_BATT.log` (nennt die Datendateien), `JJJJMMTT_BYD_BMS1.log` (Ladestand mit
  Kommastelle, Leistung, Spannung, Strom, Temperatur min/max, Zell-Kennzahlen, Modul-Mittel, jede Zelle),
  `JJJJMMTT_BYD_BMS1_SEC.log` (Ausgangsspannung, Zählerstände geladen/entladen, Ausgleich je Zelle). Dazu
  `JJJJMMTT_BYD_BMS1_HA.log` mit dem, was Home Assistant mehr weiß: jeder Temperaturfühler, SOH, Zustand und
  Fehlernummer des BMS, Nummer der tiefsten und höchsten Zelle. Gleiche Zeilen und Zeitstempel wie `…_BYD_BMS1.log`.
- **Mehrere Türme:** je Turm ein eigener Satz `…_BYD_BMS2.log`, `…_BYD_BMS2_SEC.log`, `…_BYD_BMS2_HA.log` usw.,
  aufgebaut wie bei einem Turm, Zellen und Module je Turm ab 1; `BATT.log` nennt alle. Alle Dateien eines Tages haben
  dieselben Zeitstempel (eine Zeile nur, wenn alle Türme vollständig sind). Die Leistung kommt von der Anlage,
  Spannung, Strom, Temperatur und Ausgangsspannung vom Turm.
- **Wie weit geprüft:** verglichen mit 301 Tagen echter Logs einer HVS 12,8; der BYD-Logger lädt die Dateien (mit
  einem Tag getestet). An einer echten Anlage mit 2 Türmen (HVS, Home Assistant Container) werden die Tageslogs
  geschrieben, der BYD-Logger lädt sie, und laut Rückmeldung passten die Werte eines Tages zu dessen eigenen Dateien
  (die Messungen liegen nur weiter auseinander). **3 Türme: an keiner echten Anlage gelaufen**, die Entitäts-IDs für
  Turm 3 sind aus dem Namensmuster von byd_hvs erschlossen.
- **Ordner nicht erreichbar oder ein Sensor fehlt:** Die Meldung „Akku-Tagesarchiv fehlgeschlagen“ nennt den Grund.
  Die Integration versucht es stündlich neu und holt die Tage nach, solange Home Assistant die Werte noch hat.
- **Fehlende Freigabe:** Ein Ordner außerhalb von `/config/byd_hvs_logger/` wird nie von selbst angelegt, damit eine
  fehlende Freigabe auffällt. Lag der Ordner zuletzt auf einem eingebundenen Netzwerkspeicher und ist der gerade
  nicht eingehängt, wird nichts geschrieben: Home Assistant kann dann einen leeren Ordner gleichen Namens auf der
  eigenen Platte zurücklassen, und mit Dateien darin könnte es die Freigabe erst wieder einhängen, wenn er leer ist.
  Hast du den Netzwerkspeicher absichtlich entfernt, trag einen anderen Ordner ein. Mit Home Assistant Container
  erkennt die Integration eine fehlende Freigabe so nicht (ein Volume gilt im Container immer als eingehängt). Darum
  dort der Unterordner: Ist die Freigabe nicht verbunden, fehlt auch er, und die Integration schreibt nichts, statt
  die Platte des Rechners zu füllen.
- **Vorhandene Dateien** aus anderer Quelle (z. B. vom BYD-Logger selbst) werden nie überschrieben; der Tag wird
  ausgelassen und im Ergebnis genannt. Was sie selbst geschrieben hat, merkt sich die Integration in
  `/config/byd_hvs_logger/archiv/tageslogs.json`. Diese Datei nicht löschen: Ohne sie gelten auch die eigenen Dateien
  als fremd und werden nicht mehr ersetzt.
- **Lange unveränderte Werte:** Home Assistant löscht nach der Aufbewahrungszeit auch den letzten Stand eines Sensors,
  der sich seither nicht geändert hat (Akku in Ruhe: Leistung 0, gleiche Temperatur). Dann nimmt die Integration den
  Zustand, den Home Assistant gerade zeigt, wenn er schon vor dem Zeitpunkt so war, sonst den Stand vom Ende des
  Vortags.
- **Unterschiede zum BYD-Logger:** Home Assistant fragt etwa alle 20 s ab, der Logger alle rund 11 s. Die
  Ausgleichs-Worte 11 und 12 stehen auf 0, FWA und FWB sind gleich (Home Assistant kennt nur die aktive Firmware).
  Die Zeit ist Ortszeit ohne Zone wie beim Logger.
- **Nötige Sensoren von byd_hvs:** Leistung, Strom, Akku- und Ausgangsspannung, Temperatur min/max, vom Turm
  `soc_diagnosis`, `min_cell_voltage_mv`, `max_cell_voltage_mv`, `charge_total`, `discharge_total`. Bei 2 oder 3
  Türmen statt Strom, Spannungen und Temperatur der Anlage die des Turms (`tower_<t>_battery_voltage`, `…_current`,
  `…_temperature_min_cell`, `…_temperature_max_cell`, `…_output_voltage`). Ob byd_hvs diese eingeschaltet anlegt, ist
  bei mehreren Türmen nicht geprüft.

</details>

### <a id="alte-tage-aus-dem-byd-logger-ab-060"></a>Alte Tage aus dem BYD-Logger

Die Karte **Daten-Import** des Kartenpakets (ab Paket 1.19.0) rechnet die Tageslogs des „BYD-Logger mit
Ladeleistungsbegrenzung“ im Browser um und schickt die Tage an die Integration.

- Nur mit Administrator-Konto.
- Vorhandene Tage werden nie überschrieben. Beim Rückgängigmachen verschwinden nur Tage, die allein aus dem Logger
  stammen.
- Bei mehreren Türmen schickt die Karte (ab Paket 1.41.0) auch Ladestand und Link-Spannung je Turm mit.
- Die Kennzahlen für „Verlauf & Bericht“ rechnet der nächtliche Lauf nach, bis zu 25 Sekunden je Nacht, bei vielen
  Tagen also über mehrere Nächte.

### Experimentell: Ausgleich und Rückstand je Modul

Zwei Sensoren zum Ausprobieren. Beide sind **ab Werk deaktiviert** und haben keine Langzeitstatistik. Die Karte
Akku-Zellen zeigt ihre Werte im Modulkasten, solange sie aktiviert sind.

**Einschalten:** Einstellungen → Geräte & Dienste → BYD HVS/HVM Logger → Entitäten → den Sensor anklicken → ⚙ →
**Aktivieren**. Home Assistant lädt die Integration nach 30 Sekunden neu.

**„Ausgleich aufgeholt (experimentell)“** (Ah): wie viel jedes Modul in 30 Tagen gegenüber dem Median seines Turms
durch den Ausgleich (Balancing) aufgeholt hat.

- Gerechnet aus den Ausgleichsminuten je Zelle im Tagesarchiv: je Tag Turm-Median minus Minuten des Moduls, mal
  Ausgleichsstrom (66 mA, gemessen an einer HVS, ±15 %; bei HVM nicht gemessen).
- + = aufgeholt (die anderen Module wurden mehr ausgeglichen), − = mehr ausgeglichen als der Median.
- **Keine Messung:** Wo ein Modul steht, sagt der Wert nicht, nur ob und wie viel der Ausgleich es verschiebt.
- Zustand: das Modul mit dem größten Wert.

**„Rückstand je Modul (experimentell)“** (Ah, mit Spanne): wie viel Ladung ein Modul weniger hat als der Median der
Module seines Turms. + = weniger geladen, − = mehr.

- **Gemessen beim Laden:** Jede Zelle kreuzt bei etwa 60 % Ladestand eine kleine Stufe in der Spannung
  (3338/3343/3348 mV). Wo die Zellen eines Moduls sie später kreuzen als die übrigen, fehlt ihnen Ladung. Der Abstand
  in Ah ist der Rückstand. Gemessen wird nur bis 6 A Ladestrom.
- **Die Ladung muss vor der Stufe beginnen:** Beginnt sie erst in der Stufe oder weniger als 1 Ah davor (HVM: gut 2 Ah), zählt sie ab
  1.6.0 nicht, auch wenn das nur auf ein Modul zutrifft. Bis 1.5.5 kam dann fast 0 Ah heraus, auch wenn ein Modul
  zurücklag. Ein solcher Wert von früher bleibt gespeichert, die nächsten Messungen gleichen ihn nach und nach aus. Kurzes
  Entladen (über 0,3 A), eine Pause von mehr als 90 Sekunden oder eine Datenlücke von mehr als 3 Minuten lässt die Zählung neu
  beginnen. Passiert das kurz vor oder in der Stufe, fällt die Messung aus. Ab 1.6.1 zählt der Weg bis zum ersten Überschreiten
  der Stufe, auch wenn die Spannung danach noch einmal darunter fällt, etwa weil der Ladestrom kurz einbricht.
- **Sie muss auch weit genug gehen:** Ab 1.6.0 zählt die Ladung nur, wenn alle Module die Stufe kreuzen. Liegt eines weit zurück, muss
  sie deutlich über 60 % hinausgehen.
- **Widerstand je Zelle:** Vorher wird jede Zellspannung um Strom × Widerstand der Zelle berichtigt. Den Widerstand
  lernt die Integration selbst aus Stromsprüngen (mindestens 2 A zwischen zwei aufeinanderfolgenden Abfragen,
  Ladestand 30–90 %). Erst ab 100 Sprüngen misst sie.
- **Abfrageintervall:** Am schnellsten lernt sie mit 20 s. Mit 30–60 s lernt sie auch, bei 60 s etwa halb so schnell.
  Kommen die Werte seltener als alle 80 s, lernt sie nichts. Dass die Spannung einer Zelle nach einem Stromsprung
  noch etwas nachgibt, rechnet sie heraus (bestimmt an einer HVS).
- **Zwischen zwei Messungen** rechnet sie mit den Ausgleichsminuten weiter; eine neue Messung wird mit dem Stand
  gemittelt. Die Spanne (± Ah) wächst mit den Tagen seit der Messung. Nach 6 Wochen ohne Messung gibt es keine Zahl
  mehr, nach einer Lücke von über 2 Stunden in den Daten auch nicht, bis zur nächsten Messung.
- **Dauerverlust:** Verliert ein Modul jeden Tag etwas mehr Ladung als die übrigen, wächst sein Rückstand stetig. Die
  Integration lernt das aus den Messungen und rechnet es zwischen zwei Messungen mit ein. Weil auch ein etwas anderer
  Ausgleichsstrom als 66 mA wie ein Verlust aussähe, schätzt sie beides zusammen. Ein Verlust gilt erst ab 5
  Messungen über mindestens 21 Tage und nur, wenn er mindestens dreimal so groß ist wie seine Unsicherheit. Kleine
  Verluste brauchen länger, und wird jeden Tag gleich viel ausgeglichen, lässt er sich gar nicht trennen („lernt“
  bleibt stehen).
- **Rechnet** stündlich aus dem Recorder (SQLite, MariaDB, PostgreSQL) und nur, solange der Sensor aktiviert ist.
  Der erste Lauf kommt etwa 3 Minuten nach dem Einschalten und liest so weit zurück, wie der Recorder Daten hält
  (höchstens 10 Tage). Jeder Turm rechnet für sich, mit seinem eigenen Strom (`sensor.byd_tower_<t>_current`). Der
  Stand liegt in `.storage/byd_hvs_logger.modul_soc`.
- **Geprüft ist das nur an einer HVS**, beim Laden aus dem Netz mit weniger als 5 A im Winter, dazu an erfundenen
  Verläufen. Bei HVM, stärkerem Strom oder im Sommer ist es ungeprüft.
- **In der Karte:** „Rückstand ‹exp.› 1,0 Ah ±0,5“, „gleichauf“ (innerhalb der Spanne) oder der Status; ohne Ergebnis
  „noch offen“, „rechnet …“, „Fehler“ oder „keine Daten“ mit dem Grund im Tooltip. Im Modul-Fenster steht auch der
  Dauerverlust (Kartenpaket ab 1.61.6 für alle Anzeigen).

<details>
<summary>Attribute der beiden Sensoren</summary>

**Ausgleich aufgeholt**

| Attribut | Bedeutung |
|---|---|
| `turm`, `modul` | das Modul mit dem größten Wert |
| `bis`, `strom_ma` | neuester Tag, angesetzter Ausgleichsstrom |
| `module_ah_7`, `module_ah_30`, `module_ah_90` | alle Module über 7, 30 und 90 Kalendertage |
| `tage_7`, `tage_30`, `tage_90` | gezählte Tage je Turm |
| `tage_unvollstaendig_30` | nicht gezählte Tage: Turm mit anderer Modulzahl, oder ein importierter Logger-Tag, an dem nur das letzte Modul 0 Minuten hat (ältere Logger-Dateien hatten zu kurze Ausgleichswerte) |
| `modul_getauscht_am` | das eingetragene Tauschdatum, ab 1.6.0, nur wenn gesetzt |

**Rückstand je Modul**

| Attribut | Bedeutung |
|---|---|
| `turm`, `modul` | das Modul mit dem größten Rückstand |
| `tuerme` | Turmnummer je Listenplatz; fehlt einem Turm das Ergebnis, rutschen die übrigen nach vorn |
| `rueckstand_ah`, `spanne_ah`, `messwert_ah`, `gemessen_am` | je Turm und Modul |
| `status` | je Turm und Modul: `lernt`, `wartet`, `gemessen`, `gerechnet`, `zu_alt`, `unbekannt` |
| `ah_zelle`, `widerstand_spruenge`, `widerstand_bereit`, `widerstand_modul_mohm` | je Turm: Kapazität je Zelle, gelernte Sprünge, ob der Widerstand gelernt ist, Median je Modul gegen den Turm |
| `grund`, `uebersprungen`, `letzte_messung` | je Turm: warum die letzte Ladung nicht gemessen wurde (`strom`, `zellen`, `r`). `zellen` heißt auch: Die Ladung begann zu knapp unter der Stufe oder endete, bevor alle Module durch waren |
| `abfrage_abstand_s`, `abfrage_abstand_max_s` | je Turm der übliche Abstand der letzten Abfragen mit Strom (leer, bis fünf da sind, und nach dem Ändern des Intervalls) und die Grenze (80). Liegt der erste Wert darüber, lernt der Sensor so nicht. |
| `rechnet`, `letzter_lauf`, `fehler` | ob ein Lauf gerade liest; `letzter_lauf` leer = der erste Lauf steht aus |
| `ohne_ergebnis`, `hinweis` | Grund je ausgelassenem Turm (z. B. `keine_zellen`: ein Modul ohne Zellwerte in der letzten Stunde, nach einem Ausbau etwa einen Tag lang); `keine_module` = keine Modul-Sensoren im Recorder |
| `verlust_ah_tag`, `verlust_unsicherheit` | je Turm und Modul: + = verliert mehr als der Median der Module, − = weniger; leer, solange gelernt wird |
| `verlust_status` | `lernt`, `gelernt`, `keiner` (= sicher unter 30 mAh am Tag, bei HVM 65) |
| `verlust_grenze_ah_tag`, `verlust_messungen`, `verlust_tage`, `verlust_min` | je Turm: diese Grenze, Zahl der Messungen und Tage, Mindestwerte |
| `ausgleich_ma` | womit die Rechnung den Ausgleich ansetzt, sobald ein Verlust gelernt ist: ein Rechenwert, keine Strommessung |
| `modul_getauscht_am` | das eingetragene Tauschdatum, ab 1.6.0, nur wenn gesetzt |

</details>

## <a id="technisches"></a>Daten und Zugriff

- **Nichts wird nach außen geschickt.** Die Integration spricht nur mit dem Akku (Adresse aus den eigenen
  Einstellungen, Port 8080) und liest die Datenbank von Home Assistant nur.
- **Sie schreibt nur** in `/config/byd_hvs_logger/` (Tagesarchiv, Ereignisliste, BMS-Log-Datenbank) und, wenn du ihn
  einträgst, in den Ordner für die Tageslogs. Hat das Skript des Kartenpakets schon eine Datenbank
  `/config/byd_bmslog.db` angelegt, wird diese weiterverwendet.
- **Abruf nur mit Anmeldung**, wie die übrige API von Home Assistant: `GET /api/byd_hvs_logger/archiv/<index|JJJJMMTT>.json`
  und `GET /api/byd_hvs_logger/bmslog`. Andere Dateinamen gibt es nicht. Der Import alter Tage
  (`/api/byd_hvs_logger/archiv_import`) geht nur mit Administrator-Konto.
- **byd_hvs bleibt unberührt:** Die Integration nutzt nur dessen Entitäten und die Aktion „Entität aktualisieren“.
  Seinen Konfigurationseintrag liest sie nur für den Vorschlag der Akku-Adresse im Dialog. Geändert wird an byd_hvs
  nie etwas.
- **Gleichzeitiges Schreiben:** Eine Sperrdatei im Archivordner (`.akku_archiv.lock`) sorgt dafür, dass Integration
  und Skript nie gleichzeitig schreiben. Läuft gerade das BMS-Log-Skript, überspringt die Integration ihren Lauf.

## Umstieg von älteren Ständen

Nur für alle, die das Kartenpaket schon vor der Integration genutzt haben oder von einer alten Version kommen.

<details>
<summary>Von den Skripten des Kartenpakets auf die Integration</summary>

- **Wer schreibt und liest**, steht unter „Konfigurieren“: „Tagesarchiv schreiben durch“ und „BMS-Log lesen durch“.
  Ohne Einstellung bleibt es beim Skript, solange es dessen Aktion gibt (`shell_command.akku_archiv`,
  `shell_command.byd_bmslog_lesen`); sonst arbeitet die Integration selbst. Mit „Skript“ stoßen die Knöpfe diese
  Aktionen an.
- **Tagesarchiv:** Option auf „Integration“ stellen, das genügt. Das Archiv bleibt, wo es ist, und die Dateien sind
  Byte für Byte dieselben wie vom Skript (`archiv_core.py` wird aus `archiv/akku_archiv.py` erzeugt). Die Automation
  des Paketteils (ab Paket 1.9.0) erkennt das am Attribut `archiv_quelle: intern` und tut nichts mehr. Danach können
  `/config/scripts/akku_archiv.py` und `/config/packages/akku_archiv.yaml` weg (Home Assistant neu starten). Eine
  ältere `akku_archiv.yaml` (bis Paket 1.8.0) kennt das noch nicht: beim Umstieg gleich entfernen oder ersetzen,
  sonst schreiben um 00:20 beide. Das Skript liest nur SQLite.
- **BMS-Log:** Option auf „Integration“ stellen. Die Datenbank `/config/byd_bmslog.db` des Skripts wird
  weiterverwendet (sonst neu unter `/config/byd_hvs_logger/bmslog/byd_bmslog.db`). Danach können aus dem Paketteil
  bmslog `shell_command`, `command_line`-Sensor und Automation weg; die Karten finden den Sensor der Integration
  selbst. Das Skript bleibt nützlich für Exporte des BYD-Loggers (`import`) und einmal den ganzen Verlauf
  (`read --pages 5000`).
- **Kennzahl-Sensoren aus dem YAML-Paket oder den Template-Helfern:** Umsteigen ist freiwillig. Das YAML-Paket bzw.
  die Template-Helfer entfernen. Beim YAML-Paket danach Home Assistant neu starten und die verwaisten Sensoren unter
  Einstellungen → Geräte & Dienste → Entitäten löschen (ein Hinweis unter „Reparaturen“ nennt sie, mit je einem Link).
  Einen Knopf zum Löschen gibt es nicht: Die Einträge gehören nicht zur Integration, und eine Integration darf nur
  löschen, was sie selbst angelegt hat. Die Integration legt sie dann von selbst unter denselben IDs an. Verlauf und
  Langzeitstatistik hängen an der Entitäts-ID und laufen weiter; es fehlen nur die Minuten dazwischen.
- **Archiv und Ereignisliste lagen unter `/config/www`:** verschieben, `/config/www/akku-archiv/*` →
  `/config/byd_hvs_logger/archiv/` und `/config/www/byd-bmslog/ereignisse.json` →
  `/config/byd_hvs_logger/bmslog/ereignisse.json`, und in den Paketdateien die neuen Pfade eintragen.

</details>

<details>
<summary>Was sich beim Update von alten Versionen von selbst ändert</summary>

- **Von 0.8.0 oder älter:** Die Integration übernimmt die Adresse des Akkus einmal aus byd_hvs. Danach sieht sie nur
  noch in den eigenen Einstellungen nach.
- **Von 0.10.0 oder älter:** Die Kennzahl-Sensoren wechseln beim nächsten Start vom Gerät der Integration zum Gerät
  des Akkus. Entitäts-ID und Statistik bleiben.
- **Von 0.11.0 oder älter:** Das Tagesarchiv ging nur mit SQLite.
- **Tageslogs bis 0.8.0:** In `…_BYD_BMS1_SEC.log` standen die Bits jedes Ausgleichs-Worts gespiegelt. Schon
  geschriebene Tage schreibt der nächste Nachtlauf einmal neu, soweit Home Assistant ihren Verlauf noch ganz hat
  (meist 10 Tage). Ältere Dateien bleiben, wie sie sind.
- **BMS-Log:** Schon gespeicherte Einträge werden beim nächsten Start nachträglich entschlüsselt (Grobkalibrierung,
  „Events additional info“) und die Kalibrier-Texte einmal umgeschrieben.
- **Rückstand je Modul von 1.3.x oder 1.4.x:** Der erste Lauf rechnet die letzten 10 Tage aus dem Recorder einmal
  nach. Gelerntes bleibt.

</details>

Was sich in welcher Version geändert hat, steht bei den
[Releases](https://github.com/jdeixi/ha-byd-hvs-hvm-logger-integration/releases).

Lizenz: MIT.

---

## English

**🌐 [Deutsch ↑](#byd-hvshvm-logger--begleit-integration) · English**

Home Assistant integration for the **BYD Battery-Box Premium HVS/HVM**, a companion to the
**[HA BYD HVS/HVM Logger](https://github.com/jdeixi/ha-byd-hvs-hvm-logger)** cards. It keeps every day of your
battery, reads the BMS event log and shows early when a module is getting weaker.

The cards work without it. With it you get older days in "Play back a day", "History & report", the "BMS log" window
and the early warning. The battery itself is still polled by the
[byd_hvs](https://github.com/bbr111/byd_hvs) integration.

| Play back a day | BMS log | History & report |
|---|---|---|
| ![Play back a day](https://raw.githubusercontent.com/jdeixi/ha-byd-hvs-hvm-logger/main/docs/bilder/en/03-play-back-day.png) | ![BMS log](https://raw.githubusercontent.com/jdeixi/ha-byd-hvs-hvm-logger/main/docs/bilder/en/06-bms-log.png) | ![History & report](https://raw.githubusercontent.com/jdeixi/ha-byd-hvs-hvm-logger/main/docs/bilder/en/13-history-report.png) |

The pictures show the cards of the package with the integration's data (test data).

## At a glance

| Feature | What you get |
|---|---|
| 📅 **Daily archive** | Every night the previous day is saved. The cards can then play back days Home Assistant deleted long ago. |
| 📋 **BMS event log** | Read straight from the battery every 3 hours: calibrations, balancing, charging and discharging, errors. |
| 🔔 **Early warning** | Three sensors: is a module getting weaker? How much capacity is usable? How far off is the state-of-charge display? |
| 📊 **Key-figure sensors** | Cell spread, weakest cell, lowest and highest cell voltage, without YAML and without a restart. |
| ⏱ **Polling interval** | Polls byd_hvs more often (10–600 s) without changing its settings. |
| 🩺 **Tells you what is missing** | Notices under "Repairs", a checklist during setup, diagnostics without serial number and addresses. |
| 🔒 **Logged-in users only** | Archive and BMS log are not kept in `/config/www`, where anyone on the network could fetch them. |

**Optional:** daily logs in the BYD-Logger format · battery energy from the inverter's counters · import old days from
the BYD-Logger · experimental: balancing and lag per module.

## What you need

- **Home Assistant 2024.11** or newer
- a **BYD Battery-Box Premium HVS or HVM** with 1 to 3 towers, set up through
  **[byd_hvs](https://github.com/bbr111/byd_hvs)** with "Aggregate cell data per module" switched on
- the **[HA BYD HVS/HVM Logger](https://github.com/jdeixi/ha-byd-hvs-hvm-logger)** cards: the integration has no user
  interface of its own, its values appear in the cards and as entities
- SQLite, MariaDB/MySQL or PostgreSQL as the Home Assistant database

If something is missing, the integration says so itself: during setup and under **Settings → Repairs**.

## Install

1. **Settings → Marketplace** → search for **"BYD HVS/HVM Logger"** → open the entry **"BYD HVS/HVM Logger –
   Begleit-Integration"** (type Integration; "Begleit-Integration" means companion integration) → **Install**.
   <br>[![Open in the Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=jdeixi&repository=ha-byd-hvs-hvm-logger-integration)
2. **Settings → Devices & services → Add integration** → "BYD HVS/HVM Logger".
   <br>[![Start setup](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=byd_hvs_logger)
3. Confirm the defaults in the dialog, see "Set up". There is only one instance.
4. **In the last window ("Name and assign") do not choose an area and leave the device name as it is**, just press
   "Skip and finish". Otherwise Home Assistant puts the area in front of the sensor names:
   `sensor.byd_hvs_hvm_logger_…` becomes for example `sensor.basement_byd_hvs_hvm_logger_…`, and the automations of the
   card package do not find them by themselves. You can set the area on the device afterwards. If Home Assistant then asks
   whether to recreate entity IDs, decline.

No restart is needed for the first install. If the integration is not offered in step 2, restart Home Assistant once.
**After an update**, restart Home Assistant.

<details>
<summary>Other ways: from a link, with HACS, by hand</summary>

- **The search does not find it:** Marketplace → **Add from link** →
  `https://github.com/jdeixi/ha-byd-hvs-hvm-logger-integration` → **Add** → open it in the list → **Install**. This
  asks you to connect a GitHub account once.
- **Home Assistant before 2026.11 (HACS):** HACS → search "BYD HVS/HVM Logger", or ⋮ → **Custom repositories** → the
  same address, type **Integration** → download → restart Home Assistant.
- **By hand:** unpack `byd_hvs_logger.zip` from the
  [latest release](https://github.com/jdeixi/ha-byd-hvs-hvm-logger-integration/releases/latest) into
  `/config/custom_components/byd_hvs_logger/` (the files sit at the top of the zip), then restart Home Assistant.
  Marketplace and HACS download the same file, hence the download count.

</details>

## Set up

The dialog asks for four things. The defaults suit most systems.

| Field | Default | Meaning |
|---|---|---|
| Polling interval (s) | 0 | 0 = off, the byd_hvs interval applies. Otherwise 10–600 s. |
| Read BMS log every (h) | 3 | 0 = off, otherwise 2, 3, 6, 12 or 24 hours. |
| Battery address | as in byd_hvs | IP address or host name of the battery on your network. Needed for the BMS log. |
| Battery port | 8080 | The default almost always fits. |

Above the fields is the **checklist**: ✓ found, ✗ missing, – cannot be checked yet. You can set it up with ✗ as well;
the integration then reminds you under "Repairs".

Everything else is under **Settings → Devices & services → BYD HVS/HVM Logger → Configure**:

| Setting | What for |
|---|---|
| Read BMS log by | "Integration (reads itself)" or "Script of the bmslog package part" |
| Write daily archive by | "Integration (writes itself)" or "Script of the archiv package part" |
| Battery charged – energy counter (inverter), Battery discharged – energy counter (inverter) | more accurate energy in the daily archive, see "Battery energy from the inverter" |
| Daily logs – folder (BYD-Logger format) | keep the fine history as files, see "Daily logs" |
| Module replaced on | the day a module was replaced, see "Replaced a module?" |

The polling interval can also be changed in the Battery cells card ("⏱ Polling") and through the "Polling interval"
entity, the interval for the BMS log through the "Read BMS log" entity.

## Entities

All of them belong to the device "BYD HVS/HVM Logger". Only the four key-figure sensors belong to the battery device
of byd_hvs.

| Entity | Kind | Shows |
|---|---|---|
| Daily archive | sensor (diagnostic) | newest day in the archive; should be yesterday |
| BMS last calibration | sensor | time of the last SOC fine calibration according to the BMS |
| BMS log next read | sensor (diagnostic) | when the BMS log is read next |
| BMS log last triggered | sensor (diagnostic) | when it was last read |
| Weakest module | sensor, mV | how far the weakest module is from the others when the battery is empty |
| Usable capacity | sensor, kWh | latest measured energy from full to empty |
| SOC jump at empty | sensor, % | how far off the state-of-charge display was at "empty" |
| Cell spread | sensor, mV | highest minus lowest cell |
| Weakest cell deviation | sensor, mV | lowest cell minus the median of all cells |
| Lowest cell voltage | sensor, V | lowest cell of all towers |
| Highest cell voltage | sensor, V | highest cell of all towers |
| Balancing caught up (experimental) | sensor, Ah | **disabled by default** |
| Module lag (experimental) | sensor, Ah | **disabled by default** |
| Polling interval | number, s | 0 = off, otherwise 10–600 |
| Read BMS log | select | off, every 2, 3, 6, 12 or 24 h |
| Read BMS log now | button | reads right away instead of waiting for the next interval |
| Write daily archive now | button | catches up on missing days of the last 9 days |
| Write today's daily logs | button | only available when a folder for the daily logs is set |

## Details

### Daily archive

Every night from 00:20 the integration writes the previous day from the Home Assistant database to
`/config/byd_hvs_logger/archiv/`. The Battery cells card reads it for "Play back a day" and "History & report".

- **Missed nights:** every 5 minutes the integration checks whether a run is due. If Home Assistant was off at 00:20,
  the run happens shortly after the start. Each run writes missing days of the last 9 days and recalculates key
  figures of older days for up to 25 seconds.
- **By hand:** button "Write daily archive now".
- **Database:** the integration only reads, through Home Assistant's recorder and its own connection. That is why it
  works with SQLite, MariaDB/MySQL and PostgreSQL, without a password and without an extra driver. It never opens
  the database file itself.
- **Several towers:** the archive also holds the state of charge and link voltage per tower (from
  `tower_<t>_soc_diagnosis` and `tower_<t>_output_voltage` of byd_hvs). The card then shows a state-of-charge line per
  tower and "disconnected". Days written by a version before 1.1.0 stay without these values.
- **Power in kW or MW:** from 1.6.0 the integration converts it for the daily archive and the daily logs. Days already written
  do not change.
- **Temperatures in °F or K:** from 1.6.2 they are always in °C in the daily archive and the daily logs, even if Home Assistant
  shows °F or K. Days already written do not change.
- **Module removed or added:** from 1.6.2 each day counts the modules that were there on that day. Up to 1.6.1 all days were
  missing from the second day after a removal. The next run writes what Home Assistant still has (at most 9 days).
- **byd_hvs sensors with a different name:** from 1.6.4 the integration finds them by their identifier, even after renaming. Up to 1.6.3 it
  then wrote days without state of charge and power and reported success. The next run writes what Home Assistant still has (at most 9
  days). If the state of charge or the power is missing altogether (sensor disabled), it saves the cell values and reports an error. The
  script of the card package only knows the usual names.
- **`index.json` damaged or gone:** from 1.6.4 the run stops with a message and overwrites nothing. Restore the file from a backup. Up to
  1.6.3 the index then started again, and the card only knew the last few days.
- **Failures** (for example no module sensors from byd_hvs, recorder not running) appear as the notification "Battery daily
  archive failed" in the sidebar. The integration retries hourly; on success the notification disappears.
- **Sensor "Daily archive":** state = newest day in the archive. If that is not yesterday, something is missing.

<details>
<summary>Attributes of the "Daily archive" sensor</summary>

| Attribute | Meaning |
|---|---|
| `tage`, `geaendert` | number of days in the archive, last change |
| `archiv_quelle` | `intern` = the integration writes, `skript` = the script of the card package |
| `letzter_lauf`, `letzter_lauf_ok`, `ergebnis`, `schreibt_gerade` | state of the last run |
| `energie_quelle`, `energie_zaehler`, `tage_energie_zaehler` | where the battery energy comes from (`bms` or `wechselrichter` = inverter) |
| `tageslogs_ordner`, `tageslogs_heute` | state of the daily logs |

</details>

### BMS event log

The integration reads the event log straight from the battery, stores it in an SQLite database and serves the list to
the "BMS log" window of the card.

- **Interval:** select "Read BMS log" (off, every 2, 3, 6, 12 or 24 h; default 3 h) or the button "Read BMS log now".
  Less than 2 h rarely helps: the battery starts again at the newest entries only after about 1.5 h of rest.
- **Gentle:** each run only goes as far as known entries, at most 25 pages, in chunks with pauses so that byd_hvs can
  keep polling. The integration's own polling ("⏱ Polling") pauses meanwhile. The card shows "Reading since …" during
  that time.
- **First read:** it fetches at most 500 entries per tower. No later read goes back further. The script of the card package fetches the whole
  history once (`read --pages 5000`). If a read is interrupted (integration reloaded, battery not reachable), the next one reads what is
  missing from 1.6.4.
- **Several towers:** if two towers have exactly the same entry, it is only stored for the first. Up to 1.6.3 reading the second tower stopped
  there, and older new entries were missing. Only tested on a simulated battery.
- **Failed read:** if the battery cannot be reached, the integration tries once more after 30 minutes. After that the
  chosen interval applies.
- **Battery clock:** its offset is measured and corrected for. If it is set (by at least one minute), entries from before that are read
  only afterwards also get the right time from 1.6.2. Entries already stored stay as they are.
- **Battery address:** lives in the integration's own settings ("Battery address", "Battery port"). The address that
  byd_hvs polls is suggested. If the battery gets a different address, change it here **and** in byd_hvs. Only the
  format is checked on saving; the connection is made when reading.
- **Sensor "BMS last calibration":** time of the last SOC fine calibration. The summary in its attributes is
  recalculated hourly and after every read.

What the integration decodes:

- **Fine and rough calibration** of the state of charge with the displayed value and target, voltages, current, cells
  and temperatures. The extra text reads "shown 6 % · target 9 %", with "(remainder)" at the end of a
  calibration. With fine calibration the state of charge does not jump: the BMS moves the display there step by step.
  For rough calibration this has not been measured. Only the jumps at the ends (to 1 or 100 %) have an arrow.
- **"Events additional info"**, the extra entry for every "Events record": SOC, SoH, battery and output voltage, the
  numbers of the highest and lowest cell and of the warmest and coldest probe, and the pending BMS warnings.
- Rough calibrations stay in the list beyond 90 days. The sensor counts fine calibrations only.

<details>
<summary>Attributes of the "BMS last calibration" sensor</summary>

| Attribute | Meaning |
|---|---|
| `letzte_kalibrierung_soc`, `letzte_kalibrierung_umin_mv` | state of charge before and target ("6 → 9 %"), lowest cell voltage at that time |
| `kalibrierungen`, `kalibrierungen_30_tage` | list and number of fine calibrations; the cards build their text from `kalibrierungen` |
| `ereignisse_24h`, `letzter_fehler` | events of the last day, last error according to the BMS |
| `akku_uhr_versatz_s` | offset of the battery clock in seconds |
| `letzter_lauf`, `anzahl`, `von`, `bis` | state of the database |
| `quelle`, `liest_gerade` | `intern` or `skript`; whether a read is running |

</details>

### Early warning

Three sensors with long-term statistics. The blueprint `byd_akku_fruehwarnung.yaml` of the card package uses them for
its notifications.

- **"Weakest module"** (mV): lowest cell of the module minus the median of its tower at the lowest state of charge of
  the day. Shown is the median of the last 7 days on which the state of charge fell to 10 %. That keeps the value
  comparable across the seasons. Healthy modules are at −5 to −20 mV.
- **"Usable capacity"** (kWh): latest measured energy from full to empty, otherwise from empty to full. Empty means:
  the lowest cell reaches about 2.85 V and the BMS sets 1 %. Full means: the highest cell reaches about 3.65 V and
  the BMS sets 100 %. Approximate measurements where the battery only got almost empty (from 1.6.2 in the daily archive, "≈" in the
  card) do not count here.
- **"SOC jump at empty"** (percentage points): on reaching "empty" the BMS last still showed this much and then set
  1 %. A large jump means: the BMS counts on more energy than the weakest cell can give.

The first two come from the daily archive (`index.json`, written at night), the third from the BMS log.

**Replaced a module?** Enter the day under "Configure" at "Module replaced on". "Weakest module", "Balancing caught up"
and "Module lag" then only count what came after that day. "Weakest module" is empty until the battery has been down to
10 % or less once; "Module lag" starts learning again. The integration cannot detect a replacement by an identical
module by itself. The date applies to all towers. To clear it, tick "Clear the date "Module replaced on"". If the number of modules has changed, "Module lag" starts learning
again by itself, about a day later after a removal. Up to 1.6.2 there was no value after a removal as long as Home Assistant still
knew the sensor of the old module. From 1.6.3 the number of modules reported by the battery itself counts; for this the recorder must
record `sensor.byd_modules` of byd_hvs (the default).

<details>
<summary>Attributes of the three sensors</summary>

| Sensor | Attributes |
|---|---|
| Weakest module | `turm` (tower), `modul`, `letzter_tag`, `letzter_wert_mv`, `vergleich_mv` and `aenderung_mv` (against the comparable days 30–60 days earlier), `module_mv` (all modules), `soc_grenze` (only days count on which the state of charge fell to this value or below, in %), `modul_getauscht_am` (the replacement date entered, from 1.6.0, only if set) |
| Usable capacity | `entnommen_kwh` (discharged), `geladen_kwh` (charged; each with its date), `kwh_je_100_soc` (discharge energy per 100 points of the SOC display, measured between 30 and 95 %), `nenn_kwh` and `anteil_nenn_prozent` (nominal capacity and share of it, from the battery type and module count of byd_hvs) |
| SOC jump at empty | `zeit`, `soc_vorher`, `ziel`, `umin_mv`, `mittel_letzte_5`, `oben_punkte` |

</details>

### Key-figure sensors

Four sensors across all cells of all towers. The integration creates them without a file, without
`configuration.yaml` and without a restart. The YAML package `helfer/byd_akku_zellen.yaml` and the four template
helpers of the card package are no longer needed.

| Sensor | Entity ID | Value |
|---|---|---|
| Cell spread | `sensor.akku_zellen_spreizung` | highest − lowest cell, mV |
| Weakest cell deviation | `sensor.akku_schwachste_zelle_abweichung` | lowest cell − median of all cells, mV (negative = the cell is below) |
| Lowest cell voltage | `sensor.akku_tiefste_zellspannung` | V |
| Highest cell voltage | `sensor.akku_hochste_zellspannung` | V |

- **Fixed entity IDs**, also in an English Home Assistant: the cards, blueprints and the importer of the package
  expect exactly these.
- **Requirement:** byd_hvs with "Aggregate cell data per module". The values are calculated like the package
  templates: the same units, the same rounding, "unavailable" as soon as fewer than 90 % of the cells are there.
  There is one value per byd_hvs poll.
- **You already have these sensors** (YAML package or template helpers)? Then nothing changes. If one of the four IDs
  is taken, the integration does not create that sensor and never touches yours. No `…_2` is created.
- **Device:** the four belong to the battery device of byd_hvs, so they are called e.g. "BYD Akku Zellen-Spreizung".
  Without a byd_hvs device they belong to the integration's own device. When byd_hvs is disabled, the four are
  disabled with its device. When it is enabled again, they are back after about 30 seconds, without a restart.
- **Without the byd_hvs sensors "Modules" and "Towers":** if they are disabled, the integration counts towers and
  modules from the module sensors (disabled modules count too, the 90 % check stays). If "Module Cell Count" is
  missing as well, the largest module is the measure. Other parts of the package still need these sensors; a notice
  under "Repairs" lists them.
- "Download diagnostics" says for each sensor whether it comes from the integration or who else owns the ID.

Switching from the YAML package is described under "Coming from older setups".

### Polling interval

Every N seconds the integration calls `homeassistant.update_entity` for an enabled byd_hvs entity. Because byd_hvs
polls all values together, all of them are refreshed. Nothing is changed in byd_hvs.

- **Setting it:** in the Battery cells card ("⏱ Polling"), through the "Polling interval" entity or under
  "Configure". 0 = off, the byd_hvs interval applies.
- **Only more often, not less often:** the integration can only poll more often than the byd_hvs interval. If you
  want to control it from the card, set byd_hvs itself to a large value (e.g. 600 s, the default).
- **Not shorter than necessary:** the battery management unit (BMU) usually accepts only one connection.
- **Faster than about 20 s is not possible.** Measured on an HVS 12.8: one readout takes about 9 s. byd_hvs at 20 s
  delivered every 29 s, with the integration at 10 s every 19 s and at 20 s every 20 s. byd_hvs waits 4 s per tower,
  8 s with more than 128 cells, tower after tower, and Home Assistant then pauses for 10 s. Calculated from that:
  3 towers with at most 128 cells each about every 24 s, 2 or 3 towers with more cells every 28 or 37 s.

### Tells you what is missing

The integration checks whether everything is there that the cards, the daily archive and the BMS log need. It only
reads for this and changes nothing.

**Notices under Settings → Repairs.** Six cases it detects reliably:

| Notice | Fix |
|---|---|
| byd_hvs is not set up | install and add byd_hvs |
| byd_hvs: module sensors are missing | switch on "Aggregate cell data per module" in byd_hvs |
| byd_hvs: balancing sensor is disabled | enable the "Balancing Status" sensor in byd_hvs, one per tower |
| Battery address is missing | enter it under "Configure", or set "Read BMS log every (h)" to 0 |
| Key-figure sensors no longer deliver values | delete the listed sensors under "Entities"; the integration then creates them itself |
| byd_hvs: sensors for towers or modules are disabled | enable "Modules", "Module Cell Count" and, with several towers, "Towers" in byd_hvs |

- Each notice names the consequence and the fix, with links to the right pages. It disappears **by itself** as soon
  as the cause is gone, without a restart.
- If you do not need a notice, click **Ignore** in it. It stays ignored, across restarts too. For the balancing sensor
  and the sensors for towers and modules that is a common choice.
- **No false alarms:** the first check runs 2 minutes after Home Assistant has started, and a finding must still hold
  a minute later. While the battery cannot be reached, the integration does not claim that sensors are missing.
- **Checklist in the dialogs:** setup and "Configure" show the same check: byd_hvs set up, delivers values, module
  sensors, balancing sensor, Home Assistant recorder running.
- **What it does not report:** outdated or doubly loaded cards, older blueprints and missing helpers. The integration
  cannot see that reliably; the cards show missing helpers themselves.

**Diagnostics** for a forum post or a GitHub issue: Settings → Devices & services → BYD HVS/HVM Logger → ⋮ →
**Download diagnostics**.

- **Included:** versions (this integration, byd_hvs, Home Assistant), the check result, the settings, the kinds of
  byd_hvs sensors, the state of BMS log and daily archive with the last message, the package's automations (on/off,
  last triggered) and the `…akku_…` helpers with their state.
- **Not included:** serial number (not as part of an entity ID either), full MAC addresses and most similarly long
  identifiers of other devices in entity IDs, the battery address (only whether one is set), the daily-log folder,
  host and user name of a networked database, names of your own automations, the content of text helpers.
- **Have a quick look anyway:** short identifiers, such as the 6 characters in `sensor.shellyplug_s_…`, and those with
  few digits may remain. If you have posted diagnostics from a version before 1.5.5, please check that file.

### Battery energy from the inverter

The BMS can report too little current at low load. Measured on an HVS 12.8: up to about 0.08 A at night, about 7 % of
the battery energy over a year; the inverter's energy balance and the smart meter confirm the counters. The
inverter's energy counters are more accurate.

- **Setting it:** "Battery charged – energy counter (inverter)" and "Battery discharged – energy counter
  (inverter)", both or neither. They must be energy sensors with long-term statistics. Applies when the integration
  writes the archive.
- **Fronius:** with fronius_modbus "Storage charging lifetime energy" and "Storage discharging lifetime energy". With
  the "SunSpec" integration `…_mppt_module_2_lifetime_energy` and `…_mppt_module_3_lifetime_energy` work too (compared
  on one system: identical hour by hour).
- **Check on saving:** counters against the BMS over the last 30 archive days. Expected is a ratio of 0.8 to 1.3
  (typically 1.0–1.1) and at most 30 % of the counter energy in hours in which the BMS clearly works in the other
  direction. Otherwise the dialog reports an error (swapped, wrong sensor).
- **After that** the integration recalculates all archive days at once (seconds): charged and discharged, capacity
  measurements, kWh per 100 %, and therefore "Usable capacity" too. The source is the hourly values of the long-term
  statistics; within the hour the energy is spread by the BMS power curve (against 5-minute values from Solar.web:
  capacity windows ±0.1 kWh). Hours with a gap or an outlier stay with the BMS.
- **Back:** empty the fields = energy from the BMS again. The BMS values stay in the index (`ein_b`, `eout_b`), `es`
  names the source of the day.
- **Counter not readable** (renamed, removed, different unit): the run still writes the day with BMS energy, shows
  "Battery daily archive failed" with the reason and retries hourly. Older days stay unchanged.

### Daily logs in the BYD-Logger format

The daily archive has one value every 2 minutes, without current, counter readings and individual temperatures. The
fine history (every poll, about every 20 s) is deleted by Home Assistant after about 10 days. With this option the
nightly run saves it as files first, built like the day logs of the "BYD-Logger mit Ladeleistungsbegrenzung" tool.
The BYD-Logger loads them via "Logdatei laden" → `YYYYMMDD_BATT.log`.

- **Requirement:** HVS with 1 to 3 towers, and the integration writes the archive. It does not work with HVM, more
  than three towers or towers with different numbers of modules; the dialog says why.
- **Switching it on:** Configure → "Daily logs – folder (BYD-Logger format)" → **type** the full path. Empty = off.
  The folder must already exist; on saving, the dialog checks that it is there and writable.
- **How it runs:** right after saving the last 9 days, then every night from 00:20 the previous day. The button
  "Write today's daily logs" writes the current day up to now; the nightly run replaces it with the whole day. The
  daily logs are only written once the daily archive is done and cannot disturb it.
- **The battery's serial number is in the header line**, as with the logger: do not share the files publicly.

Which folder:

| System | Folder |
|---|---|
| Home Assistant OS | a mounted share: Settings → System → Storage → Add network storage, usage "Share" → `/share/<name>` |
| Home Assistant Container (Docker) | mount the share on the host, pass the folder to the container as a volume (e.g. `/mnt/nas/akkulogs:/media/akkulogs`) and enter a **subfolder** as the container sees it, e.g. `/media/akkulogs/byd` |
| Home Assistant Core | the path on the machine itself |
| without network storage | `/config/byd_hvs_logger/tage` is created automatically but ends up in every backup (about 6 MB per day, 2.2 GB per year) |

The integration does not write below `/config/www`: everything there could be fetched without logging in.

<details>
<summary>Files, several towers, failure cases and limits</summary>

- **Files per day:** `YYYYMMDD_BATT.log` (names the data files), `YYYYMMDD_BYD_BMS1.log` (state of charge with a
  decimal, power, voltage, current, temperature min/max, cell key figures, module averages, every cell),
  `YYYYMMDD_BYD_BMS1_SEC.log` (output voltage, counter readings charged/discharged, balancing per cell). Plus
  `YYYYMMDD_BYD_BMS1_HA.log` with what Home Assistant knows in addition: every temperature probe, SOH, state and
  error number of the BMS, number of the lowest and highest cell. Same rows and time stamps as `…_BYD_BMS1.log`.
- **Several towers:** every tower gets its own set `…_BYD_BMS2.log`, `…_BYD_BMS2_SEC.log`, `…_BYD_BMS2_HA.log` and so
  on, built like for one tower, cells and modules per tower starting at 1; `BATT.log` names them all. All files of a
  day have the same time stamps (a row only when all towers are complete). Power is the system's; voltage, current,
  temperature and output voltage are the tower's.
- **How far it is tested:** compared with 301 days of real logs of an HVS 12.8; the BYD-Logger loads the files
  (tested with one day). On a real system with 2 towers (HVS, Home Assistant Container) the daily logs are written,
  the BYD-Logger loads them, and according to a user's report the values of one day matched its own files (the
  readings are just further apart). **3 towers: never run on a real system**, the entity IDs for tower 3 are inferred
  from the naming pattern of byd_hvs.
- **Folder not reachable or a sensor missing:** the notification "Battery daily archive failed" names the reason.
  The integration retries hourly and catches up on the days as long as Home Assistant still has the values.
- **Missing share:** a folder outside `/config/byd_hvs_logger/` is never created automatically, so that a missing
  share is noticed. If the folder was on a mounted network storage last time and that storage is not mounted now,
  nothing is written: Home Assistant can otherwise leave an empty folder of the same name on its own disk, and with
  files in it the share could only be mounted again once it is empty. If you removed the network storage on purpose,
  enter another folder. With Home Assistant Container the integration cannot detect a missing share this way (inside
  a container a volume always counts as mounted). Hence the subfolder there: if the share is not connected, the
  subfolder is missing too, and the integration writes nothing instead of filling the host's disk.
- **Existing files** from another source (e.g. from the BYD-Logger itself) are never overwritten; the day is skipped
  and named in the result. The integration remembers what it wrote itself in
  `/config/byd_hvs_logger/archiv/tageslogs.json`. Do not delete that file: without it the integration treats its own
  files as foreign and no longer replaces them.
- **Values unchanged for a long time:** after the retention period Home Assistant also deletes the last state of a
  sensor that has not changed since (battery at rest: power 0, same temperature). The integration then takes the
  state Home Assistant shows right now if it was already like that before that time, otherwise the state from the end
  of the previous day.
- **Differences to the BYD-Logger:** Home Assistant polls about every 20 s, the logger about every 11 s. Balancing
  words 11 and 12 are 0, FWA and FWB are the same (Home Assistant only knows the active firmware). Time is local time
  without a zone, as with the logger.
- **Required byd_hvs sensors:** power, current, battery and output voltage, temperature min/max, from the tower
  `soc_diagnosis`, `min_cell_voltage_mv`, `max_cell_voltage_mv`, `charge_total`, `discharge_total`. With 2 or 3
  towers the tower's values instead of the system's current, voltages and temperature (`tower_<t>_battery_voltage`,
  `…_current`, `…_temperature_min_cell`, `…_temperature_max_cell`, `…_output_voltage`). Whether byd_hvs creates these
  enabled has not been checked for several towers.

</details>

### Old days from the BYD-Logger

The **Data import** card of the card package (package 1.19.0 or later) converts the day logs of the "BYD-Logger mit
Ladeleistungsbegrenzung" tool in the browser and sends the days to the integration.

- Administrator account only.
- Existing days are never overwritten. Undoing removes only days that come from the logger alone.
- With several towers the card (package 1.41.0 or later) also sends the state of charge and link voltage per tower.
- The key figures for "History & report" are recalculated by the nightly run, up to 25 seconds per night, so with
  many days over several nights.

### Experimental: balancing and lag per module

Two sensors to try out. Both are **disabled by default** and have no long-term statistics. The Battery cells card
shows their values in the module box while they are enabled.

**Enabling:** Settings → Devices & services → BYD HVS/HVM Logger → Entities → click the sensor → ⚙ → **Enable**. Home
Assistant reloads the integration after 30 seconds.

**"Balancing caught up (experimental)"** (Ah): how much each module caught up with the median of its tower through
balancing in 30 days.

- Calculated from the balancing minutes per cell in the daily archive: per day the tower median minus the module's
  minutes, times the balancing current (66 mA, measured on an HVS, ±15 %; not measured on HVM).
- + = caught up (the other modules were balanced more), − = balanced more than the median.
- **Not a measurement:** the value does not say where a module stands, only whether and how much balancing moves it.
- State: the module with the largest value.

**"Module lag (experimental)"** (Ah, with a range): how much less charge a module holds than the median of the
modules in its tower. + = less charged, − = more.

- **Measured while charging:** every cell crosses a small voltage step at about 60 % state of charge
  (3338/3343/3348 mV). Where a module's cells cross it later than the others, they hold less charge. The distance in
  Ah is the lag. Only charges up to 6 A are measured.
- **The charge has to begin before the step:** if it only begins within the step or less than 1 Ah before it (HVM: a little over 2 Ah), it
  does not count from 1.6.0 on, even if that is true for one module only. Up to 1.5.5 the result was then
  almost 0 Ah, even if a module was lagging. Such an earlier value stays stored; the next measurements gradually even it out.
  Discharging briefly (over 0.3 A), a pause of more than 90 seconds or a gap of more than 3 minutes in the data starts the count
  again. If that happens shortly before or within the step, there is no measurement. From 1.6.1 on, what counts is the charge up to
  the first crossing of the step, even if the voltage drops below it once more afterwards, for example because the charging
  current dips briefly.
- **It also has to go far enough:** from 1.6.0 on a charge only counts if all modules cross the step. If one is lagging far behind, the
  charge has to go well above 60 %.
- **Resistance per cell:** each cell voltage is first corrected by current × the cell's resistance. The integration
  learns the resistance by itself from current steps (at least 2 A between two consecutive polls, state of charge
  30–90 %). It only measures after 100 steps.
- **Polling interval:** it learns fastest at 20 s. It also learns at 30–60 s, at 60 s about half as fast. With values
  less often than every 80 s it learns nothing. After a current step the cell voltage keeps settling a little; this
  is corrected for (determined on one HVS).
- **Between two measurements** it carries the value forward with the balancing minutes; a new measurement is averaged
  with it. The range (± Ah) grows with the days since the measurement. After 6 weeks without a measurement there is
  no number any more, nor after a data gap of more than 2 hours, until the next measurement.
- **Steady loss:** if a module loses a little more charge every day than the others, its lag keeps growing. The
  integration learns this from the measurements and includes it between two measurements. A balancing current
  slightly different from 66 mA would look like a loss too, so both are estimated together. A loss only counts after
  5 measurements over at least 21 days and only if it is at least three times its uncertainty. Small losses take
  longer, and if balancing is the same every day it cannot be separated at all ("learning" stays).
- **It runs** hourly from the recorder (SQLite, MariaDB, PostgreSQL) and only while the sensor is enabled. The first
  run comes about 3 minutes after enabling and reads back as far as the recorder keeps data (at most 10 days). Every
  tower is calculated on its own, with its own current (`sensor.byd_tower_<t>_current`). The state is kept in
  `.storage/byd_hvs_logger.modul_soc`.
- **Tested on one HVS only**, with grid charging below 5 A in winter, plus made-up data. Untested on HVM, at higher
  current or in summer.
- **In the card:** "Lag ‹exp.› 1.0 Ah ±0.5", "on par" (within the range) or the status; without a result "pending",
  "computing …", "error" or "no data" with the reason in the tooltip. The module window also shows the steady loss
  (card package 1.61.6 or later for all displays).

<details>
<summary>Attributes of the two sensors</summary>

**Balancing caught up**

| Attribute | Meaning |
|---|---|
| `turm`, `modul` | the module with the largest value |
| `bis`, `strom_ma` | newest day, assumed balancing current |
| `module_ah_7`, `module_ah_30`, `module_ah_90` | all modules over 7, 30 and 90 calendar days |
| `tage_7`, `tage_30`, `tage_90` | days counted per tower |
| `tage_unvollstaendig_30` | days not counted: a tower with a different module count, or an imported logger day on which only the last module has 0 minutes (older logger files had balancing values that were too short) |
| `modul_getauscht_am` | the replacement date entered, from 1.6.0, only if set |

**Module lag**

| Attribute | Meaning |
|---|---|
| `turm`, `modul` | the module with the largest lag |
| `tuerme` | tower number for each list position; if a tower has no result, the others move up |
| `rueckstand_ah`, `spanne_ah`, `messwert_ah`, `gemessen_am` | lag, range, measured value, measured on; per tower and module |
| `status` | per tower and module: `lernt` (learning), `wartet` (waiting), `gemessen` (measured), `gerechnet` (calculated), `zu_alt` (too old), `unbekannt` (unknown) |
| `ah_zelle`, `widerstand_spruenge`, `widerstand_bereit`, `widerstand_modul_mohm` | per tower: capacity per cell, steps learned, whether the resistance is learned, median per module against the tower |
| `grund`, `uebersprungen`, `letzte_messung` | per tower: why the last charge was not measured (`strom` = current, `zellen` = cells, also: the charge began too close below the step or ended before all modules had crossed it, `r` = resistance) |
| `abfrage_abstand_s`, `abfrage_abstand_max_s` | per tower the usual spacing of the last polls with current flowing (empty until there are five, and after changing the interval) and the limit (80). If the first is above the second, the sensor cannot learn. |
| `rechnet`, `letzter_lauf`, `fehler` | whether a run is reading right now; `letzter_lauf` empty = the first run is still due |
| `ohne_ergebnis`, `hinweis` | reason per skipped tower (e.g. `keine_zellen`: a module without cell values in the last hour, for about a day after a removal); `keine_module` = no module sensors in the recorder |
| `verlust_ah_tag`, `verlust_unsicherheit` | per tower and module: + = loses more than the median of the modules, − = less; empty while learning |
| `verlust_status` | `lernt` (learning), `gelernt` (learned), `keiner` (none = safely below 30 mAh per day, 65 on HVM) |
| `verlust_grenze_ah_tag`, `verlust_messungen`, `verlust_tage`, `verlust_min` | per tower: that limit, number of measurements and days, minimum values |
| `ausgleich_ma` | what the calculation uses for balancing once a loss is learned: a fitted value, not a measured current |
| `modul_getauscht_am` | the replacement date entered, from 1.6.0, only if set |

</details>

## Data and access

- **Nothing is sent anywhere.** The integration only talks to the battery (address from its own settings, port 8080)
  and only reads the Home Assistant database.
- **It only writes** to `/config/byd_hvs_logger/` (daily archive, event list, BMS log database) and, if you enter
  one, to the folder for the daily logs. If the script of the card package has already created a database
  `/config/byd_bmslog.db`, that one is reused.
- **Access for logged-in users only**, like the rest of the Home Assistant API:
  `GET /api/byd_hvs_logger/archiv/<index|YYYYMMDD>.json` and `GET /api/byd_hvs_logger/bmslog`. There are no other
  file names. Importing old days (`/api/byd_hvs_logger/archiv_import`) needs an administrator account.
- **byd_hvs stays untouched:** the integration only uses its entities and the "update entity" action. It reads the
  byd_hvs config entry only to suggest the battery address in the dialog. Nothing in byd_hvs is ever changed.
- **Writing at the same time:** a lock file in the archive folder (`.akku_archiv.lock`) keeps the integration and the
  script from ever writing at the same time. While the BMS log script is running, the integration skips its run.

## Coming from older setups

Only for those who used the card package before the integration existed or who come from an old version.

<details>
<summary>From the scripts of the card package to the integration</summary>

- **Who writes and reads** is set under "Configure": "Write daily archive by" and "Read BMS log by". Without a
  setting it stays with the script as long as its action exists (`shell_command.akku_archiv`,
  `shell_command.byd_bmslog_lesen`); otherwise the integration works by itself. With "Script" the buttons trigger
  these actions.
- **Daily archive:** set the option to "Integration", that is enough. The archive stays where it is, and the files
  are byte for byte the same as the script's (`archiv_core.py` is generated from `archiv/akku_archiv.py`). The
  automation of the package part (package 1.9.0 or later) sees the attribute `archiv_quelle: intern` and does nothing
  any more. Then `/config/scripts/akku_archiv.py` and `/config/packages/akku_archiv.yaml` can go (restart Home
  Assistant). An older `akku_archiv.yaml` (up to package 1.8.0) does not check this: remove or replace it when
  switching, otherwise both write at 00:20. The script reads SQLite only.
- **BMS log:** set the option to "Integration". The script's database `/config/byd_bmslog.db` is reused (otherwise a
  new one under `/config/byd_hvs_logger/bmslog/byd_bmslog.db`). Then `shell_command`, the `command_line` sensor and
  the automation of the bmslog package part can go; the cards find the integration's sensor by themselves. The
  script remains useful for exports of the BYD-Logger (`import`) and for the whole history once
  (`read --pages 5000`).
- **Key-figure sensors from the YAML package or the template helpers:** switching is optional. Remove the YAML
  package or the template helpers. With the YAML package, then restart Home Assistant and delete the orphaned sensors
  under Settings → Devices & services → Entities (a notice under "Repairs" lists them, with a link for each). There is
  no delete button: the entries do not belong to this integration, and an integration may only delete what it created
  itself. The integration then creates them by itself under the same IDs. History and long-term statistics follow the
  entity ID and continue; only the minutes in between are missing.
- **Archive and event list were in `/config/www`:** move them, `/config/www/akku-archiv/*` →
  `/config/byd_hvs_logger/archiv/` and `/config/www/byd-bmslog/ereignisse.json` →
  `/config/byd_hvs_logger/bmslog/ereignisse.json`, and enter the new paths in the package files.

</details>

<details>
<summary>What changes by itself when updating from old versions</summary>

- **From 0.8.0 or older:** the integration copies the battery address from byd_hvs once. After that it only looks at
  its own settings.
- **From 0.10.0 or older:** the key-figure sensors move from the integration's device to the battery device at the
  next start. Entity ID and statistics stay the same.
- **From 0.11.0 or older:** the daily archive only worked with SQLite.
- **Daily logs up to 0.8.0:** in `…_BYD_BMS1_SEC.log` the bits of each balancing word were mirrored. Days already
  written are rewritten once by the next nightly run, as far as Home Assistant still has their full history (usually
  10 days). Older files stay as they are.
- **BMS log:** entries already stored are decoded afterwards at the next start (rough calibration, "Events additional
  info") and the calibration texts are rewritten once.
- **Module lag from 1.3.x or 1.4.x:** the first run goes through the last 10 days of the recorder once. Everything
  learned is kept.

</details>

What changed in which version is listed under
[Releases](https://github.com/jdeixi/ha-byd-hvs-hvm-logger-integration/releases).

License: MIT.
