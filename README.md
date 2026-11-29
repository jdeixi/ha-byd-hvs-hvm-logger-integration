# BYD HVS/HVM Logger – Begleit-Integration

Kleine Home-Assistant-Integration zu den Karten **[HA BYD HVS/HVM Logger](https://github.com/jdeixi/ha-byd-hvs-hvm-logger)**
(Akku-Zellen-Karte für die BYD Battery-Box Premium HVS/HVM über die Integration
[byd_hvs](https://github.com/bbr111/byd_hvs)). Die Karten laufen auch ohne sie – mit ihr kommen diese Dinge dazu:

| Funktion | was sie tut |
|---|---|
| **Abfrageintervall** | stößt byd_hvs im gewählten Abstand an (10–600 s) – über die Aktion „Entität aktualisieren“, **ohne die Einstellungen von byd_hvs zu ändern**. Einstellbar in der Karte („⏱ Abfrage“), über die Zahl-Entität „Abfrageintervall“ oder in den Optionen. 0 = aus, dann gilt das Intervall von byd_hvs. |
| **Tagesarchiv** für „Tag abspielen“ | liefert die Tage aus `/config/byd_hvs_logger/archiv/` an die Karte – **nur mit Anmeldung** |
| **BMS-Ereignislog** | **liest das Ereignislog selbst aus dem Akku** (ab 0.2.0; Adresse aus byd_hvs) im gewählten Abstand (Auswahl „BMS-Log lesen“: aus, 2, 3, 6, 12, 24 h; Standard 3 h; Knopf „BMS-Log jetzt lesen“), schreibt es in eine SQLite-Datenbank und liefert die Ereignisliste an das Fenster „BMS-Log“ der Karte – **nur mit Anmeldung**. Sensor **„BMS letzte Kalibrierung“** (letzte SOC-Feinkalibrierung laut BMS, mit Zusammenfassung als Attribute). Wer den Paketteil bmslog (Skript) weiter nutzen will, stellt „BMS-Log lesen durch“ auf „Skript“. |
| **Frühwarnung** (ab 0.3.0) | drei Sensoren: **„Schwächstes Modul“** (mV) und **„Nutzbare Kapazität“** (kWh) aus dem Tagesarchiv (Archiv-Skript ab 1.2.0), **„SOC-Sprung unten“** (Prozentpunkte) aus dem BMS-Log – mit Langzeitstatistik in HA; der Blueprint `byd_akku_fruehwarnung.yaml` des Kartenpakets meldet sich damit. |

Das Tagesarchiv schreibt das Skript `archiv/akku_archiv.py` des Kartenpakets. Früher lagen die Dateien unter
`/config/www` – dort ist alles **ohne Anmeldung** abrufbar. Diese Integration ersetzt das.

## Einrichten

1. HACS → ⋮ → **Benutzerdefinierte Repositories** → `https://github.com/jdeixi/ha-byd-hvs-hvm-logger-integration`, Typ
   **Integration** → „BYD HVS/HVM Logger“ herunterladen → Home Assistant neu starten.
2. Einstellungen → Geräte & Dienste → **Integration hinzufügen** → „BYD HVS/HVM Logger“ → Abfrageintervall wählen
   (0 = aus). Es gibt nur eine Instanz.
3. Wer schon ein Archiv bzw. eine BMS-Ereignisliste unter `/config/www` hatte: verschieben –
   `/config/www/akku-archiv/*` → `/config/byd_hvs_logger/archiv/`,
   `/config/www/byd-bmslog/ereignisse.json` → `/config/byd_hvs_logger/bmslog/ereignisse.json` – und in den Paketdateien
   die neuen Pfade eintragen (siehe Kartenpaket).

Voraussetzung: Home Assistant 2024.11 oder neuer. Nichts wird nach außen geschickt; die Integration spricht nur mit dem Akku
(Adresse aus byd_hvs, Port 8080) und schreibt nur in `/config/byd_hvs_logger/` bzw. in die BMS-Log-Datenbank.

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

Die ersten beiden liest die Integration aus `/config/byd_hvs_logger/archiv/index.json` (das Archiv-Skript schreibt sie
nachts; ältere Tage rechnet es nach), den dritten aus der Zusammenfassung des BMS-Logs.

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
  that action exists. The script's database `/config/byd_bmslog.db` is reused.
- **Early warning** (from 0.3.0): three sensors – **"Weakest module"** (mV: lowest cell of the module vs its tower's
  median at the lowest SOC of the day, median of the last 7 days on which the SOC fell to 10 %; healthy modules −5 to
  −20 mV), **"Usable capacity"** (kWh: latest measured energy from full to empty – the lowest cell at ≈ 2.85 V, the
  highest at ≈ 3.65 V – with the share of the nominal capacity) from the daily archive (archive script 1.2.0 or later),
  and **"SOC jump at empty"** (percentage points the BMS was off when the battery became empty) from the BMS log. The
  blueprint `byd_akku_fruehwarnung.yaml` of the card package uses them.
- **Daily archive** for "Play back a day" and the **BMS event log**: served from `/config/byd_hvs_logger/` **only to
  logged-in users** (`/api/byd_hvs_logger/archiv/<file>`, `/api/byd_hvs_logger/bmslog`). Nothing lives in `/config/www`
  any more, where it would be public.

Install: HACS → Custom repositories → this URL, type **Integration** → download → restart → Settings → Devices & services →
Add integration → "BYD HVS/HVM Logger". Requires Home Assistant 2024.11 or newer. License: MIT.
