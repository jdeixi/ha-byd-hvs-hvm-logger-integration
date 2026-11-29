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
