# BYD HVS/HVM Logger – Begleit-Integration

Kleine Home-Assistant-Integration zu den Karten **[HA BYD HVS/HVM Logger](https://github.com/jdeixi/ha-byd-hvs-hvm-logger)**
(Akku-Zellen-Karte für die BYD Battery-Box Premium HVS/HVM über die Integration
[byd_hvs](https://github.com/bbr111/byd_hvs)). Die Karten laufen auch ohne sie – mit ihr kommen drei Dinge dazu:

| Funktion | was sie tut |
|---|---|
| **Abfrageintervall** | stößt byd_hvs im gewählten Abstand an (10–600 s) – über die Aktion „Entität aktualisieren“, **ohne die Einstellungen von byd_hvs zu ändern**. Einstellbar in der Karte („⏱ Abfrage“), über die Zahl-Entität „Abfrageintervall“ oder in den Optionen. 0 = aus, dann gilt das Intervall von byd_hvs. |
| **Tagesarchiv** für „Tag abspielen“ | liefert die Tage aus `/config/byd_hvs_logger/archiv/` an die Karte – **nur mit Anmeldung** |
| **BMS-Ereignislog** | liefert die Ereignisliste aus `/config/byd_hvs_logger/bmslog/ereignisse.json` an das Fenster „BMS-Log“ – **nur mit Anmeldung** – und stößt das Lesen im gewählten Abstand an (Auswahl „BMS-Log lesen“: aus, 2, 3, 6, 12, 24 h; Standard 3 h; dazu Knopf „BMS-Log jetzt lesen“ und Sensoren „nächster Lesevorgang“/„zuletzt angestoßen“). Gelesen wird über die Aktion `shell_command.byd_bmslog_lesen` aus dem Paketteil bmslog. |

Die Dateien schreiben die Skripte des Kartenpakets (`archiv/akku_archiv.py`, `bmslog/byd_bmslog.py`). Früher lagen sie unter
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

Voraussetzung: Home Assistant 2024.11 oder neuer. Nichts wird nach außen geschickt; die Integration liest und schreibt nur
in `/config/byd_hvs_logger/`.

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
- **BMS log reading** at a chosen interval (off, 2, 3, 6, 12, 24 h; default 3 h) with a "read now" button and a "next
  read" sensor – via `shell_command.byd_bmslog_lesen` from the bmslog package part.
- **Daily archive** for "Play back a day" and the **BMS event log**: served from `/config/byd_hvs_logger/` **only to
  logged-in users** (`/api/byd_hvs_logger/archiv/<file>`, `/api/byd_hvs_logger/bmslog`). Nothing lives in `/config/www`
  any more, where it would be public.

Install: HACS → Custom repositories → this URL, type **Integration** → download → restart → Settings → Devices & services →
Add integration → "BYD HVS/HVM Logger". Requires Home Assistant 2024.11 or newer. License: MIT.
