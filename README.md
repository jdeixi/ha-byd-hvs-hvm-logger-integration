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
| **BMS-Ereignislog** | **liest das Ereignislog selbst aus dem Akku** (ab 0.2.0; die Adresse des Akkus steht ab 0.9.0 in den eigenen Einstellungen, byd_hvs liefert den Vorschlag) im gewählten Abstand (Auswahl „BMS-Log lesen“: aus, 2, 3, 6, 12, 24 h; Standard 3 h; Knopf „BMS-Log jetzt lesen“), schreibt es in eine SQLite-Datenbank und liefert die Ereignisliste an das Fenster „BMS-Log“ der Karte – **nur mit Anmeldung**. Sensor **„BMS letzte Kalibrierung“** (letzte SOC-Feinkalibrierung laut BMS, mit Zusammenfassung als Attribute). Ab 0.10.2: Schlägt ein Lesen fehl (Akku nicht erreichbar), versucht sie es **einmal nach 30 min** wieder, danach gilt der gewählte Abstand. Während des Lesens zeigt die Karte (ab Akku-Zellen 0.29.2) „Lesevorgang läuft seit …“ (Attribut `liest_gerade` des Sensors). Wer den Paketteil bmslog (Skript) weiter nutzen will, stellt „BMS-Log lesen durch“ auf „Skript“. |
| **Frühwarnung** (ab 0.3.0) | drei Sensoren: **„Schwächstes Modul“** (mV) und **„Nutzbare Kapazität“** (kWh) aus dem Tagesarchiv, **„SOC-Sprung unten“** (Prozentpunkte) aus dem BMS-Log – mit Langzeitstatistik in HA; der Blueprint `byd_akku_fruehwarnung.yaml` des Kartenpakets meldet sich damit. Ab 1.2.0 dazu **„Ausgleich aufgeholt (experimentell)“** (Ah je Modul aus den Ausgleichsminuten, für die Karte Akku-Zellen; standardmäßig deaktiviert, ohne Langzeitstatistik), ab 1.3.0 **„Rückstand je Modul (experimentell)“** (Ah je Modul, beim Laden gemessen; ebenso standardmäßig deaktiviert). |
| **Kennzahl-Sensoren** (ab 0.9.0) | vier Sensoren über alle Zellen: **Zellen-Spreizung**, **Abweichung der schwächsten Zelle**, **tiefste** und **höchste Zellspannung** – unter den festen Entitäts-IDs, die Karten und Blueprints des Pakets erwarten (`sensor.akku_zellen_spreizung` …). Das YAML-Paket `byd_akku_zellen.yaml` und die vier Template-Helfer braucht es damit nicht mehr. Wer sie schon hat, behält sie: Die Integration legt nichts doppelt an. |
| **Sagt, was fehlt** (ab 0.8.0) | Hinweise unter **Einstellungen → Reparaturen**, wenn byd_hvs nicht eingerichtet ist, die Modul-Sensoren fehlen, der Balancing-Sensor deaktiviert ist oder (ab 0.9.0) die Adresse des Akkus fehlt bzw. Kennzahl-Sensoren verwaist sind oder (ab 1.0.1) die byd_hvs-Sensoren für Türme oder Module deaktiviert sind – jeweils mit dem Weg zur Lösung. Dieselbe Prüfung steht im Einrichtungsdialog und unter „Konfigurieren“. Dazu eine **Diagnose zum Herunterladen** für Forum oder GitHub, ohne persönliche Daten. Die Integration ändert dabei nichts. |

Früher lagen Archiv und BMS-Ereignisliste unter `/config/www` – dort ist alles **ohne Anmeldung** abrufbar. Diese
Integration ersetzt das. Seit 0.4.0 braucht es für Tagesarchiv und BMS-Log auch keine Skripte des Kartenpakets mehr.

## Einrichten

