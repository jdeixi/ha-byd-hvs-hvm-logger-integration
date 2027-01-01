"""BMS-Ereignislog lesen – AUTOMATISCH ERZEUGT aus bmslog/byd_bmslog.py des Kartenpakets „HA BYD HVS/HVM Logger“
(tools/bmslog_vendor.py). Nicht von Hand ändern: Änderungen im Paket-Skript machen und neu erzeugen.

In Home Assistant: Ausgaben gehen ins Protokoll (_say), Wartezeiten enden sofort, wenn STOP gesetzt ist (_sleep).
"""
# ruff: noqa
import argparse
import json
import os
import socket
import sqlite3
import sys
import time
from datetime import datetime, timedelta, timezone

try:
    from zoneinfo import ZoneInfo
except ImportError:  # Python < 3.9
    ZoneInfo = None


import logging as _logging
import threading as _threading

_LOGGER = _logging.getLogger(__name__)
STOP = _threading.Event()  # gesetzt → laufendes Lesen bricht bei der nächsten Wartezeit ab
LAUF = _threading.local()  # LAUF.stop: eigenes Abbruch-Signal des Laufs in diesem Thread, statt STOP (bmslog_reader)


def _say(*args, **kwargs):
    """print-Ersatz: eine Zeile ins Protokoll (Debug), Fehler-Ausgaben als Warnung."""
    text = " ".join(str(a) for a in args)
    if kwargs.get("file") is not None:
        _LOGGER.warning(text)
    elif text:
        _LOGGER.debug(text)


def _sleep(seconds):
    """time.sleep-Ersatz, der beim Stopp sofort abbricht."""
    if (getattr(LAUF, "stop", None) or STOP).wait(seconds):
        raise SystemExit("abgebrochen (Integration entladen oder Home Assistant fährt herunter)")

SCHEMA_VERSION = 2
# Ereignisse mit Schnappschuss ab Byte 8: [8] Status, [9] SOC, [10] SoH (bei Kalibrierungen: Ziel-SOC),
# [11-12] Akkuspannung 0,1 V, [13-14] Ausgangsspannung 0,1 V, [15-16] Strom 0,1 A (vorzeichenbehaftet),
# [17-18] höchste Zelle mV, [19-20] tiefste Zelle mV, [21] höchste Temperatur °C, [22] tiefste Temperatur °C
SNAPSHOT = {2, 3, 4, 5, 6, 7, 8, 9, 10, 13, 14, 16, 19, 20}
CALIBRATION = {8, 9, 10, 16}  # Byte 10 = Ziel-SOC statt SoH
# Code 8 („SOC calibration rough“) erst ab Paket 1.29.0 entschlüsselt – geprüft an zwei HVM-Logs mit Be Connect
# Code 21 („Events record“, neueres Be Connect: „Events additional info“) ab Paket 1.31.0 entschlüsselt. Er kommt
# zusammen mit einem Code 2 derselben Sekunde und trägt statt der Messwerte Nummern: [17] Zelle mit der höchsten,
# [18] mit der tiefsten Spannung, [19] wärmster, [20] kältester Temperaturfühler (Be Connect nennt alle vier „Cell NO.“).
# [9]–[14] wie im Schnappschuss; [15]–[16] und [21]–[22] sind leer. Geprüft an 633 Einträgen aus zwei HVM-Logs mit
# Be Connect: Ladestand, SoH, beide Spannungen, die vier Nummern und die Warnungen stimmen bei jedem Eintrag.
NUMBERS = {21}
REDECODE = {"1.29.0": (8,), "1.31.0": (21,)}  # je Version: Codes, deren schon gespeicherte Einträge ohne Werte nachgeholt werden
# Warnungen: Bytes [0-1], [2-3], [4-5] (bei Be Connect „Warning 1/2/3“), je Bit eine Meldung; [6-7] „Fault“ (Namen
# unbekannt → nur als Zahl). Bit 0–3 geprüft mit Be Connect; Bit 4–15 nach der Liste des Statusworts in der Bibliothek
# bydhvs – nicht mit Be Connect geprüft, darum mit „?“ ausgegeben.
WARNINGS = ("Battery Over Voltage", "Battery Under Voltage", "Cells OverVoltage", "Cells UnderVoltage",
            "Cells Imbalance", "Charging High Temperature(Cells)", "Charging Low Temperature(Cells)",
            "DisCharging High Temperature(Cells)", "DisCharging Low Temperature(Cells)", "Charging OverCurrent(Cells)",
            "DisCharging OverCurrent(Cells)", "Charging OverCurrent(Hardware)", "Short Circuit", "Inversly Connection",
            "Interlock switch Abnormal", "AirSwitch Abnormal")
WARNINGS_CHECKED = 4
FAULT_WORDS = ("fault", "error", "alarm", "protect")
# Ereignisnamen beim direkten Lesen – BMS wie im Export (auch dessen Schreibweise), Rest nach sarnau/BYD-Battery-Box-Infos
BMS_NAMES = {0: "Power ON", 1: "Power OFF", 2: "Events record", 3: "Timing", 4: "Start Charging", 5: "Stop Charging",
             6: "Start DisCharging", 7: "Stop DisCharging", 8: "SOC calibration rough", 9: "SOC calibration fine",
             10: "SOC calibration stop", 11: "CAN Communication failed", 12: "Serial Communication failed",
             13: "Precharge Command received", 14: "Precharge Successful", 15: "PreCharge Failure",
             16: "Start end SOC calbration", 17: "Start Balancing", 18: "Stop Balancing", 19: "Address registered",
             20: "System Functional safety fault", 21: "Events record", 101: "Start Firmware Update",
             102: "Firmware Update finished", 103: "Firmware Update fails", 104: "Firmware Jumpinto other section",
             105: "Parameters table Update", 106: "SN Code was Changed", 107: "Current Calibration",
             108: "Battery Voltage Calibration", 109: "PackVoltage Calibration", 110: "SOC/SOH Calibration",
             111: "DateTime Calibration"}
BMU_NAMES = {0: "Power ON", 1: "Power OFF", 2: "Events record", 4: "Start Charging", 5: "Stop Charging",
             6: "Start DisCharging", 7: "Stop DisCharging", 32: "System status changed", 33: "Erase BMS Firmware",
             36: "Functional Safety Info", 38: "SOP Info", 39: "BCU Hardware failt", 101: "Firmware Start to Update",
             102: "Firmware Update Successful", 103: "Firmware Update failure", 104: "Firmware Jumpinto other section",
             105: "Parameters table Update", 106: "SN Code Changed", 111: "DateTime Calibration",
             112: "BMS disconnected with BMU", 113: "BMU F/W Reset", 114: "BMU Watchdog Reset", 115: "PreCharge Failed",
             116: "Address registration failed", 117: "Parameters table Load Failed", 118: "System timing log",
             120: "Parameters table updating done"}
