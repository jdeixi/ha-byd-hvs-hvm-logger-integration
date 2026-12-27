"""Konstanten der Begleit-Integration „BYD HVS/HVM Logger“."""

DOMAIN = "byd_hvs_logger"

# Datenordner unter /config – bewusst NICHT /config/www (dort wäre alles ohne Anmeldung abrufbar)
DATA_DIR = "byd_hvs_logger"
ARCHIV_DIR = "archiv"  # Tagesarchiv für „Tag abspielen“: index.json + JJJJMMTT.json (Integration oder archiv/akku_archiv.py)
BMSLOG_FILE = "bmslog/ereignisse.json"  # Ereignisliste für das Fenster „BMS-Log“ (bmslog/byd_bmslog.py --json-out)

# Abfrageintervall: 0 = aus (es gilt das Intervall von byd_hvs), sonst 10–600 s
CONF_POLL = "abfrage_s"
POLL_MIN = 10
POLL_MAX = 600
BYD_DOMAIN = "byd_hvs"

# BMS-Ereignislog lesen: Abstand in Stunden (0 = aus – dann liest die Automation des Paketteils bmslog wie bisher)
CONF_BMS = "bmslog_h"
BMS_CHOICES = [0, 2, 3, 6, 12, 24]
BMS_DEFAULT = 3
BMS_MIN_GAP_H = 2  # das Akku-Steuergerät beginnt erst nach ~1,5 h Ruhe wieder bei den neuesten Einträgen
BMS_SERVICE = ("shell_command", "byd_bmslog_lesen")  # aus bmslog/bmslog_paket.yaml des Kartenpakets

# Wer liest das BMS-Log: „intern“ = die Integration selbst (ab 0.2.0), „skript“ = Aktion des Paketteils bmslog wie bisher.
# Fehlt die Einstellung, wird beim ersten Lauf entschieden: gibt es die Aktion des Paketteils, bleibt es beim Skript.
CONF_BMS_SOURCE = "bmslog_quelle"
BMS_SOURCES = ["intern", "skript"]
BMS_DB_OLD = "byd_bmslog.db"  # so legt es das Paket-Skript unter /config an – wird weiterverwendet, nicht verschoben
BMS_DB_NEW = "byd_hvs_logger/bmslog/byd_bmslog.db"
BMS_RETRY_MIN = 30  # nach einem fehlgeschlagenen Lesen einmal so viele Minuten später erneut (ab 0.10.2)
BMS_PAGES = 25  # je Lauf höchstens so viele Seiten (à 20 Einträge) – wie im Paket

# Tagesarchiv schreiben (ab 0.4.0): „intern“ = die Integration selbst (archiv_core.py, erzeugt aus dem Paket-Skript),
# „skript“ = wie bisher die Automation des Paketteils archiv (shell_command.akku_archiv); der Knopf stößt dann diese Aktion an.
# Fehlt die Einstellung: gibt es die Aktion des Paketteils, bleibt es beim Skript.
CONF_ARCHIV_SOURCE = "archiv_quelle"
ARCHIV_SOURCES = ["intern", "skript"]
ARCHIV_SERVICE = ("shell_command", "akku_archiv")  # aus archiv/akku_archiv_paket.yaml des Kartenpakets
ARCHIV_AT = (0, 20)  # täglich ab 00:20 Ortszeit den Vortag – wie die Automation des Paketteils
ARCHIV_CATCHUP = 9  # fehlende Tage der letzten 9 Tage nachholen (wie `--catchup 9`)
ARCHIV_NOTIFY_ID = "akku_tagesarchiv"  # dieselbe Meldung wie bei der Automation des Paketteils

# Akku-Energie im Tagesarchiv aus den Energiezählern des Wechselrichters (ab 0.5.0): beide gesetzt = Energie-Kennzahlen
# (geladen/entladen, Kapazität, kWh je 100 %) aus deren Stundenstatistik statt aus der Leistung von byd_hvs.
CONF_ENERGY_IN = "akku_energie_laden"
CONF_ENERGY_OUT = "akku_energie_entladen"