1. Einstellungen → Marketplace → Suche **„BYD HVS/HVM Logger“** → den Eintrag **„BYD HVS/HVM Logger –
   Begleit-Integration“** (Typ Integration) öffnen → **Installieren**
   ([↗ im Marketplace öffnen](https://my.home-assistant.io/redirect/marketplace_repository/?owner=jdeixi&repository=ha-byd-hvs-hvm-logger-integration)). Ein Neustart ist dabei nicht nötig;
   erscheint die Integration im nächsten Schritt nicht, Home Assistant einmal neu starten. Sie steht seit 14.12.2026 im
   Katalog. Findet die Suche sie nicht (der Marketplace liest den Katalog erst nach einigen Stunden neu): Marketplace →
   **Über Link hinzufügen** → `https://github.com/jdeixi/ha-byd-hvs-hvm-logger-integration` → **Hinzufügen** → in der Liste öffnen → **Installieren**
   (verlangt einmal die Verbindung mit einem GitHub-Konto). Vor Home Assistant 2026.11: HACS → Suche „BYD HVS/HVM
   Logger“ (sonst ⋮ → **Benutzerdefinierte Repositories** → dieselbe Adresse, Typ **Integration**) → herunterladen →
   Home Assistant neu starten. Ab 1.3.2 hängt an jedem Release
   die Datei `byd_hvs_logger.zip`; Marketplace und HACS laden genau diese (daher die Download-Zahl). **Von Hand:** die
   Zip aus dem Release in `/config/custom_components/byd_hvs_logger/` entpacken (die Dateien liegen in der Zip ganz
   oben), dann Home Assistant neu starten.
2. Einstellungen → Geräte & Dienste → **Integration hinzufügen** → „BYD HVS/HVM Logger“ → Abfrageintervall wählen
   (0 = aus). Es gibt nur eine Instanz. Mit einem Klick:
   [↗ Einrichtung starten](https://my.home-assistant.io/redirect/config_flow_start/?domain=byd_hvs_logger).
   Der Dialog zeigt ab 0.8.0 gleich, was gefunden wurde und was fehlt (siehe [Sagt, was fehlt](#sagt-was-fehlt-ab-080)).
   Ab 0.9.0 fragt er auch die **Adresse des Akkus** ab (für das BMS-Log). Ist byd_hvs schon eingerichtet, steht
   dessen Adresse als Vorschlag da – einfach bestätigen.
3. Wer schon ein Archiv bzw. eine BMS-Ereignisliste unter `/config/www` hatte: verschieben –
   `/config/www/akku-archiv/*` → `/config/byd_hvs_logger/archiv/`,
   `/config/www/byd-bmslog/ereignisse.json` → `/config/byd_hvs_logger/bmslog/ereignisse.json` – und in den Paketdateien
   die neuen Pfade eintragen (siehe Kartenpaket).

Voraussetzung: Home Assistant 2024.11 oder neuer. Das Tagesarchiv geht ab 1.0.0 mit jeder Datenbank, die Home Assistant
selbst nutzt (SQLite, MariaDB/MySQL, PostgreSQL – bis 0.11.0 nur SQLite). Nichts wird nach außen geschickt; die Integration spricht nur mit dem Akku (Adresse aus
den eigenen Einstellungen, Port 8080), liest die HA-Datenbank nur (Tagesarchiv) und schreibt nur in `/config/byd_hvs_logger/` bzw. in die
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
- **Mehrere Türme (ab 1.1.0):** Das Archiv hat dann auch den Ladestand und die Link-Spannung je Turm (aus
  `tower_<t>_soc_diagnosis` und `tower_<t>_output_voltage` von byd_hvs). Die Karte Akku-Zellen zeigt damit beim Abspielen
  auch älterer Tage je Turm eine Ladestand-Linie und „getrennt“. Das gilt für Tage, die ab 1.1.0 geschrieben werden;
  schon archivierte Tage bleiben, wie sie sind. Mit einem Turm ändert sich nichts (dieselben Dateien Byte für Byte).
- **Datenbank (ab 1.0.0):** Die Integration liest über den Recorder von Home Assistant – nur lesend, über dessen eigene
  Verbindung und im Datenbank-Thread des Recorders, so wie es Home Assistant für Integrationen vorsieht. Darum geht es mit
  SQLite, MariaDB/MySQL und PostgreSQL, ohne Passwort und ohne eigenen Treiber; die Datei der Datenbank öffnet sie nie
  selbst. Das Ergebnis ist dasselbe wie bisher (geprüft: dieselben Dateien Byte für Byte wie das Skript, mit allen drei
  Datenbanken). Das Skript des Paketteils liest weiter nur SQLite.
- **Fehler** (z. B. keine Modul-Sensoren von byd_hvs, Recorder läuft nicht) erscheinen wie bisher als Meldung
  „Akku-Tagesarchiv fehlgeschlagen“ in der Seitenleiste; nach einem Fehler versucht es die Integration stündlich neu,
  bei Erfolg verschwindet die Meldung.
- **Sensor „Tagesarchiv“:** Zustand = neuester Tag im Archiv (sollte gestern sein), gleich wer schreibt. Attribute:
  `tage`, `geaendert`, `archiv_quelle`, `letzter_lauf`, `letzter_lauf_ok`, `ergebnis`, `schreibt_gerade`,
  ab 0.5.0 `energie_quelle`, `energie_zaehler`, `tage_energie_zaehler`, ab 0.7.0 `tageslogs_ordner`, `tageslogs_heute`.

## Alte Tage aus dem BYD-Logger (ab 0.6.0)

Die Karte **Daten-Import** des Kartenpakets (ab 1.19.0) rechnet die Tageslogs des „BYD-Logger mit Ladeleistungsbegrenzung“ im
Browser um und schickt die Tage an die Integration (nur mit Administrator-Konto). Vorhandene Tage werden nie überschrieben.
Bei mehreren Türmen schickt die Karte ab 0.3.0 (Paket 1.41.0) auch Ladestand und Link-Spannung je Turm mit – aber nur an
die Integration ab 1.1.0; ältere bekommen die Tage ohne diese Werte.
Beim Rückgängigmachen verschwinden nur Tage, die allein aus dem Logger stammen. Die Kennzahlen für „Verlauf & Bericht“ rechnet
der nächtliche Lauf nach (bis zu 25 s je Nacht, bei vielen Tagen also über mehrere Nächte).

## Tageslogs im Format des BYD-Loggers (ab 0.7.0, optional)

Das Tagesarchiv hat alle 2 Minuten einen Wert, ohne Strom, Zählerstände und einzelne Temperaturen. Den feinen Verlauf
(jede Abfrage, etwa alle 20 s) löscht HA nach etwa 10 Tagen. Mit dieser Option schreibt der Nachtlauf ihn vorher als
Dateien weg, aufgebaut wie die Tageslogs des „BYD-Logger mit Ladeleistungsbegrenzung“ (verglichen mit 301 Tagen echter
Logs einer HVS 12,8). Der BYD-Logger lädt sie über „Logdatei laden“ → `JJJJMMTT_BATT.log` (getestet mit einem Tag einer
HVS 12,8).

- **Voraussetzung:** **HVS mit 1–3 Türmen** (mehrere ab 0.10.0). Bei HVM oder mehr als drei Türmen lehnt der Dialog
  den Ordner ab.
- **Mehrere Türme (ab 0.10.0):** je Turm ein eigenes Paar `…_BYD_BMS2.log` / `…_BYD_BMS2_SEC.log` usw. (dazu
  `…_BYD_BMS2_HA.log`), aufgebaut wie bei einem Turm, Zellen und Module je Turm ab 1; `BATT.log` nennt alle. Alle
  Dateien eines Tages haben dieselben Zeitstempel (eine Zeile nur, wenn alle Türme vollständig sind). Leistung von der
  Anlage, Spannung, Strom, Temperatur und Ausgangsspannung vom Turm. Vorlage: Dateien des BYD-Loggers von einem HVS mit
  2 Türmen; 3 Türme abgeleitet. **An einer echten Anlage mit 2 Türmen** (HVS, HA Container) werden die Tageslogs
  geschrieben und der BYD-Logger lädt sie; laut Rückmeldung passten die Werte eines Tages zu dessen eigenen Dateien (die Messungen
  liegen nur weiter auseinander). 3 Türme:
  an keiner echten Anlage gelaufen, Entitäts-IDs für Turm 3 aus dem Namensmuster von byd_hvs erschlossen. Bei einem
  Turm ändert sich nichts.
- **Einschalten:** Konfigurieren → „Tageslogs – Ordner“ → den vollständigen Pfad **eintippen** (ein Textfeld, keine
  Auswahl). Leer = aus. Gilt, wenn die Integration das Archiv schreibt. Passt etwas nicht, sagt der Dialog ab 0.11.0
  in der Sprache von Home Assistant genau, was (Pfad ohne `/` am Anfang, HVM statt HVS, zu viele Türme).
- **Ordner:** Es muss ihn schon geben.
  - **Home Assistant OS:** am besten eine in HA eingebundene Freigabe (Einstellungen → System → Speicher →
    Netzwerkspeicher hinzufügen, Verwendung „Freigabe“ → `/share/<Name>`).
  - **Home Assistant Container (Docker):** Den Menüpunkt „Netzwerkspeicher“ gibt es dort nicht. Die Freigabe am
    Rechner einhängen, den Ordner dem Container als Volume geben (z. B. `/mnt/nas/akkulogs:/media/akkulogs`) und den
    Pfad **aus Sicht des Containers** eintragen. Nimm dabei einen **Unterordner** der Freigabe, z. B.
    `/media/akkulogs/byd`: Ist die Freigabe einmal nicht verbunden, fehlt auch der Unterordner, und die Integration
    schreibt nichts, statt die Platte des Rechners zu füllen. (Home Assistant Core: der Pfad am Rechner selbst.)
  - **Ohne Netzwerkspeicher:** Nur `/config/byd_hvs_logger/tage` (oder ein anderer Ordner unter
    `/config/byd_hvs_logger/`) wird von selbst angelegt; das landet aber in jeder HA-Sicherung (rund 6 MB je Tag,
    2,2 GB im Jahr).
  - Unter `/config/www` schreibt die Integration nicht, dort wäre alles ohne Anmeldung abrufbar. Beim Speichern prüft
    der Dialog, ob der Ordner da und beschreibbar ist.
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
  Mit Home Assistant Container erkennt die Integration eine fehlende Freigabe so nicht (ein Volume gilt im Container
  immer als eingehängt) – darum dort der Unterordner.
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
- **Grenzen:** nur HVS mit 1–3 Türmen (für HVM/HVL fehlt eine Vorlage aus dem Logger; Türme mit verschieden vielen
  Modulen gehen nicht). Ab 1.0.0 mit jeder Datenbank von Home Assistant (vorher nur SQLite). Nötig sind diese Sensoren von byd_hvs: Leistung, Strom, Akku- und Ausgangsspannung, Temperatur min/max, vom
  Turm `soc_diagnosis`, `min_cell_voltage_mv`, `max_cell_voltage_mv`, `charge_total`, `discharge_total`. Bei 2–3 Türmen
  statt Strom, Akku- und Ausgangsspannung und Temperatur der Anlage die des Turms (`tower_<t>_battery_voltage`,
  `…_current`, `…_temperature_min_cell`, `…_temperature_max_cell`, `…_output_voltage`; ob byd_hvs sie eingeschaltet
  anlegt, ist bei mehreren Türmen nicht geprüft).

## Akku-Energie vom Wechselrichter (ab 0.5.0)

Das BMS kann bei kleiner Last zu wenig Strom melden (gemessen an einer HVS 12,8: nachts bis ~0,08 A, übers Jahr ~7 % der
Akku-Energie; Energiebilanz des Wechselrichters und Smart Meter bestätigen die Zähler). Die Energiezähler des
Wechselrichters sind genauer.

- **Einstellen:** Optionen „Akku geladen – Energiezähler“ und „Akku entladen – Energiezähler“ (beide oder keiner;
  Energie-Sensoren mit Langzeitstatistik). Fronius mit fronius_modbus: „Speicher-Ladeenergie gesamt“ (geladen) und
  „Speicher-Entladeenergie gesamt“ (entladen); mit der Integration „SunSpec“ gehen auch `…_mppt_module_2_lifetime_energy`
  und `…_mppt_module_3_lifetime_energy` (an einer Anlage verglichen: Stunde für Stunde gleich). Gilt, wenn die Integration das Archiv schreibt.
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
- **Adresse des Akkus (ab 0.9.0):** Zum Lesen braucht die Integration die Adresse des Akkus im Netzwerk. Sie steht in
  den **eigenen Einstellungen** (Konfigurieren → „Adresse des Akkus“ und „Port des Akkus“, Standard 8080). Beim
  Einrichten und unter „Konfigurieren“ wird die Adresse vorgeschlagen, die byd_hvs abfragt; gespeichert wird, was du
  absendest. **Beim Update von 0.8.0 oder älter** übernimmt die Integration die Adresse einmal von selbst aus byd_hvs –
  es ist nichts zu tun. Danach sieht sie nur noch in den eigenen Einstellungen nach: Bekommt der Akku eine andere
  Adresse, hier **und** in byd_hvs ändern. Fehlt die Adresse, obwohl die Integration das BMS-Log selbst lesen soll,
  steht das unter Einstellungen → Reparaturen. Geprüft wird beim Speichern nur die Form; verbunden wird erst beim
  Lesen.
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
- **Grobkalibrierung** (ab 0.7.1): „SOC calibration rough“ wird wie die Feinkalibrierung entschlüsselt (angezeigter
  SOC und Ziel, Spannungen, Strom, Zellen, Temperaturen) und bleibt über 90 Tage hinaus in der Liste. Schon gespeicherte
  Einträge werden beim nächsten Start nachträglich entschlüsselt. Der Sensor zählt weiter nur Feinkalibrierungen.
- **„Events additional info“** (ab 0.9.0): Der Zusatzeintrag zu jedem „Events record“ wird entschlüsselt – SOC, SoH,
  Akku- und Ausgangsspannung, Nummer der höchsten und tiefsten Zelle, des wärmsten und kältesten Fühlers und die
  anstehenden Warnungen des BMS. Die Karte (Akku-Zellen ab 0.27.0, Kartenpaket 1.31.0) zeigt das im BMS-Log-Fenster.
  Schon gespeicherte Einträge werden beim nächsten Start nachträglich entschlüsselt.
- **Kalibrierungen ohne „Sprung“** (ab 0.10.1): Der Zusatztext heißt „angezeigt 6 % · Ziel 9 %“ statt „SOC 6 → 9 %“,
  beim Ende einer Kalibrierung („SOC calibration stop“) mit „(Rest)“. Bei der Feinkalibrierung springt der Ladestand
  nicht: Das BMS führt die Anzeige danach schrittweise nach (die Grobkalibrierung wird gleich beschriftet, dort ist das
  nicht nachgemessen). Die Sprünge an den Enden (auf 1 bzw. 100 %)
  behalten den Pfeil. Schon gespeicherte Einträge schreibt die Integration beim nächsten Start einmal um. Das Attribut
  `letzte_kalibrierung_soc` bleibt „6 → 9 %“; die Karten (ab Kartenpaket 1.35.1) bauen den Text aus `kalibrierungen`.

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
- **„Ausgleich aufgeholt (experimentell)“** (Ah, ab 1.2.0, **standardmäßig aus**): Einschalten: Einstellungen →
  Geräte & Dienste → BYD HVS/HVM Logger → Entitäten → „Ausgleich aufgeholt (experimentell)“ anklicken → ⚙ →
  **Aktivieren** (HA lädt die Integration nach 30 Sekunden neu, dann hat er Werte). Wie viel jedes Modul in 30 Tagen gegenüber dem Median seines Turms durch den
  Ausgleich (Balancing) aufgeholt hat. Gerechnet aus den Ausgleichsminuten je Zelle im Tagesarchiv: je Tag Turm-Median
  minus Minuten des Moduls, mal Ausgleichsstrom (66 mA, gemessen an einer HVS, ±15 %; bei HVM nicht gemessen).
  + = aufgeholt (die anderen Module wurden mehr ausgeglichen), − = mehr ausgeglichen als der Median. Das ist **keine
  Messung**: Wo ein Modul steht, sagt es nicht – nur, ob und wie viel der Ausgleich es verschiebt. Zustand: das Modul
  mit dem größten Wert. Attribute: `turm`, `modul`, `bis` (neuester Tag), `strom_ma`, `module_ah_7`, `module_ah_30`,
  `module_ah_90` (alle Module, 7/30/90 Kalendertage), `tage_7`/`tage_30`/`tage_90` (gezählte Tage je Turm),
  `tage_unvollstaendig_30` (nicht gezählt: Turm mit anderer Modulzahl, oder ein importierter Logger-Tag, an dem nur das
  letzte Modul 0 Minuten hat – ältere Logger-Dateien hatten zu kurze Ausgleichswerte). Die Karte Akku-Zellen zeigt
  den Wert im Modulkasten, solange der Sensor aktiviert ist.
- **„Rückstand je Modul (experimentell)“** (Ah, ab 1.3.0, **standardmäßig aus**, Einschalten wie oben): wie viel
  Ladung ein Modul weniger hat als der Median der Module seines Turms (+ = weniger geladen, − = mehr). **Gemessen**
  beim Laden: Jede Zelle kreuzt bei etwa 60 % Ladestand eine kleine Stufe in der Spannung (3338/3343/3348 mV); wo die
  Zellen eines Moduls sie später kreuzen als die übrigen, fehlt ihnen Ladung – der Abstand in Ah ist der Rückstand.
  Vorher wird jede Zellspannung um Strom × Widerstand der Zelle berichtigt. Den **Widerstand je Zelle lernt die
  Integration selbst** aus den Stromsprüngen (mindestens 2 A zwischen zwei aufeinanderfolgenden Abfragen,
  Ladestand 30–90 %). **Am schnellsten geht das mit einem Abfrageintervall von 20 s**; ab 1.5.0 lernt sie auch mit 30–60 s, bei
  60 s etwa halb so schnell (bis 1.4.1 nur, wenn die Abfragen höchstens 25 s auseinanderlagen). Die Spannung einer Zelle gibt
  nach einem Stromsprung noch etwas nach; je später die nächste Abfrage, desto größer schiene der Widerstand. Das rechnet sie
  heraus (bestimmt an einer HVS). Kommen die Werte seltener als alle 80 s, lernt sie nichts. Erst ab 100 Sprüngen misst sie. Zwischen zwei Messungen rechnet sie mit den Ausgleichsminuten weiter, eine neue Messung wird mit
  dem Stand gemittelt. Die **Spanne** (± Ah) wächst mit den Tagen seit der Messung; nach 6 Wochen ohne Messung gibt es
  keine Zahl mehr, nach einer Lücke von über 2 Stunden in den Daten auch nicht (bis zur nächsten Messung). Gemessen wird
  nur bis 6 A Ladestrom. **Geprüft ist das nur an einer HVS** beim Laden aus dem Netz mit weniger als 5 A im Winter; bei
  HVM, stärkerem Strom oder im Sommer ist es ungeprüft. Gerechnet wird stündlich aus dem Recorder (SQLite, MariaDB,
  PostgreSQL) und **nur, solange der Sensor aktiviert ist**; beim ersten Mal liest die Integration so weit zurück, wie
  der Recorder Daten hält (höchstens 10 Tage). Der Stand liegt in `.storage/byd_hvs_logger.modul_soc`. Jeder Turm
  rechnet für sich, mit seinem eigenen Strom (`sensor.byd_tower_<t>_current`). Zustand: der größte Rückstand.
  Attribute je Turm und Modul: `rueckstand_ah`, `spanne_ah`, `status` (`lernt`, `wartet`, `gemessen`, `gerechnet`,
  `zu_alt`, `unbekannt`), `messwert_ah`, `gemessen_am`; je Turm `ah_zelle`, `widerstand_spruenge`,
  `widerstand_bereit`, `widerstand_modul_mohm` (Median je Modul gegen den Turm), `grund` (`strom`, `zellen`, `r`:
  warum die letzte Ladung nicht gemessen wurde), `uebersprungen`, `letzte_messung`. Ab 1.3.1: `tuerme` (Turmnummer je
  Listenplatz – fehlt einem Turm das Ergebnis, rutschen die übrigen nach vorn), `rechnet` (ein Lauf liest gerade),
  `ohne_ergebnis` (je ausgelassenem Turm der Grund, z. B. `keine_zellen`: ein Modul ohne Zellwerte in der letzten
  Stunde) und `hinweis` (`keine_module`: keine Modul-Sensoren im Recorder). Ab 1.4.1: `abfrage_abstand_s` (je Turm, wie
  weit die letzten Abfragen mit Strom üblicherweise auseinanderlagen; leer, bis fünf da sind, und nach dem Ändern des
  Intervalls) und `abfrage_abstand_max_s` (80, in 1.4.1 noch 25) – liegt der erste Wert darüber, lernt der Sensor so nicht, und
  Akku-Zellen ab 0.51.2 nennt den Grund. Dazu wie bisher `letzter_lauf` (leer =
  erster Lauf steht aus, etwa 3 Minuten nach dem Einschalten) und `fehler`. Die Karte Akku-Zellen zeigt
  „Rückstand ‹exp.› 1,0 Ah ±0,5“, „gleichauf“ (innerhalb der Spanne) oder den Status im Modulkasten – ab Akku-Zellen
  0.39.1 ohne Ergebnis „noch offen“, „rechnet …“, „Fehler“ oder „keine Daten“ mit dem Grund im Tooltip.

  **Dauerverlust je Modul (ab 1.4.0):** Verliert ein Modul jeden Tag etwas mehr Ladung als die übrigen, wächst sein
  Rückstand stetig. Die Integration lernt das aus den Messungen und rechnet es zwischen zwei Messungen mit ein. Weil
  auch ein etwas anderer Ausgleichsstrom als 66 mA wie ein Verlust aussähe, schätzt sie beides zusammen. Ein Verlust
  gilt erst ab 5 Messungen über mindestens 21 Tage und nur, wenn er mindestens dreimal so groß ist wie seine
  Unsicherheit – bis dahin ändert sich an der Rechnung nichts. Kleine Verluste brauchen länger, und wird jeden Tag
  gleich viel ausgeglichen, lässt er sich gar nicht trennen („lernt“ bleibt stehen). Nach dem Update von 1.3.x rechnet
  der erste Lauf die letzten 10 Tage aus dem Recorder dafür einmal nach. Attribute je Turm und Modul:
  `verlust_ah_tag` (+ = verliert mehr als der Median der Module, − = weniger; leer, solange gelernt wird),
  `verlust_unsicherheit`, `verlust_status` (`lernt`, `gelernt`, `keiner` = sicher unter
  30 mAh am Tag, bei HVM 65); je Turm `verlust_grenze_ah_tag` (diese Grenze), `verlust_messungen`, `verlust_tage`, `ausgleich_ma` (womit die Rechnung den Ausgleich ansetzt, sobald ein Verlust gelernt ist – ein Rechenwert, keine Strommessung);
  dazu `verlust_min`. Geprüft an einer HVS und an erfundenen Verläufen. Ab 1.4.0 zählt außerdem der Ausgleich mit, der
  zwischen der Messung bei etwa 60 % und dem Ende derselben Ladung lief, und der Rückstand bleibt auch dann auf den
  Median der Module bezogen, wenn sie zu verschiedenen Zeiten ausgleichen.

Die ersten beiden und „Ausgleich aufgeholt“ liest die Integration aus `/config/byd_hvs_logger/archiv/index.json` (nachts geschrieben; ältere Tage
werden nachgerechnet), den dritten aus der Zusammenfassung des BMS-Logs.

## Kennzahl-Sensoren (ab 0.9.0)

Vier Sensoren über alle Zellen aller Türme. Bisher kamen sie aus dem YAML-Paket `helfer/byd_akku_zellen.yaml` des
Kartenpakets oder aus vier Template-Helfern. Jetzt legt die Integration sie an – ohne Datei, ohne `configuration.yaml`,
ohne Neustart.

| Sensor | Entitäts-ID | Wert |
|---|---|---|
| Zellen-Spreizung | `sensor.akku_zellen_spreizung` | höchste − tiefste Zelle, mV |
| Schwächste Zelle Abweichung | `sensor.akku_schwachste_zelle_abweichung` | tiefste Zelle − Median aller Zellen, mV (negativ = die Zelle liegt darunter) |
| Tiefste Zellspannung | `sensor.akku_tiefste_zellspannung` | V |
| Höchste Zellspannung | `sensor.akku_hochste_zellspannung` | V |

- **Feste Entitäts-IDs**, auch wenn Home Assistant auf Englisch läuft: Karten, Blueprints und der Importer des Pakets
  erwarten genau diese.
- **Gerät (ab 0.10.1):** Die vier hängen am Gerät des Akkus von byd_hvs, so wie früher die Template-Helfer.
  - Der Name des Geräts steht vorne, sie heißen also z. B. „BYD Akku Zellen-Spreizung“.
  - Gibt es kein Gerät von byd_hvs, hängen sie am Gerät der Integration („BYD HVS/HVM Logger …“).
  - Schaltet man byd_hvs aus, sind die vier mit dem Gerät aus. Schaltet man es wieder ein, sind sie nach etwa 30 s
    zurück, ohne Neustart.
  - Bis 0.10.0 hingen sie am Gerät der Integration. Nach dem Update wechseln sie beim nächsten Start von selbst das
    Gerät, Entitäts-ID und Statistik bleiben.
- **Voraussetzung:** byd_hvs mit „Zelldaten pro Modul aggregieren“. Gerechnet wird wie in den Vorlagen des Pakets: dieselben
  Einheiten, dasselbe Runden, „nicht verfügbar“, sobald weniger als 90 % der Zellen da sind. Neu ist nur: ein Wert je
  Abfrage von byd_hvs statt einer je Modul.
- **Ohne die Sensoren „Modules“ / „Towers“ (ab 1.0.1):** Sind sie in byd_hvs deaktiviert, zählt die Integration Türme
  und Module an den Modul-Sensoren ab (auch deaktivierte Module zählen mit, die 90-%-Prüfung bleibt). Fehlt dazu
  „Module Cell Count“, ist das größte Modul das Maß. Bis 1.0.0 waren die vier Sensoren dann „nicht verfügbar“. Andere
  Teile des Pakets brauchen die Sensoren weiter; ein Hinweis unter „Reparaturen“ nennt sie.
- **Du hast die Sensoren schon** (YAML-Paket oder Template-Helfer)? Dann ändert sich nichts. Ist eine der vier IDs
  belegt, legt die Integration diesen Sensor nicht an und fasst deinen nicht an. Es entsteht kein `…_2`.
- **Umsteigen** ist freiwillig: das YAML-Paket bzw. die Template-Helfer entfernen. Beim YAML-Paket danach Home
  Assistant neu starten und die verwaisten Sensoren unter Einstellungen → Geräte & Dienste → Entitäten löschen (ein
  Hinweis unter „Reparaturen“ nennt sie, ab 0.11.0 mit je einem Link, der die Entitäten-Liste mit dem Sensor öffnet).
  Einen Knopf zum Löschen gibt es nicht: Die Einträge gehören nicht zur Integration, und eine Integration darf nur
  löschen, was sie selbst angelegt hat. Die Integration legt sie dann von selbst unter denselben IDs an, ohne
  Neustart. Verlauf und Langzeitstatistik hängen an der Entitäts-ID und laufen weiter; es fehlen nur die Minuten
  dazwischen.
- Unter „Diagnosedaten herunterladen“ steht je Sensor, ob er von der Integration kommt oder wem die ID sonst gehört.

## Sagt, was fehlt (ab 0.8.0)

Die Integration prüft, ob alles da ist, was Karten, Tagesarchiv und BMS-Log brauchen. Sie liest dafür nur und ändert
nichts.

- **Hinweise unter Einstellungen → Reparaturen.** Sechs Fälle, die sie sicher erkennt:

  | Hinweis | Folge | Lösung |
  |---|---|---|
  | **byd_hvs ist nicht eingerichtet** (oder deaktiviert) | keine Zelldaten, leeres Tagesarchiv, kein eigenes Lesen des BMS-Logs | byd_hvs installieren und hinzufügen |
  | **Modul-Sensoren fehlen** | die Karte „Akku-Zellen“ zeigt keine Zellen, das Tagesarchiv bleibt leer | in byd_hvs „Zelldaten pro Modul aggregieren“ (aggregate_modules) einschalten |
  | **Balancing-Sensor ist deaktiviert** (bei byd_hvs ab Werk so) | Karten und Archiv zeigen nicht, welche Zellen ausgeglichen werden | in byd_hvs den Sensor „Balancing Status“ aktivieren, je Turm einer – oder den Hinweis ignorieren |
  | **Adresse des Akkus fehlt** (ab 0.9.0; nur wenn die Integration das BMS-Log selbst lesen soll) | das BMS-Log wird nicht gelesen | unter „Konfigurieren“ die Adresse eintragen (byd_hvs liefert den Vorschlag) – oder „BMS-Log lesen alle (h)“ auf 0 stellen |
  | **Kennzahl-Sensoren liefern nichts mehr** (ab 0.9.0; ein Sensor aus dem entfernten YAML-Paket steht nur noch im Register) | Karten und Automationen des Pakets bekommen keine Werte | die genannten Sensoren unter Entitäten löschen (ab 0.11.0 führt je ein Link im Hinweis hin) – die Integration legt sie dann selbst an |
  | **Sensoren für Türme oder Module sind deaktiviert** (ab 1.0.1; „Modules“, „Module Cell Count“, bei mehreren Türmen „Towers“) | die Zell-Warnung nennt die schwächste Zelle nicht, die Akku-Steuerung kennt die Nennkapazität nicht (ohne `capacity_kwh`), die Vorlagen aus `byd_akku_zellen.yaml` sind nicht verfügbar; die Kennzahl-Sensoren der Integration rechnen trotzdem | in byd_hvs die genannten Sensoren aktivieren (je einer mit Link im Hinweis) – oder den Hinweis ignorieren |

  Jeder Hinweis nennt den Weg und verschwindet **von selbst**, sobald die Ursache weg ist – ohne Neustart.
  Wer einen Hinweis nicht braucht, klickt darin auf **Ignorieren**; das bleibt so, auch nach einem Neustart.
- **Kein Fehlalarm:** Geprüft wird erst 2 Minuten nach dem Start von Home Assistant, und ein Befund muss eine Minute
  später noch gelten. Ist der Akku gerade nicht erreichbar, behauptet die Integration nicht, dass Sensoren fehlen.
- **Prüfung in den Dialogen:** Beim Einrichten und unter „Konfigurieren“ steht dieselbe Liste: byd_hvs eingerichtet,
  liefert Werte, Modul-Sensoren, Balancing-Sensor, Recorder von HA läuft (bis 0.11.0: HA-Datenbank SQLite). ✓ gefunden, ✗ fehlt, – noch nicht prüfbar.
  Einrichten geht auch mit ✗.
- **Diagnose zum Herunterladen:** Einstellungen → Geräte & Dienste → BYD HVS/HVM Logger → ⋮ →
  **Diagnosedaten herunterladen**. Drin stehen: Versionen (diese Integration, byd_hvs, Home Assistant), das Ergebnis der Prüfung, die
  Einstellungen, welche Arten von byd_hvs-Sensoren es gibt, der Zustand von BMS-Log und Tagesarchiv mit der letzten
  Meldung, die Automationen des Pakets (ein/aus, zuletzt ausgelöst) und die Helfer `…akku_…` mit ihrem Zustand.
  **Nicht drin:** Seriennummer (ab 1.5.3 auch nicht als Teil einer Entitäts-ID), volle MAC-Adressen und die meisten
  ähnlich langen Kennungen anderer Geräte in Entitäts-IDs (ab 1.5.4), Adresse des Akkus (nur, ob eine eingetragen ist), der Ordner der
  Tageslogs, Rechner- und Benutzername einer Datenbank im Netz (ab 1.5.5), Namen eigener Automationen, der Inhalt von Text-Helfern. Kurze Kennungen, wie die 6 Zeichen in
  `sensor.shellyplug_s_…`, und solche mit wenigen Ziffern können stehen bleiben. Sieh die Datei kurz durch, bevor du sie an einen Forenbeitrag oder ein GitHub-Issue hängst.
- **Was sie (noch) nicht meldet:** veraltete oder doppelt geladene Karten, ältere Blueprints und fehlende Helfer. Das
  sieht die Integration nicht sicher; die Karten zeigen fehlende Helfer selbst.

## Technisches

- Zugriff: `GET /api/byd_hvs_logger/archiv/<index|JJJJMMTT>.json` und `GET /api/byd_hvs_logger/bmslog`, beide mit
  Anmeldung (wie die übrige HA-API); andere Dateinamen gibt es nicht.
- Andere Integrationen: Von byd_hvs nutzt die Integration nur die Entitäten und die Aktion „Entität aktualisieren“.
  Den Konfigurationseintrag von byd_hvs liest sie ab 0.9.0 nur noch an einer Stelle (`adresse.py`): für den Vorschlag
  der Akku-Adresse im Dialog und einmal beim Update einer bestehenden Installation. Im Betrieb zählen nur die eigenen
  Einstellungen. Geändert wird an byd_hvs nie etwas.
- Abfrage: alle N Sekunden `homeassistant.update_entity` auf eine aktivierte Entität von byd_hvs. Da byd_hvs einen
  gemeinsamen Koordinator hat, kommen damit alle Werte neu. Das Akku-Steuergerät (BMU) verträgt meist nur eine
  Verbindung – nicht kürzer als nötig einstellen.
- Gemessen an einer HVS 12,8: Ein Auslesen dauert ~9 s; byd_hvs mit 20 s lieferte alle ~29 s, mit der Integration auf
  10 s alle ~19 s und auf 20 s alle 20 s. **Schneller als ~20 s geht es nicht:** byd_hvs wartet je Turm 4 s, bei über 128
  Zellen 8 s, Türme nacheinander, und Home Assistant lässt danach 10 s Pause. Daraus gerechnet: 3 Türme mit je höchstens 128
  Zellen etwa alle 24 s, 2 oder 3 Türme mit mehr Zellen alle 28 bzw. 37 s. Die Integration kann die Abfrage nur **häufiger** machen als das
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
- **BMS log reading** – from 0.2.0 the integration **reads the event log from the battery itself** at a chosen interval (off, 2, 3, 6, 12, 24 h; default 3 h) with a "read now" button, a "next read" sensor and
  a **"BMS last calibration"** sensor (same attributes as the bmslog package sensor). Same reading logic as the package
  script (generated from it): only up to known entries, at most 25 pages per run, in chunks so byd_hvs keeps polling;
  the integration's own polling pauses meanwhile. Option "Read BMS log by": "Integration" or "Script" (keeps triggering
  `shell_command.byd_bmslog_lesen` of the bmslog package part). Without a setting it stays with the script as long as
  that action exists. The script's database `/config/byd_bmslog.db` is reused. From 0.7.1 "SOC calibration rough" is
  decoded like the fine calibration (entries already stored on the next start); the sensor still counts only
  fine calibrations. From 0.9.0 "Events additional info" (the extra entry for every "Events record") is decoded too:
  SOC, SoH, battery and output voltage, the numbers of the highest and lowest cell and of the warmest and coldest
  probe, and the pending BMS warnings (shown by the cell card from 0.27.0, card package 1.31.0). From 0.10.1 the extra
  text of a calibration reads "angezeigt 6 % · Ziel 9 %" (shown / target) instead of "SOC 6 → 9 %", with "(Rest)" at
  the end of a calibration: with fine calibration the state of charge does not jump, the BMS moves the display there
  step by step (rough calibration gets the same labels; not measured there). The jumps at the ends (to 1 or 100 %) keep the arrow. Stored entries are rewritten once on the next start.
  The attribute `letzte_kalibrierung_soc` stays "6 → 9 %"; the cards (card package 1.35.1 or later) build the text
  from `kalibrierungen`.
  From 0.10.2, if a read fails (battery not reachable), the integration tries **once more after 30 min**, then the
  chosen interval applies again. While reading, the cell card (0.29.2 or later) shows "Reading since …" (attribute
  `liest_gerade` of the sensor).
- **Battery address** (from 0.9.0): to read the BMS log the integration needs the battery's address on your network.
  It lives in the integration's **own settings** (Configure → "Battery address" and "Battery port", default 8080).
  The setup dialog and "Configure" suggest the address that byd_hvs polls; what you submit is what gets saved.
  **When updating from 0.8.0 or older** the integration copies the address from byd_hvs once by itself – nothing to
  do. After that it only looks at its own settings: if the battery gets a different address, change it here **and** in
  byd_hvs. If the address is missing although the integration is supposed to read the BMS log itself, a notice under
  Settings → Repairs says so. Only the format is checked on saving; the connection is made when reading. Up to 0.8.0
  the address was read from the byd_hvs config entry on every run; now that entry is read in one place only
  (`adresse.py`): for the suggestion in the dialog and once on update.
- **Early warning** (from 0.3.0): three sensors – **"Weakest module"** (mV: lowest cell of the module vs its tower's
  median at the lowest SOC of the day, median of the last 7 days on which the SOC fell to 10 %; healthy modules −5 to
  −20 mV), **"Usable capacity"** (kWh: latest measured energy from full to empty – the lowest cell at ≈ 2.85 V, the
  highest at ≈ 3.65 V – with the share of the nominal capacity) from the daily archive,
  and **"SOC jump at empty"** (percentage points the BMS was off when the battery became empty) from the BMS log. The
  blueprint `byd_akku_fruehwarnung.yaml` of the card package uses them. From 1.2.0 also **"Balancing caught up (experimental)"** (Ah, **off by default** – enable it: Settings →
  Devices & services → BYD HVS/HVM Logger → Entities → click "Balancing caught up (experimental)" → ⚙ → **Enable**;
  HA reloads the integration after 30 seconds):
  how much each module caught up with its tower's median through balancing in 30 days – per day the tower median of
  the balancing minutes per cell minus the module's minutes, times the balancing current (66 mA, measured on an HVS,
  ±15 %; not measured on HVM); + = caught up, − = balanced more than the median. **Not a measurement** – it does not
  say where a module stands, only how much balancing moves it. Attributes per module for 7/30/90 days
  (`module_ah_7`, `module_ah_30`, `module_ah_90`); the Battery cells card shows it in the module box.
  From 1.3.0 also **"Module lag (experimental)"** (Ah, **off by default**, enable it the same way): how much less
  charge a module holds than the median of the modules in its tower (+ = less charged). **Measured** while charging:
  every cell crosses a small voltage step at about 60 % (3338/3343/3348 mV); where a module's cells cross it later,
  they hold less charge, and the distance in Ah is the lag. Each cell voltage is first corrected by current × the
  cell's resistance, which the integration **learns by itself** from current steps (at least 2 A between two
  consecutive polls, SOC 30–90 %; measuring starts after 100 steps). **A polling interval of 20 s is fastest**; from 1.5.0 it also
  learns at 30–60 s, at 60 s about half as fast (up to 1.4.1 only with polls at most 25 s apart). After a current step the cell
  voltage keeps settling a little, so the later the next poll, the larger the resistance would seem; this is corrected for
  (determined on one HVS). With values less often than every 80 s it learns nothing. Between measurements it carries the value forward with the
  balancing minutes; a new measurement is averaged with it. The **range** (± Ah) grows with the days since the
  measurement; no number after 6 weeks without a measurement or after a data gap of more than 2 hours. Only charges
  up to 6 A are measured. **Tested on one HVS only** (grid charging below 5 A in winter); untested on HVM, at
  higher current or in summer. It runs hourly from the recorder (SQLite, MariaDB, PostgreSQL) and **only while the
  sensor is enabled**; the first run reads back as far as the recorder keeps data (at most 10 days). State in
  `.storage/byd_hvs_logger.modul_soc`. Attributes per tower and module: `rueckstand_ah`, `spanne_ah`, `status`,
  `messwert_ah`, `gemessen_am`, plus per tower the learned resistance (`widerstand_spruenge`, `widerstand_bereit`,
  `widerstand_modul_mohm`) and why the last charge was not measured (`grund`). From 1.3.1: `tuerme` (tower number for
  each list position – if a tower has no result, the others move up), `rechnet` (a run is reading right now),
  `ohne_ergebnis` (reason per skipped tower, e.g. `keine_zellen`: a module without cell values in the last hour) and
  `hinweis` (`keine_module`: no module sensors in the recorder). From 1.4.1: `abfrage_abstand_s` (per tower, the usual
  spacing of the last polls with current flowing; empty until there are five, and after changing the interval) and
  `abfrage_abstand_max_s` (80, in 1.4.1 still 25) – if the first is above the second, the sensor cannot learn, and Battery cells
  0.51.2 or later gives the reason.
  `letzter_lauf` empty = the first run is still due
  (about 3 minutes after enabling). From Battery cells 0.39.1 the card shows "pending", "computing …", "error" or
  "no data" with the reason in the tooltip instead of nothing.
  **Steady loss per module (from 1.4.0):** if a module loses a little more charge every day than the others, its lag
  keeps growing. The integration learns this from the measurements and includes it between two measurements. A balancing
  current slightly different from 66 mA would look like a loss too, so both are estimated together. A loss only counts
  after 5 measurements over at least 21 days and only if it is at least three times its uncertainty – until then the
  calculation is unchanged. Small losses take longer, and if balancing is the same every day it cannot be separated at
  all ("learning" stays). After updating from 1.3.x the first run goes through the last 10 days of the recorder once to
  catch up. Attributes per tower and module: `verlust_ah_tag` (+ = loses more than the median of the modules, − =
  less; empty while learning), `verlust_unsicherheit` (uncertainty), `verlust_status` (`lernt` = learning, `gelernt` =
  learned, `keiner` = safely below 30 mAh per day, 65 on HVM); per tower `verlust_grenze_ah_tag` (that limit), `verlust_messungen`, `verlust_tage`, `ausgleich_ma` (what the
  calculation uses for balancing once a loss is learned – a fitted value, not a measured current); plus `verlust_min`. Tested on one HVS and on made-up data. From 1.4.0 the
  balancing between the measurement at about 60 % and the end of the same charge counts as well, and the lag stays
  relative to the median of the modules even if they balance at different times.
- **Daily archive** (from 0.4.0) – the integration **writes the archive itself**: every night from 00:20 the previous
  day from the HA database (read only), after a restart missing days of the last 9 days – no script, YAML
  or restart needed. From 1.0.0 it reads through Home Assistant's recorder (its own connection, in the recorder's
  database thread), so it works with SQLite, MariaDB/MySQL and PostgreSQL – no password, no extra driver; up to 0.11.0
  SQLite only. The package script still reads SQLite only. Same logic as the package script `archiv/akku_archiv.py` (`archiv_core.py` is generated from it,
  identical files byte for byte); a lock file in the archive folder keeps the integration and the script (1.4.0 or
  later) from writing at the same time. Button "Write daily archive now", sensor **"Daily archive"** (newest day;
  attributes `tage`, `geaendert`, `archiv_quelle`, `letzter_lauf`, `letzter_lauf_ok`, `ergebnis`, `schreibt_gerade`).
  Failures show the notification "Battery daily archive failed" and are retried hourly.
- **Battery energy from the inverter** (from 0.5.0): the BMS can report too little current at low load (on an
  HVS 12.8 up to ~0.08 A at night, ~7 % of the battery energy over a year). Options "Battery charged – energy counter"
  and "Battery discharged – energy counter" (both or none; Fronius with fronius_modbus: "Storage charging lifetime energy"
  and "Storage discharging lifetime energy"; with the "SunSpec" integration `…_mppt_module_2_lifetime_energy` and
  `…_mppt_module_3_lifetime_energy` work too – compared on one system, identical hour by hour). Checked against the BMS on saving (30 days); then all archive days are
  recalculated from the counters' hourly statistics, spread within each hour by the BMS power curve. The BMS values
  stay in the index (`ein_b`, `eout_b`). Option "Write daily archive by":
  "Integration" or "Script" (the automation of the archiv package part keeps writing; the button then triggers
  `shell_command.akku_archiv`). Without a setting it stays with the script as long as that action exists. Switching to
  "Integration" is enough: the package automation (package 1.9.0 or later) sees `archiv_quelle: intern` and does
  nothing; then `/config/scripts/akku_archiv.py` and `/config/packages/akku_archiv.yaml` can go (restart HA). An older
  `akku_archiv.yaml` (up to package 1.8.0) does not check this – remove or replace it when switching.
- **Daily logs in the BYD-Logger format** (from 0.7.0, optional, default off; HVS with 1–3 towers, several from 0.10.0):
  option "Daily logs – folder" (type the full path; the folder must exist, e.g. a network share mounted in HA under
  `/share/<name>`; with Home Assistant Container (Docker) mount the share on the host, pass the folder to the
  container as a volume, e.g. `/mnt/nas/akkulogs:/media/akkulogs`, and enter a subfolder as the container sees it,
  e.g. `/media/akkulogs/byd` – if the share is not connected, the subfolder is missing and nothing is written;
  only a folder below
  `/config/byd_hvs_logger/` is created automatically, nothing is written below `/config/www`; from 0.11.0 the dialog
  says in Home Assistant's language what does not fit: path without a leading `/`, HVM instead of HVS, too many
  towers). The same nightly run
  then also writes the previous day with **every poll** (about every 20 s) as `YYYYMMDD_BATT.log`,
  `YYYYMMDD_BYD_BMS1.log` and `YYYYMMDD_BYD_BMS1_SEC.log`, built like the day logs of the "BYD-Logger mit
  Ladeleistungsbegrenzung" tool (compared with 301 days of real logs of an HVS 12.8; the BYD-Logger loads them via
  "Logdatei laden" → `YYYYMMDD_BATT.log`, tested with one day), plus `YYYYMMDD_BYD_BMS1_HA.log`
  (every temperature probe, SOH, BMS state and error number, number of the lowest and highest cell). About 6 MB per
  day. After saving, the last 9 days are written; the button "Write today's daily logs" writes the current day up to
  now. Files from another source are never overwritten (the integration remembers its own in
  `/config/byd_hvs_logger/archiv/tageslogs.json`; do not delete that file). If the folder cannot be reached, the
  notification "Battery daily archive failed" names the reason and the run is retried hourly; if the folder was on a
  mounted network storage last time and that storage is not mounted now, nothing is written (inside a container this
  cannot be detected – hence the subfolder there). Differences to the
  logger: ~20 s instead of ~11 s, balancing words 11 and 12 are 0, FWA = FWB. Up to 0.8.0 the bits of each balancing
  word in `…_BYD_BMS1_SEC.log` were mirrored (within each group of 16 cells); 0.8.1 writes the registers as the logger
  does and rewrites days already written once, as far as Home Assistant still has their full history. The header line contains the battery's
  serial number: do not share the files publicly. HVS with 1–3 towers; only when the integration writes the
  archive. With 2 or 3 towers (from 0.10.0) every tower gets its own `…_BYD_BMS<t>.log` / `…_SEC.log` / `…_HA.log`,
  all with the same time stamps (a row only when all towers are complete); power is the system's, voltage, current,
  temperature and output voltage the tower's (`tower_<t>_battery_voltage`, `…_current`, `…_temperature_min_cell`,
  `…_temperature_max_cell`, `…_output_voltage` – whether byd_hvs creates them enabled is not checked). Modelled on BYD-Logger files of an HVS with 2 towers, 3 towers derived;
  **on a real system with 2 towers** (HVS, HA Container) the daily logs are written and the BYD-Logger loads them;
  according to a user's report the values of one day matched its own files (the readings are just further apart). 3 towers: not run on a real system, tower 3 entity IDs
  inferred. Sensor attributes `tageslogs_ordner`, `tageslogs_heute`.