NAMES_DE = {  # nur zur Anzeige; gespeichert wird der Originaltext
    "SOC calibration rough": "SOC-Grobkalibrierung",
    "SOC calibration fine": "SOC-Feinkalibrierung",
    "Start end SOC calbration": "SOC-Kalibrierung am Ende (Start)",
    "SOC calibration stop": "SOC-Kalibrierung beendet",
}


def default_db():
    return "/config/byd_bmslog.db" if os.path.isdir("/config/.storage") else os.path.abspath("byd_bmslog.db")


def ha_timezone():
    for p in ("/config/.storage/core.config",):
        try:
            return json.load(open(p, encoding="utf-8"))["data"]["time_zone"]
        except (OSError, ValueError, KeyError):
            pass
    return None


def connect(path):
    db = sqlite3.connect(path)
    db.executescript("""
        CREATE TABLE IF NOT EXISTS events (
          id INTEGER PRIMARY KEY,
          ts_bms TEXT NOT NULL,          -- 'JJJJ-MM-TT hh:mm:ss' wie im Log (Uhr des Akkus, UTC)
          ts_utc TEXT NOT NULL,          -- korrigiert um den gemessenen Versatz der Akku-Uhr (Export: = ts_bms)
          ts_local TEXT,                 -- ts_utc in Ortszeit
          clock_offset_s INTEGER,        -- Versatz der Akku-Uhr beim Lesen (Akku − echt), Export: leer
          code INTEGER NOT NULL,
          event TEXT NOT NULL,
          raw TEXT NOT NULL,             -- 23 Datenbytes hex, mit Leerzeichen
          soc INTEGER, soc_target INTEGER, soh INTEGER,
          u_bat REAL, u_out REAL, i_a REAL,
          u_max_mv INTEGER, u_min_mv INTEGER, t_max INTEGER, t_min INTEGER,
          info TEXT,
          unit INTEGER,                  -- 0 = BMU, 1–3 = BMS Turm (beim Export unbekannt: leer)
          source TEXT, imported_at TEXT,
          UNIQUE (ts_bms, code, raw)
        );
        CREATE INDEX IF NOT EXISTS events_code_ts ON events (code, ts_utc);
        CREATE INDEX IF NOT EXISTS events_ts ON events (ts_utc);
        CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
    """)
    cols = [r[1] for r in db.execute("PRAGMA table_info(events)")]
    if "ts_bms" not in cols:
        raise SystemExit(f"{path}: Datenbank aus einer Vorabversion – bitte löschen und neu einlesen")
    db.execute("INSERT OR IGNORE INTO meta VALUES ('schema', ?)", (str(SCHEMA_VERSION),))
    redecode(db)
    relabel(db)
    return db


def redecode(db):
    """Einträge ohne Werte, deren Code erst eine neuere Version entschlüsselt (REDECODE), nachträglich entschlüsseln.
    Läuft bei jedem Öffnen (über den Index schnell), damit auch Einträge nachgeholt werden, die eine ältere Skript- oder
    Integrationsversion später in dieselbe Datenbank schreibt. Nie BMU-Einträge."""
    codes = sorted({c for cs in REDECODE.values() for c in cs})
    n = 0
    for rid, code, raw in db.execute(
            f"SELECT id, code, raw FROM events WHERE code IN ({','.join('?' * len(codes))}) AND soc IS NULL "
            "AND (unit IS NULL OR unit != 0)", codes).fetchall():
        try:
            b = [int(x, 16) for x in raw.split()]
        except ValueError:
            continue
        d = decode(code, b)
        if d:
            db.execute("UPDATE events SET soc = ?, soc_target = ?, soh = ?, u_bat = ?, u_out = ?, i_a = ?, u_max_mv = ?, "
                       "u_min_mv = ?, t_max = ?, t_min = ?, info = ? WHERE id = ?",
                       (d.get("soc"), d.get("soc_target"), d.get("soh"), d.get("u_bat"), d.get("u_out"), d.get("i_a"),
                        d.get("u_max_mv"), d.get("u_min_mv"), d.get("t_max"), d.get("t_min"), d.get("info"), rid))
            n += 1
    if n:
        db.commit()
    return n


def relabel(db):
    """Kalibrier-Texte älterer Versionen („SOC 6 → 9 %“ bei Code 8/9/10) auf die Schreibweise von cal_info() bringen.
    Läuft bei jedem Öffnen; nach dem ersten Mal findet die Abfrage nichts mehr (Code über den Index)."""
    rows = db.execute("SELECT id, code, soc, soc_target FROM events WHERE code IN (8, 9, 10) AND soc IS NOT NULL "
                      "AND soc_target IS NOT NULL AND info LIKE 'SOC % → % %'").fetchall()
    for rid, code, soc, ziel in rows:
        db.execute("UPDATE events SET info = ? WHERE id = ?", (cal_info(code, soc, ziel), rid))
    if rows:
        db.commit()
    return len(rows)


def le16(b, i, signed=False):
    v = b[i] | (b[i + 1] << 8)
    return v - 65536 if signed and v >= 32768 else v


def warnings(b):
    """Warnungen aus den Bytes 0–7 als Textteile: „W1 Cells OverVoltage, Battery Over Voltage“, „W2 …“, „Fault 0x0004“.
    Sprachneutral (Namen wie bei Be Connect), damit auch eine ältere Karte sie lesbar zeigt."""
    out = []
    for n in range(3):
        w = le16(b, 2 * n)
        names = [WARNINGS[i] + ("" if i < WARNINGS_CHECKED else "?") for i in range(16) if w >> i & 1]
        if names:
            out.append(f"W{n + 1} " + ", ".join(names))
    if le16(b, 6):
        out.append(f"Fault 0x{le16(b, 6):04X}")
    return out