# Tageslogs im Format des BYD-Loggers (ab 0.7.0): Ordner, in den der Nachtlauf den Vortag zusätzlich mit jeder Abfrage
# schreibt (JJJJMMTT_BATT.log, …_BYD_BMS1.log, …_BYD_BMS1_SEC.log, …_BYD_BMS1_HA.log; ab 2 Türmen je Turm …_BYD_BMS2…).
# Leer = aus. Nur wenn die Integration das Archiv schreibt; HVS mit 1–3 Türmen (ab 0.10.0, vorher nur einer).
CONF_LOGS_DIR = "tageslogs_ordner"
BYD_PREFIX = "byd"  # Anfang der Entitäts-IDs von byd_hvs, wie im Archiv

# Tag, an dem zuletzt ein Modul getauscht wurde (ab 1.6.0, JJJJ-MM-TT, leer = nie). byd_hvs kennt keine Nummer je Modul:
# Einen Tausch gegen ein gleiches Modul merkt niemand. Die Auswertungen je Modul zählen dann nur, was nach dem Tag kam.
CONF_MODUL_TAUSCH = "modul_getauscht_am"
# Haken im Formular, wird nie gespeichert: Das Datumsfeld von Home Assistant lässt sich selbst nicht leeren.
CONF_TAUSCH_LOESCHEN = "modul_tausch_loeschen"

# Adresse des Akkus (ab 0.9.0): eigene Einstellung. Bis 0.8.0 las die Integration sie bei jedem Lauf aus dem Eintrag
# von byd_hvs. Jetzt steht sie in den eigenen Optionen; der Eintrag von byd_hvs dient nur noch als Vorschlag im Dialog
# und einmal beim Umstieg einer bestehenden Installation (adresse.py).
CONF_HOST = "akku_adresse"
CONF_PORT = "akku_port"
PORT_DEFAULT = 8080

# Kennzahl-Sensoren über alle Zellen (ab 0.9.0, kennzahlen.py): feste Entitäts-IDs – so erwarten sie Karten, Blueprints
# und Importer des Pakets (bisher aus helfer/byd_akku_zellen.yaml oder vier Template-Helfern).
KENNZAHL_IDS = {
    "zellen_spreizung": "sensor.akku_zellen_spreizung",
    "schwaechste_zelle_abweichung": "sensor.akku_schwachste_zelle_abweichung",
    "tiefste_zellspannung": "sensor.akku_tiefste_zellspannung",
    "hoechste_zellspannung": "sensor.akku_hochste_zellspannung",
}

# Links aus den Hinweisen und Dialogen (ab 0.8.0). Sie gehen als Platzhalter in die Texte, nicht in die Übersetzungen;
# die Sprungziele prüft tools/doku_links.py des Projekts mit. Sprache: die von Home Assistant (Deutsch, sonst Englisch).
LINK_BYD = "/config/integrations/integration/byd_hvs"  # Seite von byd_hvs unter Geräte & Dienste
LINK_EIGEN = "/config/integrations/integration/byd_hvs_logger"  # die eigene Seite (dort „Konfigurieren“)
LINKS = {
    "de": {
        "l_schritt2": "https://github.com/jdeixi/ha-byd-hvs-hvm-logger/blob/main/docs/anleitung.md#2-integration-byd_hvs-einrichten",
        "l_hilfe": "https://github.com/jdeixi/ha-byd-hvs-hvm-logger/blob/main/docs/anleitung.md#wenn-etwas-nicht-klappt",
    },
    "en": {
        "l_schritt2": "https://github.com/jdeixi/ha-byd-hvs-hvm-logger/blob/main/docs/guide.md#2-set-up-the-byd_hvs-integration",
        "l_hilfe": "https://github.com/jdeixi/ha-byd-hvs-hvm-logger/blob/main/docs/guide.md#troubleshooting",
    },
}
