# BYD HVS/HVM Logger – Begleit-Integration

> **AI disclosure:** The code and the documentation in this repository were written with Claude (Anthropic's AI). I
> decide what gets built and use it every day with my own battery.
>
> **KI-Hinweis:** Der Code und die Anleitungen in diesem Repository wurden mit Claude (KI von Anthropic) geschrieben. Ich
> entscheide, was gebaut wird, und nutze es täglich mit meinem eigenen Akku.

Kleine Home-Assistant-Integration zu den Karten **[HA BYD HVS/HVM Logger](https://github.com/jdeixi/ha-byd-hvs-hvm-logger)**
(Akku-Zellen-Karte für die BYD Battery-Box Premium HVS/HVM über die Integration
[byd_hvs](https://github.com/bbr111/byd_hvs)). Die Karten laufen auch ohne sie – mit ihr kommen diese Dinge dazu:

| Funktion | was sie tut |
|---|---|
| **Abfrageintervall** | stößt byd_hvs im gewählten Abstand an (10–600 s) – über die Aktion „Entität aktualisieren“, **ohne die Einstellungen von byd_hvs zu ändern**. Einstellbar in der Karte („⏱ Abfrage“), über die Zahl-Entität „Abfrageintervall“ oder in den Optionen. 0 = aus, dann gilt das Intervall von byd_hvs. |
| **Tagesarchiv** für „Tag abspielen“ | **schreibt das Archiv selbst** (ab 0.4.0): jede Nacht ab 00:20 den Vortag aus der HA-Datenbank, nach einem Neustart fehlende Tage der letzten 9 Tage – ohne Skript, YAML und Neustart. Knopf „Tagesarchiv jetzt schreiben“, Sensor **„Tagesarchiv“** (neuester Tag). Liefert die Tage aus `/config/byd_hvs_logger/archiv/` an die Karte – **nur mit Anmeldung**. Wer den Paketteil archiv (Skript) weiter nutzen will, stellt „Tagesarchiv schreiben durch“ auf „Skript“. |
| **Tageslogs** im Format des BYD-Loggers (ab 0.7.0, optional) | derselbe Nachtlauf schreibt den Vortag zusätzlich mit **jeder Abfrage** (etwa alle 20 s) als `JJJJMMTT_BATT.log`, `…_BYD_BMS1.log`, `…_BYD_BMS1_SEC.log` und `…_BYD_BMS1_HA.log` in einen Ordner deiner Wahl, z. B. eine eingebundene Freigabe. So bleibt der feine Verlauf, den HA nach etwa 10 Tagen löscht. Knopf „Tageslogs von heute schreiben“. Standard: aus. |
| **BMS-Ereignislog** | **liest das Ereignislog selbst aus dem Akku** (ab 0.2.0; Adresse aus byd_hvs) im gewählten Abstand (Auswahl „BMS-Log lesen“: aus, 2, 3, 6, 12, 24 h; Standard 3 h; Knopf „BMS-Log jetzt lesen“), schreibt es in eine SQLite-Datenbank und liefert die Ereignisliste an das Fenster „BMS-Log“ der Karte – **nur mit Anmeldung**. Sensor **„BMS letzte Kalibrierung“** (letzte SOC-Feinkalibrierung laut BMS, mit Zusammenfassung als Attribute). Wer den Paketteil bmslog (Skript) weiter nutzen will, stellt „BMS-Log lesen durch“ auf „Skript“. |
| **Frühwarnung** (ab 0.3.0) | drei Sensoren: **„Schwächstes Modul“** (mV) und **„Nutzbare Kapazität“** (kWh) aus dem Tagesarchiv, **„SOC-Sprung unten“** (Prozentpunkte) aus dem BMS-Log – mit Langzeitstatistik in HA; der Blueprint `byd_akku_fruehwarnung.yaml` des Kartenpakets meldet sich damit. |
| **Sagt, was fehlt** (ab 0.8.0) | Hinweise unter **Einstellungen → Reparaturen**, wenn byd_hvs nicht eingerichtet ist, die Modul-Sensoren fehlen oder der Balancing-Sensor deaktiviert ist – jeweils mit dem Weg zur Lösung. Dieselbe Prüfung steht im Einrichtungsdialog und unter „Konfigurieren“. Dazu eine **Diagnose zum Herunterladen** für Forum oder GitHub, ohne persönliche Daten. Die Integration ändert dabei nichts. |

Früher lagen Archiv und BMS-Ereignisliste unter `/config/www` – dort ist alles **ohne Anmeldung** abrufbar. Diese
Integration ersetzt das. Seit 0.4.0 braucht es für Tagesarchiv und BMS-Log auch keine Skripte des Kartenpakets mehr.

## Einrichten

1. Einstellungen → Marketplace → **Über Link hinzufügen** → `https://github.com/jdeixi/ha-byd-hvs-hvm-logger-integration` →
   **Hinzufügen** → „BYD HVS/HVM Logger“ in der Liste öffnen → **Installieren**. Der Marketplace verlangt dafür einmal die
   Verbindung mit einem GitHub-Konto. Ein Neustart ist dabei nicht nötig; erscheint die Integration im nächsten Schritt
   nicht, Home Assistant einmal neu starten. Vor Home Assistant 2026.11: HACS → ⋮ → **Benutzerdefinierte Repositories** →
   dieselbe Adresse, Typ **Integration** → herunterladen → Home Assistant neu starten.
2. Einstellungen → Geräte & Dienste → **Integration hinzufügen** → „BYD HVS/HVM Logger“ → Abfrageintervall wählen
   (0 = aus). Es gibt nur eine Instanz. Mit einem Klick:
   [↗ Einrichtung starten](https://my.home-assistant.io/redirect/config_flow_start/?domain=byd_hvs_logger).
   Der Dialog zeigt ab 0.8.0 gleich, was gefunden wurde und was fehlt (siehe [Sagt, was fehlt](#sagt-was-fehlt-ab-080)).
3. Wer schon ein Archiv bzw. eine BMS-Ereignisliste unter `/config/www` hatte: verschieben –
   `/config/www/akku-archiv/*` → `/config/byd_hvs_logger/archiv/`,
   `/config/www/byd-bmslog/ereignisse.json` → `/config/byd_hvs_logger/bmslog/ereignisse.json` – und in den Paketdateien
   die neuen Pfade eintragen (siehe Kartenpaket).

Voraussetzung: Home Assistant 2024.11 oder neuer; für das Tagesarchiv die Standard-Datenbank SQLite (MariaDB/PostgreSQL
werden nicht unterstützt). Nichts wird nach außen geschickt; die Integration spricht nur mit dem Akku (Adresse aus
byd_hvs, Port 8080), liest die HA-Datenbank nur (Tagesarchiv) und schreibt nur in `/config/byd_hvs_logger/` bzw. in die
BMS-Log-Datenbank und, wenn du ihn einträgst, in den Ordner für die Tageslogs.

## Tagesarchiv (ab 0.4.0)

- **Wer schreibt:** Option „Tagesarchiv schreiben durch“ (Einstellungen → Geräte & Dienste → BYD HVS/HVM Logger →
  Konfigurieren): „Integration“ = sie schreibt selbst, „Skript“ = wie bisher die Automation des Paketteils archiv
  (`shell_command.akku_archiv`); der Knopf stößt dann diese Aktion an. Ohne Einstellung bleibt es beim Skript, solange
  es dessen Aktion gibt – sonst schreibt die Integration.
- **Umstieg vom Skript:** Option auf „Integration“ stellen – das genügt. Das Archiv bleibt, wo es ist. Die Automation
  des Paketteils (ab Paket 1.9.0) erkennt das am Sensor „Tagesarchiv“ (Attribut `archiv_quelle: intern`) und tut nichts
  mehr. Danach können `/config/scripts/akku_archiv.py` und `/config/packages/akku_archiv.yaml` weg (HA neu starten).
  **Ältere `akku_archiv.yaml` (bis Paket 1.8.0)** kennen das noch nicht: dann beim Umstieg gleich entfernen oder
  ersetzen, sonst schreiben um 00:20 beide.
- **Ablauf:** dieselbe Logik wie das Skript (`archiv_core.py` wird aus `archiv/akku_archiv.py` erzeugt, gleiche
  Dateien Byte für Byte): Alle 5 min prüft die Integration, ob ein Lauf fällig ist – einmal am Tag ab 00:20; war HA um
  die Zeit aus, läuft er kurz nach dem Start. Je Lauf werden fehlende Tage der letzten 9 Tage geschrieben und Kennzahlen
  älterer Tage bis zu 25 s nachgerechnet. Die HA-Datenbank wird nur gelesen. Eine Sperrdatei im Archivordner
  (`.akku_archiv.lock`) sorgt dafür, dass Integration und Skript (ab 1.4.0) nie gleichzeitig schreiben.
- **Fehler** (z. B. keine Modul-Sensoren von byd_hvs, Datenbank nicht SQLite) erscheinen wie bisher als Meldung
  „Akku-Tagesarchiv fehlgeschlagen“ in der Seitenleiste; nach einem Fehler versucht es die Integration stündlich neu,
  bei Erfolg verschwindet die Meldung.
- **Sensor „Tagesarchiv“:** Zustand = neuester Tag im Archiv (sollte gestern sein), gleich wer schreibt. Attribute:
  `tage`, `geaendert`, `archiv_quelle`, `letzter_lauf`, `letzter_lauf_ok`, `ergebnis`, `schreibt_gerade`,
  ab 0.5.0 `energie_quelle`, `energie_zaehler`, `tage_energie_zaehler`, ab 0.7.0 `tageslogs_ordner`, `tageslogs_heute`.

## Alte Tage aus dem BYD-Logger (ab 0.6.0)

Die Karte **Daten-Import** des Kartenpakets (ab 1.19.0) rechnet die Tageslogs des „BYD-Logger mit Ladeleistungsbegrenzung“ im
Browser um und schickt die Tage an die Integration (nur mit Administrator-Konto). Vorhandene Tage werden nie überschrieben.
Beim Rückgängigmachen verschwinden nur Tage, die allein aus dem Logger stammen. Die Kennzahlen für „Verlauf & Bericht“ rechnet
der nächtliche Lauf nach (bis zu 25 s je Nacht, bei vielen Tagen also über mehrere Nächte).

## Tageslogs im Format des BYD-Loggers (ab 0.7.0, optional)

Das Tagesarchiv hat alle 2 Minuten einen Wert, ohne Strom, Zählerstände und einzelne Temperaturen. Den feinen Verlauf
(jede Abfrage, etwa alle 20 s) löscht HA nach etwa 10 Tagen. Mit dieser Option schreibt der Nachtlauf ihn vorher als
Dateien weg, aufgebaut wie die Tageslogs des „BYD-Logger mit Ladeleistungsbegrenzung“ (verglichen mit 301 Tagen echter
Logs einer HVS 12,8). Der BYD-Logger lädt sie über „Logdatei laden“ → `JJJJMMTT_BATT.log` (getestet mit einem Tag einer
HVS 12,8).

- **Einschalten:** Konfigurieren → „Tageslogs – Ordner“ → vollständiger Pfad. Leer = aus. Gilt, wenn die Integration
  das Archiv schreibt.
- **Ordner:** Es muss ihn schon geben. Am besten eine in HA eingebundene Freigabe (Einstellungen → System → Speicher →
  Netzwerkspeicher hinzufügen, Verwendung „Freigabe“ → `/share/<Name>`). Nur `/config/byd_hvs_logger/tage` (oder ein
  anderer Ordner unter `/config/byd_hvs_logger/`) wird von selbst angelegt; das landet aber in jeder HA-Sicherung (rund
  6 MB je Tag, 2,2 GB im Jahr). Unter `/config/www` schreibt die Integration nicht, dort wäre alles ohne Anmeldung
  abrufbar. Beim Speichern prüft der Dialog, ob der Ordner da und beschreibbar ist.
- **Dateien je Tag:** `JJJJMMTT_BATT.log` (nennt die beiden Datendateien), `JJJJMMTT_BYD_BMS1.log` (Ladestand mit
  Kommastelle, Leistung, Spannung, Strom, Temperatur min/max, Zell-Kennzahlen, Modul-Mittel, jede Zelle),
  `JJJJMMTT_BYD_BMS1_SEC.log` (Ausgangsspannung, Zählerstände geladen/entladen, Ausgleich je Zelle). Dazu
  `JJJJMMTT_BYD_BMS1_HA.log` mit dem, was HA mehr weiß: jeder Temperaturfühler, SOH, Zustand und Fehlernummer des BMS,
  Nummer der tiefsten und höchsten Zelle. Gleiche Zeilen und Zeitstempel wie `…_BYD_BMS1.log`.
- **Ablauf:** Gleich nach dem Speichern die letzten 9 Tage, danach jede Nacht ab 00:20 der Vortag. Der Knopf
  **„Tageslogs von heute schreiben“** schreibt den laufenden Tag bis jetzt; der Nachtlauf ersetzt ihn durch den ganzen
  Tag. Die Tageslogs kommen erst, wenn das Tagesarchiv geschrieben ist, und können es nicht stören.
- **Fehler:** Ist der Ordner nicht erreichbar (Freigabe nicht verbunden) oder fehlt ein Sensor, zeigt die Meldung
  „Akku-Tagesarchiv fehlgeschlagen“ den Grund. Die Integration versucht es stündlich neu und holt die Tage nach,
  solange HA die Werte noch hat. Ein Ordner außerhalb von `/config/byd_hvs_logger/` wird nie von selbst angelegt,
  damit eine fehlende Freigabe auffällt.
  Lag der Ordner zuletzt auf einem eingebundenen Netzwerkspeicher und ist der gerade nicht eingehängt, wird nichts
  geschrieben: HA kann dann einen leeren Ordner gleichen Namens auf der eigenen Platte zurücklassen, und mit Dateien
  darin könnte HA die Freigabe erst wieder einhängen, wenn er leer ist. Hast du den Netzwerkspeicher absichtlich entfernt,
  trag einen anderen Ordner ein.
- **Vorhandene Dateien** aus anderer Quelle (z. B. vom BYD-Logger selbst) werden nie überschrieben; der Tag wird
  ausgelassen und im Ergebnis genannt. Was sie selbst geschrieben hat, merkt sich die Integration in
  `/config/byd_hvs_logger/archiv/tageslogs.json`. Diese Datei nicht löschen: Ohne sie gelten auch die eigenen Dateien
  als fremd und werden nicht mehr ersetzt.
- **Lange unveränderte Werte:** HA löscht nach der Aufbewahrungszeit auch den letzten Stand eines Sensors, der sich
  seither nicht geändert hat (Akku in Ruhe: Leistung 0, gleiche Temperatur). Dann nimmt die Integration den Zustand,
  den HA gerade zeigt, wenn er schon vor dem Zeitpunkt so war, sonst den Stand vom Ende des Vortags.
- **Unterschiede zum BYD-Logger:** HA fragt etwa alle 20 s ab, der Logger alle ~11 s. Die Ausgleichs-Worte 11 und 12
  stehen auf 0, FWA und FWB sind gleich (HA kennt nur die aktive Firmware). Zeit ist Ortszeit ohne Zone wie beim
  Logger. In der Kopfzeile steht die Seriennummer des Akkus wie beim Logger: die Dateien nicht öffentlich teilen.
- **Ausgleich je Zelle (korrigiert in 0.8.1):** Bis 0.8.0 standen in `…_BYD_BMS1_SEC.log` die Bits jedes
  Ausgleichs-Worts gespiegelt (innerhalb von je 16 Zellen: Zelle 1 ↔ 16, 2 ↔ 15 …). Ab 0.8.1 stehen dort die Register,
  wie der BYD-Logger sie schreibt. Schon geschriebene Tage schreibt der nächste Nachtlauf einmal neu, soweit Home
  Assistant ihren Verlauf noch ganz hat (meist 10 Tage); ältere Dateien bleiben, wie sie sind.
- **Grenzen:** bisher nur HVS mit einem Turm (für HVM/HVL und mehrere Türme fehlt eine Vorlage aus dem Logger), nur
  SQLite. Nötig sind diese Sensoren von byd_hvs: Leistung, Strom, Akku- und Ausgangsspannung, Temperatur min/max, vom
  Turm `soc_diagnosis`, `min_cell_voltage_mv`, `max_cell_voltage_mv`, `charge_total`, `discharge_total`.

## Akku-Energie vom Wechselrichter (ab 0.5.0)

Das BMS kann bei kleiner Last zu wenig Strom melden (gemessen an einer HVS 12,8: nachts bis ~0,08 A, übers Jahr ~7 % der
Akku-Energie; Energiebilanz des Wechselrichters und Smart Meter bestätigen die Zähler). Die Energiezähler des
Wechselrichters sind genauer.

- **Einstellen:** Optionen „Akku geladen – Energiezähler“ und „Akku entladen – Energiezähler“ (beide oder keiner;
  Energie-Sensoren mit Langzeitstatistik). Fronius GEN24: SunSpec `…_mppt_module_2_lifetime_energy` (geladen) und
  `…_mppt_module_3_lifetime_energy` (entladen). Gilt, wenn die Integration das Archiv schreibt.
- **Prüfung beim Speichern:** Zähler gegen BMS über die letzten 30 Archivtage. Erwartet: Verhältnis 0,8–1,3 (typisch
  1,0–1,1) und höchstens 30 % der Zählerenergie in Stunden, in denen das BMS klar in die andere Richtung arbeitet –
  sonst Fehler im Dialog (vertauscht, falscher Sensor).
- **Danach** rechnet die Integration sofort alle Archivtage neu (Sekunden): geladen/entladen, Anker, Kapazitäts-Messungen,
  kWh je 100 % – also auch „Nutzbare Kapazität“. Quelle sind die Stundenwerte der Langzeitstatistik; innerhalb der
  Stunde wird nach dem Leistungsverlauf des BMS verteilt (gegen 5-Minuten-Werte aus Solar.web: Kapazitätsfenster ±0,1 kWh).
  Stunden mit Lücke oder Ausreißer bleiben beim BMS. Die BMS-Werte bleiben im Index (`ein_b`, `eout_b`), `es` sagt die
  Quelle des Tages. Felder leeren = zurück auf das BMS.
- **Zähler nicht lesbar** (umbenannt, entfernt, andere Einheit): Der Lauf schreibt den Tag trotzdem mit BMS-Energie,
  meldet „Akku-Tagesarchiv fehlgeschlagen“ mit dem Grund und versucht es stündlich neu; ältere Tage bleiben unverändert.

## BMS-Ereignislog (ab 0.2.0)

- **Wer liest:** Option „BMS-Log lesen durch“ (Einstellungen → Geräte & Dienste → BYD HVS/HVM Logger → Konfigurieren):
  „Integration“ = sie liest selbst, „Skript“ = sie stößt wie bisher `shell_command.byd_bmslog_lesen` des Paketteils bmslog
  an. Ohne Einstellung bleibt es beim Skript, solange es dessen Aktion gibt – sonst liest die Integration. Es liest nie
  beides: Läuft gerade das Skript, überspringt die Integration ihren Lauf (Sperrdatei).
- **Umstieg vom Skript:** Option auf „Integration“ stellen. Die Datenbank `/config/byd_bmslog.db` des Skripts wird
  weiterverwendet (sonst neu unter `/config/byd_hvs_logger/bmslog/byd_bmslog.db`). Danach können aus dem Paketteil
  bmslog `shell_command`, `command_line`-Sensor und Automation weg – die Karten finden den Sensor der Integration selbst.
  Das Skript bleibt nützlich für Exporte des BYD-Loggers (`import`) und einmal den ganzen Verlauf (`read --pages 5000`).
- **Ablauf:** dieselbe Lese-Logik wie das Skript (`bmslog_core.py` wird aus ihm erzeugt): je Lauf nur bis zu Bekanntem,
  höchstens 25 Seiten, in Häppchen mit Pausen, damit byd_hvs weiter abfragen kann; die eigene Abfrage („⏱ Abfrage“) setzt
  während des Lesens aus. Der Versatz der Akku-Uhr wird gemessen und herausgerechnet. Beim Entladen der Integration oder
  Herunterfahren von HA endet ein laufendes Lesen sofort.
- **Sensor „BMS letzte Kalibrierung“:** Zustand = Zeitpunkt der letzten SOC-Feinkalibrierung; Attribute wie beim Sensor
  des Paketteils (`letzte_kalibrierung_soc`, `kalibrierungen_30_tage`, `letzter_fehler`, `akku_uhr_versatz_s`,
  `letzter_lauf` …) plus `quelle` und `liest_gerade`. Die Zusammenfassung wird stündlich und nach jedem Lesen neu
  berechnet.
- **Grobkalibrierung** (ab 0.7.1): „SOC calibration rough“ wird wie die Feinkalibrierung entschlüsselt (SOC vorher →
  Ziel, Spannungen, Strom, Zellen, Temperaturen) und bleibt über 90 Tage hinaus in der Liste. Schon gespeicherte
  Einträge werden beim nächsten Start nachträglich entschlüsselt. Der Sensor zählt weiter nur Feinkalibrierungen.

## Frühwarnung (ab 0.3.0)

- **„Schwächstes Modul“** (mV): tiefste Zelle des Moduls minus Median seines Turms beim tiefsten Ladestand des Tages,
  Median der letzten 7 Tage, an denen der Ladestand bis 10 % fiel – so bleibt der Wert über die Jahreszeiten
  vergleichbar. Gesunde Module liegen bei −5 bis −20 mV. Attribute: `turm`, `modul`, `letzter_tag`, `letzter_wert_mv`,
  `vergleich_mv` und `aenderung_mv` (gegenüber den vergleichbaren Tagen 30–60 Tage davor), `module_mv` (alle Module).
- **„Nutzbare Kapazität“** (kWh): zuletzt gemessene Energie von voll bis leer (sonst von leer bis voll) – leer heißt,
  die tiefste Zelle erreicht ≈ 2,85 V und das BMS setzt 1 %, voll heißt, die höchste Zelle erreicht ≈ 3,65 V und es
  setzt 100 %. Attribute: `entnommen_kwh`, `geladen_kwh` (je mit Datum), `kwh_je_100_soc` (Entladeenergie je
  100 Punkte der SOC-Anzeige, gemessen zwischen 30 und 95 %), `nenn_kwh` und `anteil_nenn_prozent` (aus Akkutyp und Modulzahl von byd_hvs).
- **„SOC-Sprung unten“** (Prozentpunkte): Beim Erreichen von „leer“ zeigte das BMS zuletzt noch so viel und setzte
  dann auf 1 % – ein großer Sprung heißt, das BMS rechnet mit mehr Energie, als die schwächste Zelle hergibt.
  Attribute: `zeit`, `soc_vorher`, `ziel`, `umin_mv`, `mittel_letzte_5`, `oben_punkte`.

Die ersten beiden liest die Integration aus `/config/byd_hvs_logger/archiv/index.json` (nachts geschrieben; ältere Tage
werden nachgerechnet), den dritten aus der Zusammenfassung des BMS-Logs.

## Sagt, was fehlt (ab 0.8.0)

Die Integration prüft, ob alles da ist, was Karten, Tagesarchiv und BMS-Log brauchen. Sie liest dafür nur und ändert
nichts.

- **Hinweise unter Einstellungen → Reparaturen.** Drei Fälle, die sie sicher erkennt:

  | Hinweis | Folge | Lösung |
  |---|---|---|
  | **byd_hvs ist nicht eingerichtet** (oder deaktiviert) | keine Zelldaten, leeres Tagesarchiv, kein eigenes Lesen des BMS-Logs | byd_hvs installieren und hinzufügen |
  | **Modul-Sensoren fehlen** | die Karte „Akku-Zellen“ zeigt keine Zellen, das Tagesarchiv bleibt leer | in byd_hvs „Module zusammenfassen“ (aggregate_modules) einschalten |
  | **Balancing-Sensor ist deaktiviert** (bei byd_hvs ab Werk so) | Karten und Archiv zeigen nicht, welche Zellen ausgeglichen werden | in byd_hvs den Sensor „Balancing Status“ aktivieren, je Turm einer – oder den Hinweis ignorieren |

  Jeder Hinweis nennt den Weg und verschwindet **von selbst**, sobald die Ursache weg ist – ohne Neustart.
  Wer einen Hinweis nicht braucht, klickt darin auf **Ignorieren**; das bleibt so, auch nach einem Neustart.
- **Kein Fehlalarm:** Geprüft wird erst 2 Minuten nach dem Start von Home Assistant, und ein Befund muss eine Minute
  später noch gelten. Ist der Akku gerade nicht erreichbar, behauptet die Integration nicht, dass Sensoren fehlen.
- **Prüfung in den Dialogen:** Beim Einrichten und unter „Konfigurieren“ steht dieselbe Liste: byd_hvs eingerichtet,
  liefert Werte, Modul-Sensoren, Balancing-Sensor, HA-Datenbank SQLite. ✓ gefunden, ✗ fehlt, – noch nicht prüfbar.
  Einrichten geht auch mit ✗.
- **Diagnose zum Herunterladen:** Einstellungen → Geräte & Dienste → BYD HVS/HVM Logger → ⋮ →
  **Diagnosedaten herunterladen**. Drin stehen: Versionen (diese Integration, byd_hvs, Home Assistant), das Ergebnis der Prüfung, die
  Einstellungen, welche Arten von byd_hvs-Sensoren es gibt, der Zustand von BMS-Log und Tagesarchiv mit der letzten
  Meldung, die Automationen des Pakets (ein/aus, zuletzt ausgelöst) und die Helfer `…akku_…` mit ihrem Zustand.
  **Nicht drin:** Seriennummer, Adresse des Akkus, der Ordner der Tageslogs, Namen eigener Automationen, der Inhalt von
  Text-Helfern. Die Datei kannst du so an einen Forenbeitrag oder ein GitHub-Issue hängen.
- **Was sie (noch) nicht meldet:** veraltete oder doppelt geladene Karten, ältere Blueprints und fehlende Helfer. Das
  sieht die Integration nicht sicher; die Karten zeigen fehlende Helfer selbst.

## Technisches

- Zugriff: `GET /api/byd_hvs_logger/archiv/<index|JJJJMMTT>.json` und `GET /api/byd_hvs_logger/bmslog`, beide mit
  Anmeldung (wie die übrige HA-API); andere Dateinamen gibt es nicht.
- Abfrage: alle N Sekunden `homeassistant.update_entity` auf eine aktivierte Entität von byd_hvs. Da byd_hvs einen
  gemeinsamen Koordinator hat, kommen damit alle Werte neu. Das Akku-Steuergerät (BMU) verträgt meist nur eine
  Verbindung – nicht kürzer als nötig einstellen.
- Gemessen an einer HVS 12,8: Ein Auslesen dauert ~9 s; byd_hvs mit 20 s lieferte alle ~29 s, mit der Integration auf
  10 s alle ~19 s. **Schneller als ~20 s geht es nicht.** Die Integration kann die Abfrage nur **häufiger** machen als das
  Intervall von byd_hvs, nicht seltener – wer sie über die Karte steuern will, stellt byd_hvs selbst auf einen großen
  Wert (z. B. 600 s, die Vorgabe).

Lizenz: MIT.

---

## English

Small companion integration for the **[HA BYD HVS/HVM Logger](https://github.com/jdeixi/ha-byd-hvs-hvm-logger)** cards
(BYD Battery-Box Premium HVS/HVM via [byd_hvs](https://github.com/bbr111/byd_hvs)). The cards work without it; it adds:

- **Polling interval:** triggers byd_hvs at the chosen interval (10–600 s) using "update entity" – **without changing the
  byd_hvs settings**. Set it in the card ("⏱ Polling"), via the number entity "Polling interval", or in the options.
  0 = off (the byd_hvs interval applies).
- **BMS log reading** – from 0.2.0 the integration **reads the event log from the battery itself** (address from
  byd_hvs) at a chosen interval (off, 2, 3, 6, 12, 24 h; default 3 h) with a "read now" button, a "next read" sensor and
  a **"BMS last calibration"** sensor (same attributes as the bmslog package sensor). Same reading logic as the package
  script (generated from it): only up to known entries, at most 25 pages per run, in chunks so byd_hvs keeps polling;
  the integration's own polling pauses meanwhile. Option "Read BMS log by": "Integration" or "Script" (keeps triggering
  `shell_command.byd_bmslog_lesen` of the bmslog package part). Without a setting it stays with the script as long as
  that action exists. The script's database `/config/byd_bmslog.db` is reused. From 0.7.1 "SOC calibration rough" is
  decoded like the fine calibration (entries already stored on the next start); the sensor still counts only
  fine calibrations.
- **Early warning** (from 0.3.0): three sensors – **"Weakest module"** (mV: lowest cell of the module vs its tower's
  median at the lowest SOC of the day, median of the last 7 days on which the SOC fell to 10 %; healthy modules −5 to
  −20 mV), **"Usable capacity"** (kWh: latest measured energy from full to empty – the lowest cell at ≈ 2.85 V, the
  highest at ≈ 3.65 V – with the share of the nominal capacity) from the daily archive,
  and **"SOC jump at empty"** (percentage points the BMS was off when the battery became empty) from the BMS log. The
  blueprint `byd_akku_fruehwarnung.yaml` of the card package uses them.
- **Daily archive** (from 0.4.0) – the integration **writes the archive itself**: every night from 00:20 the previous
  day from the HA database (read only, SQLite only), after a restart missing days of the last 9 days – no script, YAML
  or restart needed. Same logic as the package script `archiv/akku_archiv.py` (`archiv_core.py` is generated from it,
  identical files byte for byte); a lock file in the archive folder keeps the integration and the script (1.4.0 or
  later) from writing at the same time. Button "Write daily archive now", sensor **"Daily archive"** (newest day;
  attributes `tage`, `geaendert`, `archiv_quelle`, `letzter_lauf`, `letzter_lauf_ok`, `ergebnis`, `schreibt_gerade`).
  Failures show the notification "Battery daily archive failed" and are retried hourly.
- **Battery energy from the inverter** (from 0.5.0): the BMS can report too little current at low load (on an
  HVS 12.8 up to ~0.08 A at night, ~7 % of the battery energy over a year). Options "Battery charged – energy counter"
  and "Battery discharged – energy counter" (both or none; Fronius GEN24: SunSpec `…_mppt_module_2_lifetime_energy` and
  `…_mppt_module_3_lifetime_energy`). Checked against the BMS on saving (30 days); then all archive days are
  recalculated from the counters' hourly statistics, spread within each hour by the BMS power curve. The BMS values
  stay in the index (`ein_b`, `eout_b`). Option "Write daily archive by":
  "Integration" or "Script" (the automation of the archiv package part keeps writing; the button then triggers
  `shell_command.akku_archiv`). Without a setting it stays with the script as long as that action exists. Switching to
  "Integration" is enough: the package automation (package 1.9.0 or later) sees `archiv_quelle: intern` and does
  nothing; then `/config/scripts/akku_archiv.py` and `/config/packages/akku_archiv.yaml` can go (restart HA). An older
  `akku_archiv.yaml` (up to package 1.8.0) does not check this – remove or replace it when switching.
- **Daily logs in the BYD-Logger format** (from 0.7.0, optional, default off): option "Daily logs – folder" (full
  path; the folder must exist, e.g. a network share mounted in HA under `/share/<name>`; only a folder below
  `/config/byd_hvs_logger/` is created automatically, nothing is written below `/config/www`). The same nightly run
  then also writes the previous day with **every poll** (about every 20 s) as `YYYYMMDD_BATT.log`,
  `YYYYMMDD_BYD_BMS1.log` and `YYYYMMDD_BYD_BMS1_SEC.log`, built like the day logs of the "BYD-Logger mit
  Ladeleistungsbegrenzung" tool (compared with 301 days of real logs of an HVS 12.8; the BYD-Logger loads them via
  "Logdatei laden" → `YYYYMMDD_BATT.log`, tested with one day), plus `YYYYMMDD_BYD_BMS1_HA.log`
  (every temperature probe, SOH, BMS state and error number, number of the lowest and highest cell). About 6 MB per
  day. After saving, the last 9 days are written; the button "Write today's daily logs" writes the current day up to
  now. Files from another source are never overwritten (the integration remembers its own in
  `/config/byd_hvs_logger/archiv/tageslogs.json`; do not delete that file). If the folder cannot be reached, the
  notification "Battery daily archive failed" names the reason and the run is retried hourly; if the folder was on a
  mounted network storage last time and that storage is not mounted now, nothing is written. Differences to the
  logger: ~20 s instead of ~11 s, balancing words 11 and 12 are 0, FWA = FWB. Up to 0.8.0 the bits of each balancing
  word in `…_BYD_BMS1_SEC.log` were mirrored (within each group of 16 cells); 0.8.1 writes the registers as the logger
  does and rewrites days already written once, as far as Home Assistant still has their full history. The header line contains the battery's
  serial number: do not share the files publicly. HVS with one tower only so far; only when the integration writes the
  archive. Sensor attributes `tageslogs_ordner`, `tageslogs_heute`.
- **Tells you what is missing** (from 0.8.0): notices under **Settings → Repairs** when byd_hvs is not set up, when the
  module sensors are missing ("Aggregate modules" is off in byd_hvs) or when the balancing sensor is disabled (the
  byd_hvs default). Each notice says how to fix it and disappears by itself, without a restart; a notice you
  **ignore** stays ignored, across restarts too. No false alarms: the first check runs 2 minutes after Home Assistant
  has started, a finding must still hold a minute later, and while the battery cannot be reached nothing is claimed
  about missing sensors. The setup dialog and "Configure" show the same
  check (✓ found, ✗ missing, – cannot be checked yet). **Download diagnostics** (⋮ on the integration page) gives a
  file for a forum post or GitHub issue: versions, the check result, settings, the kinds of byd_hvs sensors, the state
  of BMS log and daily archive, the package's automations and `…akku_…` helpers. It contains no serial number, no
  battery address, no daily-log folder, no names of your own automations and no content of text helpers. The
  integration only reads; it never changes anything.
- **Daily archive** for "Play back a day" and the **BMS event log** are served from `/config/byd_hvs_logger/` **only to
  logged-in users** (`/api/byd_hvs_logger/archiv/<file>`, `/api/byd_hvs_logger/bmslog`). Nothing lives in `/config/www`
  any more, where it would be public.

Install: Settings → Marketplace → **Add from link** → this URL → **Add** → open it in the list → **Install** (asks you to
connect a GitHub account once) → Settings → Devices & services → Add integration → "BYD HVS/HVM Logger" (if it is not offered
there, restart Home Assistant once; one click:
[↗ start setup](https://my.home-assistant.io/redirect/config_flow_start/?domain=byd_hvs_logger)). Before Home
Assistant 2026.11: HACS → ⋮ → Custom repositories → this URL, type **Integration** → download → restart. Requires Home Assistant 2024.11 or newer; the daily archive needs the default
SQLite database (MariaDB/PostgreSQL are not supported). License: MIT.