def cal_info(code, soc, ziel):
    """Zusatztext einer Kalibrierung (ab Paket 1.35.1). Bei Code 9 (fein) springt der Ladestand nicht: Byte 9 ist der
    angezeigte Ladestand (ganze Zahl, abgeschnitten), Byte 10 das Ziel laut Zellspannung; das BMS führt die Anzeige danach
    schrittweise nach (an einer HVS nachgerechnet). Code 8 (grob) wird gleich beschriftet, dort ist das nicht nachgemessen.
    Code 10 („stop“) nennt, was danach noch offen war. Code 16 setzt an den Enden wirklich auf 1 bzw. 100 % – dort bleibt der Pfeil."""
    if code == 16:
        return f"SOC {soc} → {ziel} %"
    return f"angezeigt {soc} % · Ziel {ziel} %" + (" (Rest)" if code == 10 else "")


def decode(code, b):
    """Felder aus den 23 Datenbytes – nur was geprüft ist, sonst leer."""
    out = {}
    if len(b) < 23:
        return out
    if code in SNAPSHOT:
        umax, umin, tmax, tmin, ubat = le16(b, 17), le16(b, 19), b[21], b[22], le16(b, 11) / 10
        # Plausibilität: sonst lieber nichts entschlüsseln
        if 2000 <= umin <= umax <= 3800 and -20 <= tmin <= tmax <= 70 and 50 <= ubat <= 1000 and b[9] <= 100:
            out.update(soc=b[9], u_bat=ubat, i_a=le16(b, 15, True) / 10, u_max_mv=umax, u_min_mv=umin, t_max=tmax, t_min=tmin)
            uout = le16(b, 13) / 10
            out["u_out"] = uout if uout >= 50 else None
            if code in CALIBRATION:
                out["soc_target"] = b[10]
                out["info"] = cal_info(code, b[9], b[10])
            elif b[10] <= 100:
                out["soh"] = b[10]
    elif code in NUMBERS:
        ubat = le16(b, 11) / 10
        if b[9] <= 100 and 50 <= ubat <= 1000:  # Plausibilität wie oben
            uout = le16(b, 13) / 10
            out.update(soc=b[9], u_bat=ubat, u_out=uout if uout >= 50 else None)
            if b[10] <= 100:
                out["soh"] = b[10]
            parts = warnings(b)
            if all(b[17:21]):  # Nummern ab 1; 0 = keine Angabe
                parts.append(f"Umax #{b[17]} · Umin #{b[18]} · Tmax #{b[19]} · Tmin #{b[20]}")
            if parts:
                out["info"] = " · ".join(parts)
    elif code == 111 and b[0] <= 99 and 1 <= b[1] <= 12 and 1 <= b[2] <= 31 and b[3] <= 23 and b[4] <= 59 and b[5] <= 59:
        out["info"] = f"Uhr gestellt auf 20{b[0]:02d}-{b[1]:02d}-{b[2]:02d} {b[3]:02d}:{b[4]:02d}:{b[5]:02d}"
    return out


# ---------- gestellte Akku-Uhr ----------
# Eintrag 111 „DateTime Calibration“: Der Zeitstempel ist noch die alte Uhr, der Inhalt die neue Zeit. Die meisten sind der
# tägliche Abgleich im Akku (an einer Anlage jeden Tag ~13 s) und kein Sprung. Als gestellt gilt die Uhr erst ab einer Minute;
# mehr als ein Tag (die Uhr stand auf dem Jahr 2000) wird nicht umgerechnet.
UHR_AB, UHR_BIS = 60, 86400


def _zeit(ts):
    return datetime.strptime(ts, "%Y-%m-%d %H:%M:%S")


def uhr_sprung(ts, code, b):
    """Um wie viele Sekunden dieser Eintrag die Akku-Uhr zurückgestellt hat (alte − neue Uhr; < 0 = vorgestellt), sonst 0."""
    if code != 111 or len(b) < 6 or b[0] > 99:
        return 0
    try:
        j = int((_zeit(ts) - datetime(2000 + b[0], *b[1:6])).total_seconds())
    except ValueError:
        return 0
    return j if UHR_AB <= abs(j) <= UHR_BIS else 0


class Uhr:
    """Versatz der Akku-Uhr je Eintrag. Gelesen wird von neu nach alt: Ab dem Eintrag, der die Uhr gestellt hat, gilt für ihn und
    alle älteren der gemessene Versatz plus der Sprung. Entschieden wird nach der Reihenfolge im Log, nicht nach der Uhrzeit –
    nach dem Zurückstellen kommen dieselben Uhrzeiten ein zweites Mal.
    Gerechnet wird nur mit einem belegten Sprung: Der nächstjüngere Eintrag (beim neuesten: die Uhr jetzt) trägt eine frühere Zeit
    als der Sprung selbst, oder der Sprung führt zum Versatz, den der Lauf davor gemessen hat (alt). Ein Akku, der in 111 etwas anderes
    einträgt als seine Uhr (z. B. Ortszeit), verschiebt so nichts."""

    def __init__(self, offset, jetzt, alt=None):
        self.alt, self.neu_gemessen, self.gesagt = alt, False, False
        self.offset, self.jetzt = offset, jetzt.replace(tzinfo=None)  # jetzt = Akku-Uhr
        self.vorn()

    def messung(self, offset, jetzt):
        """Frische Messung, sobald ein Sprung im Log steht (nur einmal je Lauf)."""
        if self.juenger == self.jetzt:
            self.juenger = jetzt.replace(tzinfo=None)
        self.offset, self.jetzt, self.neu_gemessen = offset, jetzt.replace(tzinfo=None), True

    def vorn(self):
        """Der Lesezeiger steht wieder bei den neuesten Einträgen (oder eine neue Einheit beginnt)."""
        self.sprung, self.juenger, self.gesehen, self.neueste = 0, self.jetzt, set(), None

    def _belegt(self, ts, j):
        t, ziel = _zeit(ts), self.offset + self.sprung
        if j > 0 and t - timedelta(seconds=j + UHR_AB) <= self.juenger < t:
            return True
        if self.alt is None:  # nie gemessen (erstes Füllen): vorgestellt, und gleich danach geht es mit der neuen Uhr weiter
            return j < 0 and -UHR_AB <= (self.juenger - t).total_seconds() + j <= 600
        return abs(ziel + j - self.alt) <= 2 * UHR_AB and 2 * abs(ziel + j - self.alt) < abs(ziel - self.alt)

    def _seite(self, entries):
        out = []
        for ts, code, b in entries:
            j, k = uhr_sprung(ts, code, b), (ts, bytes(b))
            if j and k not in self.gesehen and self._belegt(ts, j):  # eine doppelt gelesene Seite zählt den Sprung nur einmal
                self.gesehen.add(k)
                self.sprung += j
            out.append(self.offset + self.sprung)
            self.juenger = _zeit(ts)
        return out

    def seite(self, entries):
        """Versatz (Akku − echt, s) je Eintrag der nächsten Seite."""
        if not entries:
            return []
        out = self._seite(entries)
        neu = _zeit(entries[0][0]) - timedelta(seconds=out[0])
        if self.neueste and neu > self.neueste and (self.sprung or out[0] != self.offset):  # von selbst wieder vorn
            self.vorn()
            out = self._seite(entries)
            neu = _zeit(entries[0][0]) - timedelta(seconds=out[0])
        self.neueste = neu
        return out


