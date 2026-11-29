"""Konstanten der Begleit-Integration „BYD HVS/HVM Logger“."""

DOMAIN = "byd_hvs_logger"

# Datenordner unter /config – bewusst NICHT /config/www (dort wäre alles ohne Anmeldung abrufbar)
DATA_DIR = "byd_hvs_logger"
ARCHIV_DIR = "archiv"  # Tagesarchiv für „Tag abspielen“: index.json + JJJJMMTT.json (archiv/akku_archiv.py des Kartenpakets)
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
BMS_PAGES = 25  # je Lauf höchstens so viele Seiten (à 20 Einträge) – wie im Paket