- **Key-figure sensors** (from 0.9.0): four sensors across all cells – cell spread (`sensor.akku_zellen_spreizung`, mV),
  weakest cell deviation (`sensor.akku_schwachste_zelle_abweichung`, lowest cell minus the median of all cells, mV),
  lowest and highest cell voltage (`sensor.akku_tiefste_zellspannung`, `sensor.akku_hochste_zellspannung`, V). They
  replace the YAML package `helfer/byd_akku_zellen.yaml` and the four template helpers of the card package: no file,
  no `configuration.yaml`, no restart. The entity IDs are fixed, also in an English Home Assistant, because the cards,
  blueprints and the importer expect exactly these. From 0.10.1 they belong to the battery device of byd_hvs, like the template helpers did, so
  the device name comes first (e.g. "BYD Akku Zellen-Spreizung"). Without a byd_hvs device they belong to the
  integration's own device. When byd_hvs is disabled, the four are disabled with its device. When it is enabled again,
  they are back after about 30 s without a restart. After updating from 0.10.0 they move to the battery device at the
  next start; entity ID and statistics stay the same. Needs byd_hvs with "Aggregate cell data per module"; the values are calculated
  exactly like the package templates (unavailable below 90 % of the cells), once per byd_hvs poll. From 1.0.1, when
  the byd_hvs sensors "Modules" / "Towers" are disabled, the integration counts towers and modules from the module
  sensors (disabled modules count too, the 90 % check stays; without "Module Cell Count" the largest module is the
  measure) – up to 1.0.0 the four were unavailable then. **You already have
  these sensors?** Nothing changes: if one of the four IDs is taken, the integration does not create that sensor and
  never touches yours – no `…_2`. Switching is optional: remove the YAML package or the template helpers; with the
  YAML package restart Home Assistant and delete the orphaned sensors under Settings → Devices & services → Entities
  (a notice under Repairs lists them, from 0.11.0 with a link per sensor that opens the entity list with it; there is no
  delete button, because the entries do not belong to this integration and an integration may only delete what it
  created itself). The integration then creates them by itself under the same IDs, without a
  restart; history and long-term statistics follow the entity ID and continue.