def read_export(path):
    """Zeilen (ts_utc, code, event, raw, bytes) aus einem bmslog.xls-Export (Text mit Tabulatoren)."""
    with open(path, "rb") as fh:
        head = fh.read(8)
    if head.startswith(b"\xd0\xcf\x11\xe0") or head.startswith(b"PK"):
        raise SystemExit(f"{path}: echte Excel-Datei – bitte in Excel/LibreOffice als „Text (Tabulator-getrennt)“ speichern")
    rows, bad = [], 0
    for ln in open(path, encoding="latin-1"):
        f = ln.rstrip("\r\n").split("\t")
        if len(f) < 4 or not f[0][:4].isdigit():
            continue
        try:
            ts = datetime.strptime(f[0].strip(), "%Y-%m-%d %H:%M:%S")
            code = int(f[1])
            b = [int(x, 16) for x in f[3].split()]
        except ValueError:
            bad += 1
            continue
        if len(b) != 23:  # übersetzter Export oder abgeschnittene Zeile (leere Spalte = 0 Bytes, kein ValueError)
            bad += 1
            continue
        raw = " ".join(f"{x:02X}" for x in b)
        rows.append((ts.strftime("%Y-%m-%d %H:%M:%S"), code, f[2].strip(), raw, b))
    if bad and not rows:
        raise SystemExit(f"{path}: keine Zeile mit den 23 Datenbytes – das ist wohl die übersetzte Datei aus Be Connect („Historical Info“). "
                         "Bitte die rohe nehmen („Historical Data“). Nichts gespeichert.")
    return rows, bad


def store(db, tz, ts, code, event, raw, b, source, now, unit=None, offset=None):
    """Einen Eintrag speichern (falls neu); gibt 1 für neu, 0 für schon vorhanden zurück.
    ts = Zeit wie im Log (Akku-Uhr); offset = gemessener Versatz der Akku-Uhr in s (Akku − echt) oder None."""
    d = decode(code, b) if unit != 0 else {}  # BMU-Einträge: Aufbau nicht geprüft → nur Rohdaten
    t = datetime.strptime(ts, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc) - timedelta(seconds=offset or 0)
    cur = db.execute(
        """INSERT OR IGNORE INTO events (ts_bms, ts_utc, ts_local, clock_offset_s, code, event, raw, soc, soc_target, soh,
           u_bat, u_out, i_a, u_max_mv, u_min_mv, t_max, t_min, info, unit, source, imported_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (ts, t.strftime("%Y-%m-%d %H:%M:%S"), t.astimezone(tz).strftime("%Y-%m-%d %H:%M:%S"), offset, code, event, raw,
         d.get("soc"), d.get("soc_target"), d.get("soh"), d.get("u_bat"), d.get("u_out"), d.get("i_a"), d.get("u_max_mv"),
         d.get("u_min_mv"), d.get("t_max"), d.get("t_min"), d.get("info"), unit, source, now))
    return cur.rowcount


def bekannt(db, ts, code, raw, unit):
    """Steht dieser Eintrag schon für diesen Turm in der Datenbank (oder ohne Turm, aus einem Export)? Zwei Türme können denselben
    Eintrag haben (gleiche Zeit, gleicher Code, gleiche Daten). Gespeichert wird er einmal, beim zuerst gelesenen Turm. Für den
    anderen heißt „schon vorhanden“ deshalb nicht, dass ab hier alles gelesen ist."""
    return db.execute("SELECT 1 FROM events WHERE ts_bms = ? AND code = ? AND raw = ? AND (unit = ? OR unit IS NULL)",
                      (ts, code, raw, unit)).fetchone() is not None


def cmd_import(args, db, tz):
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    total_new = 0
    for path, (rows, bad) in [(p, read_export(p)) for p in args.files]:  # erst alle lesen: Taugt eine Datei nicht, wird nichts gespeichert
        new = sum(store(db, tz, ts, code, event, raw, b, "export:" + os.path.basename(path), now) for ts, code, event, raw, b in rows)
        db.commit()
        total_new += new
        _say(f"{path}: {len(rows)} Zeilen gelesen, {new} neu, {len(rows) - new} schon vorhanden" + (f", {bad} unlesbar" if bad else ""))
    return total_new


# ---------- direkt aus dem Akku (Modbus-RTU-Rahmen über TCP, Gerät 1) ----------
def crc16(data):
    crc = 0xFFFF
    for x in data:
        crc ^= x
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return bytes((crc & 0xFF, crc >> 8))


class Bmu:
    def __init__(self, host, port, timeout=5.0):
        self.s = socket.create_connection((host, port), timeout=timeout)
        self.s.settimeout(timeout)

    def close(self):
        try:
            self.s.close()
        except OSError:
            pass

    def _xfer(self, pdu, expect):
        frame = bytes([1]) + pdu
        self.s.sendall(frame + crc16(frame))
        buf = b""
        while len(buf) < expect:
            chunk = self.s.recv(expect - len(buf))
            if not chunk:
                raise OSError("Verbindung vom Akku beendet")
            buf += chunk
            if len(buf) >= 2 and buf[1] & 0x80:  # Modbus-Fehlerantwort (5 Byte)
                buf += self.s.recv(5 - len(buf)) if len(buf) < 5 else b""
                raise OSError(f"Modbus-Fehler {buf[2] if len(buf) > 2 else '?'} auf {pdu[:3].hex()}")
        if crc16(buf[:-2]) != buf[-2:]:
            raise OSError("Prüfsumme der Antwort falsch")
        return buf

    def read(self, addr, count):
        r = self._xfer(bytes([3, addr >> 8, addr & 0xFF, count >> 8, count & 0xFF]), 5 + 2 * count)
        return [(r[3 + 2 * k] << 8) | r[4 + 2 * k] for k in range(count)]

    def write(self, addr, values):
        body = b"".join(bytes([v >> 8, v & 0xFF]) for v in values)
        self._xfer(bytes([16, addr >> 8, addr & 0xFF, 0, len(values), 2 * len(values)]) + body, 8)

    def clock(self):
        """Uhr des Akkus (Register 0x0063–0x0065: Jahr-2000/Monat, Tag/Stunde, Minute/Sekunde) als UTC-datetime."""
        r = self.read(0x0063, 3)
        return datetime(2000 + (r[0] >> 8), r[0] & 0xFF, r[1] >> 8, r[1] & 0xFF, r[2] >> 8, r[2] & 0xFF, tzinfo=timezone.utc)

    def log_page(self, unit):
        """Nächste 20 Plätze einer Einheit (0 = BMU, 1–3 = Turm).
        Rückgabe (einträge, ende, leer): einträge = Liste (ts, code, datenbytes); ende = Endmarke (Nullen) gesehen;
        leer = Plätze ohne gültiges Datum (z. B. FF = gelöschter Bereich) – die werden übersprungen, sind aber kein Ende."""
        self.write(0x05A0, [unit, 0x8100])
        t0 = time.time()
        _sleep(0.2)
        while self.read(0x05A1, 1)[0] != 0x8801:
            if time.time() - t0 > 6:
                raise OSError("Akku hat das Log nicht bereitgestellt (0x05A1 ≠ 0x8801)")
            _sleep(0.2)
        regs = []
        for _ in range(5):
            regs += self.read(0x05A8, 65)[1:]  # erstes Wort = Länge (128)
        raw = b"".join(bytes([r >> 8, r & 0xFF]) for r in regs)
        out, ende, leer = [], False, 0
        for k in range(20):
            e = raw[k * 30:(k + 1) * 30]
            code, yy, mo, dd, hh, mi, ss = e[:7]
            if code == 0 and yy == 0 and mo == 0 and dd == 0:
                ende = True  # Endmarke
                break
            try:
                ts = datetime(2000 + yy, mo, dd, hh, mi, ss)
            except ValueError:
                leer += 1  # kein gültiges Datum (z. B. gelöschter Speicherbereich)
                continue
            out.append((ts.strftime("%Y-%m-%d %H:%M:%S"), code, list(e[7:])))
        return out, ende, leer


def cmd_read(args, db, tz):
    """Ereignislog direkt aus dem Akku. Das BMU merkt sich, wo zuletzt gelesen wurde, und blättert bei jeder Anfrage
    20 Einträge weiter in die Vergangenheit; erst am Ende des Logs oder nach längerer Pause (beobachtet: ~1,5 h ohne
    Anfrage) geht es wieder bei den neuesten los. Beginnt die erste Seite vorn (neuer als alles Gespeicherte), wird nur
    so weit geblättert, bis Bekanntes kommt – meist 1–3 Seiten. Beginnt sie mitten im Log (nichts Neues), hört der Lauf
    sofort auf; beim nächsten Lauf nach einer Pause beginnt das BMU wieder vorn. Mit leerer Datenbank wird bis über
    das Ende hinaus geblättert (Erstbefüllung, --pages entsprechend groß)."""
    units = [int(u) for u in str(args.units).split(",") if u.strip() != ""]
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    state = {"bmu": None}

    def conn():
        if state["bmu"]:
            state["bmu"].close()
        for _ in range(10):  # BMU besetzt (byd_hvs fragt gerade ab)? kurz warten, neu versuchen
            try:
                state["bmu"] = Bmu(args.host, args.port)
                return state["bmu"]
            except OSError as e:
                _say(f"Verbindung zu {args.host}:{args.port} nicht möglich ({e}) – neuer Versuch in 6 s", flush=True)
                _sleep(6)
        raise SystemExit("Akku nicht erreichbar")

    def retry(fn):
        for attempt in range(6):
            try:
                return fn(state["bmu"])
            except (OSError, socket.timeout, ValueError) as e:
                if attempt == 5:
                    raise SystemExit(f"Lesen fehlgeschlagen ({e})")
                # Das BMU wirft bei einer neuen Verbindung die ältere raus. Meist ist das byd_hvs, das gerade abfragt:
                # ihm den Vortritt lassen und erst nach seiner Abfrage neu verbinden (sonst bricht man seine ab).
                _say(f"  Unterbrechung ({e}) – byd_hvs den Vortritt lassen, in {args.yield_s} s neu verbinden", flush=True)
                _sleep(args.yield_s)
                conn()

    conn()
    total = 0
    try:
        # Versatz der Akku-Uhr messen; notfalls den letzten (höchstens 7 Tage alten) Messwert nehmen – nie unkorrigiert speichern
        row = db.execute("SELECT (SELECT value FROM meta WHERE key='clock_offset_s'), (SELECT value FROM meta WHERE key='clock_checked_utc')").fetchone()
        alt = None  # Versatz laut letztem Lauf (höchstens 7 Tage alt)
        if row[0] and row[1] and datetime.now(timezone.utc) - datetime.strptime(row[1], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc) <= timedelta(days=7):
            alt = int(row[0])

        def messen():
            o = retry(lambda b: round((b.clock() - datetime.now(timezone.utc)).total_seconds()))
            db.execute("INSERT OR REPLACE INTO meta VALUES ('clock_offset_s', ?)", (str(o),))
            db.execute("INSERT OR REPLACE INTO meta VALUES ('clock_checked_utc', ?)", (now,))
            db.commit()
            return o, datetime.now(timezone.utc) + timedelta(seconds=o)

        bmu_now, uhr = None, None
        try:
            offset, bmu_now = messen()
            uhr = Uhr(offset, bmu_now, alt)
        except SystemExit:
            if alt is None:
                raise SystemExit("Uhr des Akkus nicht lesbar und kein aktueller Messwert – abgebrochen")
            offset = alt  # ohne Messung bleibt offen, ob die Uhr inzwischen gestellt wurde: keinen Sprung herausrechnen
            bmu_now = datetime.now(timezone.utc) + timedelta(seconds=offset)
            _say(f"Uhr des Akkus nicht lesbar – nehme den letzten Messwert vom {row[1]} UTC")
        # Versatz nur auf frische Einträge anwenden (wie lange die Uhr früher schon falsch ging, ist unbekannt)
        frisch_ab = bmu_now.replace(tzinfo=None) - timedelta(days=args.fresh_days)
        sign = "+" if offset >= 0 else "−"
        _say(f"Uhr des Akkus: {sign}{abs(offset) // 60} min {abs(offset) % 60} s gegenüber der echten Zeit"
              + (f" – Einträge der letzten {args.fresh_days:g} Tage werden korrigiert" if abs(offset) > 5 else ""), flush=True)
        for unit in units:
            label = "BMU" if unit == 0 else f"Turm {unit}"
            names = BMU_NAMES if unit == 0 else BMS_NAMES
            wrapped, prev_newest, unit_new, ends = False, None, 0, 0
            if uhr:
                uhr.vorn()
            # ohne Einträge aus der Zukunft (die Uhr ging einmal vor): Sonst sähe jede erste Seite alt aus, und der Lauf läse bis zum Ende
            db_newest = db.execute("SELECT MAX(ts_bms) FROM events WHERE (unit = ? OR unit IS NULL) AND ts_bms <= ?",
                                   (unit, (bmu_now + timedelta(minutes=5)).strftime("%Y-%m-%d %H:%M:%S"))).fetchone()[0]
            # Ein abgebrochener Lauf lässt eine Lücke unter dem, was er schon gespeichert hat. Die Marke (bis wohin er lesen wollte) bleibt
            # dann stehen, und der nächste Lauf liest über das Bekannte hinweg bis dorthin. Nach einem ganzen Lauf ist sie wieder weg.
            marke = f"offen_{unit}"
            offen = db.execute("SELECT value FROM meta WHERE key = ?", (marke,)).fetchone()
            if offen:
                db_newest = offen[0] or None
            elif not args.dry_run:
                db.execute("INSERT INTO meta VALUES (?, ?)", (marke, db_newest or ""))
                db.commit()
            luecke = offen is not None
            for page in range(args.pages):
                if args.burst and page and page % args.burst == 0:
                    # Verbindung freigeben: solange sie besteht, kommt byd_hvs nicht an den Akku
                    state["bmu"].close()
                    state["bmu"] = None
                    _sleep(args.pause_s)
                    conn()
                entries, ende, leer = retry(lambda b: b.log_page(unit))
                if uhr and not uhr.neu_gemessen and any(uhr_sprung(*e) for e in entries):
                    # Uhr gestellt, vielleicht gerade eben während dieses Laufs: einmal frisch messen
                    try:
                        offset, bmu_now = messen()
                        uhr.messung(offset, bmu_now)
                    except SystemExit:
                        uhr = None
                vers = uhr.seite(entries) if uhr else [offset] * len(entries)
                if uhr and uhr.sprung and not uhr.gesagt:
                    uhr.gesagt = True
                    _say(f"{label}: Uhr des Akkus wurde um {abs(uhr.sprung) // 60} min {abs(uhr.sprung) % 60} s "
                          f"{'zurück' if uhr.sprung > 0 else 'vor'}gestellt – die Einträge davor werden mit dem alten Versatz gerechnet", flush=True)
                new = fremd = 0  # fremd: derselbe Eintrag steht schon bei einem anderen Turm
                for (ts, code, b), v in zip(entries, vers):
                    raw = " ".join(f"{x:02X}" for x in b)
                    name = names.get(code, f"Code {code}")
                    if args.dry_run:
                        d = decode(code, b) if unit != 0 else {}
                        _say(f"  {label}  {ts} (Akku-Uhr)  {code:>3} {name:30s} {d.get('info') or ''} {raw}")
                        continue
                    neu = store(db, tz, ts, code, name, raw, b, f"akku:{'bmu' if unit == 0 else 'bms' + str(unit)}", now, unit,
                                v if _zeit(ts) - timedelta(seconds=v - offset) >= frisch_ab else None)
                    new += neu
                    if not neu and not bekannt(db, ts, code, raw, unit):
                        fremd += 1
                db.commit()
                unit_new += new
                newest = entries[0][0] if entries else None
                jumped = bool(prev_newest and newest and newest > prev_newest)  # an den Anfang (neueste) gesprungen
                if jumped:
                    wrapped = True
                front = page == 0 and bool(db_newest and newest and newest > db_newest)  # erste Seite beginnt vorn
                if front:
                    wrapped = True
                if args.verbose or new or ende or leer or jumped:
                    _say(f"{label}, Seite {page + 1}: {len(entries)} Einträge" + ("" if args.dry_run else f", {new} neu")
                          + (f" ({entries[-1][0]} … {entries[0][0]} Akku-Uhr)" if entries else "")
                          + (f", {leer} leere Plätze" if leer else "") + (" – Ende des Logs" if ende else "")
                          + (" – wieder vorn" if jumped else ""), flush=True)
                if ende:
                    ends += 1
                    luecke = False
                    if wrapped or ends >= 2 or args.end_wait <= 0:
                        _say(f"{label}: Ende des Logs erreicht", flush=True)
                        break
                    # Das BMU beginnt erst nach ~1–2 min Ruhe wieder bei den neuesten Einträgen: warten, dann vorn lesen
                    _say(f"{label}: Ende des Logs – {args.end_wait} s warten, dann die neuesten Einträge", flush=True)
                    state["bmu"].close()
                    state["bmu"] = None
                    _sleep(args.end_wait)
                    conn()
                    wrapped = True
                    if uhr:
                        uhr.vorn()
                elif wrapped and entries and not args.dry_run and new + fremd < len(entries) and newest != prev_newest \
                        and (not luecke or entries[-1][0] <= (db_newest or "")):
                    break  # vorn bis zu Bekanntem gelesen → fertig (eine wiederholte Seite zählt nicht)
                elif page == 0 and db_newest and entries and new == 0 and not args.dry_run and not front and not luecke:
                    _say(f"{label}: nichts Neues – entweder gibt es keine neuen Einträge, oder der Lesezeiger des Akkus steht "
                          "mitten im Log (nach einer Pause beginnt er wieder vorn)", flush=True)
                    break
                prev_newest = None if ende else (newest or prev_newest)
                if ende:
                    ends = 0 if wrapped else ends
            else:
                _say(f"{label}: nach {args.pages} Seiten (höchstens {args.pages * 20} Einträge) aufgehört. Der nächste Lauf liest nur Neueres; "
                      "Älteres holt das Skript mit mehr Seiten (ganzer Verlauf: --pages 5000)")
            if not args.dry_run:
                db.execute("DELETE FROM meta WHERE key = ?", (marke,))
                db.commit()
            total += unit_new
            _say(f"{label}: {unit_new} neue Einträge", flush=True)
    finally:
        if state["bmu"]:
            state["bmu"].close()
    return total


def soc_ends(db):
    """Sprünge des Ladestands an den Enden („Start end SOC calibration“, Code 16), zusammengefasst je Ladung/Entladung:
    oben setzt das BMS auf 100 %, sobald die höchste Zelle ≈ 3,65 V erreicht, unten auf 1 %, sobald die tiefste Zelle
    ≈ 2,85 V erreicht. Liste (älteste zuerst) [ts_local, "o"|"u", soc vorher, ziel, Zellspannung mV]; ein großer Sprung
    heißt: das BMS lag mit seinem Ladestand so viele Punkte daneben."""
    rows = db.execute("SELECT ts_local, ts_utc, soc, soc_target, u_max_mv, u_min_mv FROM events WHERE code = 16 "
                      "AND soc IS NOT NULL AND soc_target IS NOT NULL AND (soc_target >= 96 OR soc_target <= 5) "
                      "ORDER BY ts_utc").fetchall()
    out, last = [], None
    for ts, utc, soc, ziel, umax, umin in rows:
        kind = "o" if ziel >= 96 else "u"
        t = datetime.strptime(utc, "%Y-%m-%d %H:%M:%S")
        if last and last[0] == kind and (t - last[1]).total_seconds() <= 3600:  # gleiche Ladung bzw. Entladung
            e = out[-1]
            vals = [v for v in (e[4], umax if kind == "o" else umin) if v]
            if kind == "o":
                e[2], e[3], e[4] = min(e[2], soc), max(e[3], ziel), max(vals) if vals else None
            else:
                e[2], e[3], e[4] = max(e[2], soc), min(e[3], ziel), min(vals) if vals else None
        else:
            out.append([ts, kind, soc, ziel, umax if kind == "o" else umin])
        last = (kind, t)
    return out


def summary(db, tz):
    one = lambda q, *p: db.execute(q, p).fetchone()  # noqa: E731
    n, t0, t1 = one("SELECT COUNT(*), MIN(ts_local), MAX(ts_local) FROM events")
    cal = db.execute("SELECT ts_local, soc, soc_target, u_min_mv, i_a, ts_utc FROM events WHERE code = 9 ORDER BY ts_utc DESC LIMIT 5").fetchall()
    now_utc = datetime.now(timezone.utc)
    since = lambda d: (now_utc - timedelta(days=d)).strftime("%Y-%m-%d %H:%M:%S")  # noqa: E731
    faults = db.execute("SELECT ts_local, event FROM events WHERE " + " OR ".join("lower(event) LIKE ?" for _ in FAULT_WORDS)
                        + " ORDER BY ts_utc DESC LIMIT 1", [f"%{w}%" for w in FAULT_WORDS]).fetchone()
    return {
        "anzahl": n, "von": t0, "bis": t1,
        "letzte_kalibrierung": cal[0][0] if cal else None,
        # für einen Sensor mit device_class timestamp
        "letzte_kalibrierung_iso": datetime.strptime(cal[0][5], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc).isoformat() if cal else None,
        "letzte_kalibrierung_soc": f"{cal[0][1]} → {cal[0][2]} %" if cal else None,
        "letzte_kalibrierung_umin_mv": cal[0][3] if cal else None,
        "kalibrierungen": [dict(zip(("zeit", "soc", "ziel", "umin_mv", "strom_a"), c[:5])) for c in cal],
        "kalibrierungen_30_tage": one("SELECT COUNT(*) FROM events WHERE code = 9 AND ts_utc >= ?", since(30))[0],
        "ereignisse_24h": one("SELECT COUNT(*) FROM events WHERE ts_utc >= ?", since(1))[0],
        "letzter_fehler": f"{faults[0]} {faults[1]}" if faults else None,
        **_jumps(soc_ends(db)),
        "akku_uhr_versatz_s": int(off[0]) if (off := one("SELECT value FROM meta WHERE key = 'clock_offset_s'")) else None,
        "letzter_lauf": lauf[0] if (lauf := one("SELECT value FROM meta WHERE key = 'letzter_lauf'")) else None,
        "zeitzone": str(tz),
    }


def _jumps(ends):
    """Letzter Sprung unten/oben (Punkte, zum Sensor) und Ø der letzten fünf unten."""
    def last(kind, mv):
        e = next((x for x in reversed(ends) if x[1] == kind), None)
        if not e:
            return None
        return {"zeit": e[0], "soc": e[2], "ziel": e[3], "punkte": (e[2] - e[3]) if kind == "u" else (e[3] - e[2]), mv: e[4]}
    low = [x[2] - x[3] for x in ends if x[1] == "u"][-5:]
    return {"sprung_unten": last("u", "umin_mv"), "sprung_oben": last("o", "umax_mv"),
            "sprung_unten_mittel_5": round(sum(low) / len(low), 1) if low else None}


# Kategorien für das Fenster „BMS-Log“ (die Karte filtert danach): Codes, die aus dem ganzen Log mitgehen
EXPORT_ALWAYS = {0, 1, 8, 9, 20, 101, 102, 103, 105, 106, 112, 113, 114, 115, 116, 117}
EXPORT_FIELDS = ["t", "code", "event", "unit", "soc", "ziel", "soh", "u_bat", "i_a", "u_max_mv", "u_min_mv", "t_max", "t_min", "info",
                 "raw", "versatz_s"]


def default_export():
    return "/config/byd_hvs_logger/bmslog/ereignisse.json" if os.path.isdir("/config/.storage") else os.path.abspath("ereignisse.json")


def export_json(db, tz, out, days=90):
    """Ereignisliste (neueste zuerst) als kompaktes JSON: Felder einmal, dann je Ereignis eine Zeile."""
    since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
    faults = " OR ".join("lower(event) LIKE ?" for _ in FAULT_WORDS)
    rows = db.execute(
        "SELECT ts_local, code, event, unit, soc, soc_target, soh, u_bat, i_a, u_max_mv, u_min_mv, t_max, t_min, info, raw, clock_offset_s "
        f"FROM events WHERE ts_utc >= ? OR code IN ({','.join('?' * len(EXPORT_ALWAYS))}) OR {faults} ORDER BY ts_utc DESC, id DESC",
        [since, *sorted(EXPORT_ALWAYS), *[f"%{w}%" for w in FAULT_WORDS]]).fetchall()
    data = {"version": 1, "erzeugt": datetime.now(tz).isoformat(timespec="seconds"), "tage": days,
            "zusammenfassung": summary(db, tz), "felder": EXPORT_FIELDS,
            "enden": soc_ends(db),  # alle Sprünge an den Enden (ganzes Log) – für „Verlauf & Bericht“ der Karte
            "ereignisse": [[*r[:14], (r[14] or "").replace(" ", ""), r[15]] for r in rows]}  # raw ohne Leerzeichen
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    tmp = out + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, out)  # nie eine halb geschriebene Datei ausliefern
    return len(rows)


def cmd_info(db, tz):
    s = summary(db, tz)
    _say(f"{s['anzahl']} Ereignisse von {s['von']} bis {s['bis']} (Ortszeit {s['zeitzone']})")
    for code, event, cnt, last in db.execute("SELECT code, event, COUNT(*), MAX(ts_local) FROM events GROUP BY code, event ORDER BY COUNT(*) DESC"):
        _say(f"  {code:>4}  {NAMES_DE.get(event, event):36s} {cnt:6d}   zuletzt {last}")
    _say("Letzte SOC-Feinkalibrierungen:")
    for c in s["kalibrierungen"]:
        _say(f"  {c['zeit']}  {cal_info(9, c['soc'], c['ziel'])}  tiefste Zelle {c['umin_mv']} mV  Strom {c['strom_a']} A")
    if s["letzter_fehler"]:
        _say("Letzter Fehler:", s["letzter_fehler"])


def main():
    ap = argparse.ArgumentParser(description="BYD-BMS-Ereignislog in SQLite (Export einlesen oder direkt aus dem Akku, auswerten)")
    ap.add_argument("cmd", choices=["import", "read", "info", "ha", "export"])
    ap.add_argument("files", nargs="*", help="bmslog.xls-Export(e) für import")
    ap.add_argument("--db", default=default_db())
    ap.add_argument("--tz", default=None)
    ap.add_argument("--host", help="Adresse des Akkus (BMU) für read")
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--units", default="1", help="read: Einheiten, z. B. 1 oder 1,2,3 (0 = BMU)")
    ap.add_argument("--pages", type=int, default=600, help="read: höchstens so viele Seiten à 20 Einträge je Einheit")
    ap.add_argument("--verbose", action="store_true", help="read: jede Seite melden")
    ap.add_argument("--fresh-days", type=float, default=7, help="read: Uhr-Versatz nur auf Einträge so vieler Tage anwenden")
    ap.add_argument("--yield-s", type=int, default=30, help="read: nach einer Unterbrechung so lange warten")
    ap.add_argument("--burst", type=int, default=10, help="read: nach so vielen Seiten die Verbindung freigeben (0 = nie)")
    ap.add_argument("--pause-s", type=int, default=90, help="read: so lange freigeben, damit byd_hvs abfragen kann")
    ap.add_argument("--end-wait", type=int, default=150, help="read: am Log-Ende so lange warten, dann die neuesten Einträge lesen (0 = nicht)")
    ap.add_argument("--dry-run", action="store_true", help="read: nur anzeigen, nichts speichern")
    ap.add_argument("--out", default=None, help="export: Zieldatei (Standard /config/byd_hvs_logger/bmslog/ereignisse.json)")
    ap.add_argument("--days", type=int, default=90, help="export: alle Ereignisse so vieler Tage (Rest nur Wichtiges)")
    ap.add_argument("--json-out", default=None, help="import/read/ha: danach zusätzlich die Ereignisliste hierhin schreiben")
    args = ap.parse_args()
    tzname = args.tz or ha_timezone() or "Europe/Berlin"
    if ZoneInfo is None:
        raise SystemExit("Python 3.9 oder neuer nötig (zoneinfo)")
    try:
        tz = ZoneInfo(tzname)
    except Exception:  # falscher Name, oder der Rechner hat keine Zeitzonendaten
        raise SystemExit(f"Zeitzone {tzname} unbekannt (unter Windows: pip install tzdata)") from None
    db = connect(args.db)
    if args.cmd == "import":
        if not args.files:
            raise SystemExit("import: mindestens eine Datei angeben")
        cmd_import(args, db, tz)
    elif args.cmd == "read":
        if not args.host:
            raise SystemExit("read: --host angeben (Adresse des Akkus, wie in byd_hvs)")
        lock = args.db + ".lock"
        try:  # läuft schon ein Lauf (z. B. der vom Vortag)? dann nichts tun
            pid = int(open(lock).read().strip() or 0)
            if pid and pid != os.getpid():
                os.kill(pid, 0)
                _say(f"Es läuft schon ein Lesevorgang (PID {pid}) – nichts zu tun")
                return
        except (OSError, ValueError):
            pass
        with open(lock, "w") as fh:
            fh.write(str(os.getpid()))
        t0 = datetime.now(timezone.utc)
        stamp = lambda: t0.astimezone(tz).strftime("%Y-%m-%d %H:%M")  # noqa: E731
        try:
            n = cmd_read(args, db, tz)
            result = f"{stamp()} ok, {n} neu, {round((datetime.now(timezone.utc) - t0).total_seconds())} s"
        except SystemExit as e:
            result = f"{stamp()} Fehler: {e}"
            raise
        finally:
            if not args.dry_run:
                db.execute("INSERT OR REPLACE INTO meta VALUES ('letzter_lauf', ?)", (result if 'result' in locals() else f"{stamp()} abgebrochen",))
                db.commit()
            try:
                os.remove(lock)
            except OSError:
                pass
    elif args.cmd == "info":
        cmd_info(db, tz)
    elif args.cmd == "export":
        out = args.out or default_export()
        _say(f"{export_json(db, tz, out, args.days)} Ereignisse → {out}")
    else:  # ha: eine Zeile JSON für command_line-Sensor (Zustand = letzte Kalibrierung, Rest als Attribute)
        s = summary(db, tz)
        s["kalibrierungen"] = s["kalibrierungen"][:3]
        json.dump(s, sys.stdout, ensure_ascii=False)
        _say()
    # Ereignisliste für das Fenster „BMS-Log“ mitschreiben (Fehler dabei dürfen den Sensor nicht stören)
    if args.json_out and args.cmd in ("import", "read", "ha") and not args.dry_run:
        try:
            n = export_json(db, tz, args.json_out, args.days)
            if args.cmd != "ha":
                _say(f"{n} Ereignisse → {args.json_out}")
        except (OSError, sqlite3.Error) as e:  # z. B. Datenbank gerade vom Lesen gesperrt – beim nächsten Mal
            _say(f"Ereignisliste nicht geschrieben: {e}", file=sys.stderr)


if __name__ == "__main__":
    main()