- **Tells you what is missing** (from 0.8.0): notices under **Settings → Repairs** when byd_hvs is not set up, when the
  module sensors are missing ("Aggregate cell data per module" is off in byd_hvs), when the balancing sensor is disabled (the
  byd_hvs default) or (from 0.9.0) when the battery address is missing or key-figure sensors of a removed YAML package
  are left orphaned in the registry, or (from 1.0.1) when the byd_hvs sensors "Modules", "Module Cell Count" or, with
  several towers, "Towers" are disabled (the cell warning, the battery control's nominal capacity and the YAML
  templates need them). Each notice says how to fix it and disappears by itself, without a restart; a notice you
  **ignore** stays ignored, across restarts too. No false alarms: the first check runs 2 minutes after Home Assistant
  has started, a finding must still hold a minute later, and while the battery cannot be reached nothing is claimed
  about missing sensors. The setup dialog and "Configure" show the same
  check (✓ found, ✗ missing, – cannot be checked yet). **Download diagnostics** (⋮ on the integration page) gives a
  file for a forum post or GitHub issue: versions, the check result, settings, the kinds of byd_hvs sensors, the state
  of BMS log and daily archive, the package's automations and `…akku_…` helpers. It contains no serial number
  (from 1.5.3 not as part of an entity ID either), no full MAC addresses and hardly any similarly long identifiers of
  other devices in entity IDs (from 1.5.4), no battery address (only whether one is set), no daily-log folder, no host or
  user name of a networked database (from 1.5.5), no names of your own automations and no content of text helpers. Short identifiers, such as the 6 characters in `sensor.shellyplug_s_…`, and
  those with few digits may remain, so have a quick look at the file before posting it. The
  integration only reads; it never changes anything.
- **Daily archive** for "Play back a day" and the **BMS event log** are served from `/config/byd_hvs_logger/` **only to
  logged-in users** (`/api/byd_hvs_logger/archiv/<file>`, `/api/byd_hvs_logger/bmslog`). Nothing lives in `/config/www`
  any more, where it would be public.

Install: Settings → Marketplace → search **"BYD HVS/HVM Logger"** → open **"BYD HVS/HVM Logger – Begleit-Integration"**
(type Integration; [↗ open in the Marketplace](https://my.home-assistant.io/redirect/marketplace_repository/?owner=jdeixi&repository=ha-byd-hvs-hvm-logger-integration)) → **Install**; if the
search does not find it yet (in the catalogue since 14 Dec 2026; the Marketplace re-reads it only every few hours):
**Add from link** → this URL → **Add** → open it in the list → **Install** (asks you to connect a GitHub account once) → Settings → Devices & services → Add integration → "BYD HVS/HVM Logger" (if it is not offered
there, restart Home Assistant once; one click:
[↗ start setup](https://my.home-assistant.io/redirect/config_flow_start/?domain=byd_hvs_logger)). Before Home
Assistant 2026.11: HACS → search "BYD HVS/HVM Logger" (or ⋮ → Custom repositories → this URL, type **Integration**) →
download → restart. From 1.3.2 every
release carries `byd_hvs_logger.zip`, which Marketplace and HACS download (hence the download count); by hand: unpack it
into `/config/custom_components/byd_hvs_logger/` (the files sit at the top of the zip) and restart. Requires Home Assistant 2024.11 or newer; from 1.0.0 the daily archive works
with any database Home Assistant uses (SQLite, MariaDB/MySQL, PostgreSQL; up to 0.11.0 SQLite only). License: MIT.
