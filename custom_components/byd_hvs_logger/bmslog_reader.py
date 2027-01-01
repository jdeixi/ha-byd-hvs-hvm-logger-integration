"""BMS-Ereignislog in der Integration lesen – blockierend (Socket, SQLite, Wartezeiten), darum nur im Executor aufrufen.

Jede Funktion hier kehrt mit einem Ergebnis zurück und lässt nie eine Ausnahme heraus: Die Lese-Logik
(bmslog_core, erzeugt aus dem Paket-Skript) meldet Fehler mit SystemExit – das würde sonst im Home-Assistant-Task
ankommen. SQLite-Verbindungen sind an ihren Thread gebunden: Öffnen, Lesen, Auswerten und Export laufen deshalb in
einem Aufruf.
"""

from __future__ import annotations

from datetime import datetime, timezone
import logging
import os
import threading
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from . import bmslog_core as core

_LOGGER = logging.getLogger(__name__)

# eine Sperre für den ganzen Prozess – auch wenn die Integration neu geladen wird, während ein Lauf noch läuft
_RUN = threading.Lock()


def busy() -> bool:
    return _RUN.locked()


def clear_own_lock(db_path: str) -> None:
    """Sperrdatei entfernen, wenn sie die eigene PID trägt und gerade nichts liest (Rest eines abgebrochenen Laufs)."""
    if _RUN.locked():
        return
    try:
        with open(db_path + ".lock", encoding="utf-8") as fh:
            pid = int(fh.read().strip() or 0)
    except (OSError, ValueError):
        return
    if pid == os.getpid():
        _remove(db_path + ".lock")


# Einstellungen wie im Paket (bmslog/bmslog_paket.yaml): je Lauf höchstens 25 Seiten, Häppchen für byd_hvs
READ_DEFAULTS = {"pages": 25, "fresh_days": 7.0, "yield_s": 30, "burst": 10, "pause_s": 90, "end_wait": 150}


def foreign_lock(db_path: str) -> int | None:
    """PID eines anderen Prozesses, der gerade liest (Sperrdatei des Skripts), sonst None."""
    try:
        with open(db_path + ".lock", encoding="utf-8") as fh:
            pid = int(fh.read().strip() or 0)
    except (OSError, ValueError):
        return None
    if not pid or pid == os.getpid():
        return None
    try:
        os.kill(pid, 0)
    except OSError:
        return None  # Prozess gibt es nicht mehr – alte Sperrdatei
    return pid


def _summary(db, tz) -> dict:
    s = core.summary(db, tz)
    s["kalibrierungen"] = s["kalibrierungen"][:3]
    return s


def summary_only(db_path: str, tz_name: str) -> dict | None:
    """Zusammenfassung für den Sensor, ohne den Akku anzufragen (None, wenn es keine Datenbank gibt)."""
    if not os.path.exists(db_path):
        return None
    try:
        db = core.connect(db_path)
    except (SystemExit, core.sqlite3.Error) as err:
        _LOGGER.warning("BMS-Log-Datenbank %s nicht lesbar: %s", db_path, err)
        return None
    try:
        return _summary(db, ZoneInfo(tz_name))
    except core.sqlite3.Error as err:
        _LOGGER.warning("BMS-Log-Datenbank %s nicht auswertbar: %s", db_path, err)
        return None
    finally:
        db.close()


def read(db_path: str, json_out: str, host: str, port: int, units: list[int], tz_name: str,
         days: int = 90, stop: threading.Event | None = None, **overrides) -> dict:
    """Ein Lesevorgang wie `byd_bmslog.py read … --json-out …`. Ergebnis: ok, result, new, summary, skipped.
    stop: eigenes Abbruch-Signal dieses Laufs (ab 1.6.4). Mit dem gemeinsamen core.STOP lief ein alter Lauf nach einem Neuladen
    manchmal weiter: Der neue Eintrag setzte es zurück, bevor der alte es gesehen hatte."""
    if not _RUN.acquire(blocking=False):
        return {"ok": False, "skipped": True, "result": "übersprungen – es läuft schon ein Lesevorgang"}
    core.LAUF.stop = stop
    try:
        return _read(db_path, json_out, host, port, units, tz_name, days, overrides)
    finally:
        core.LAUF.stop = None  # der Thread gehört dem Executor und bekommt danach andere Aufträge
        _RUN.release()


def _read(db_path, json_out, host, port, units, tz_name, days, overrides) -> dict:
    t0 = datetime.now(timezone.utc)
    try:
        tz = ZoneInfo(tz_name)
    except Exception:  # noqa: BLE001 – unbekannte Zeitzone: UTC statt Abbruch
        tz = timezone.utc
    stamp = t0.astimezone(tz).strftime("%Y-%m-%d %H:%M")
    pid = foreign_lock(db_path)
    if pid:
        return {"ok": False, "skipped": True, "result": f"{stamp} übersprungen – das Skript liest gerade (PID {pid})"}
    lock = db_path + ".lock"
    try:
        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
        with open(lock, "w", encoding="utf-8") as fh:  # damit das Skript (falls noch eingerichtet) nicht gleichzeitig liest
            fh.write(str(os.getpid()))
        db = core.connect(db_path)
    except (OSError, SystemExit, core.sqlite3.Error) as err:
        _remove(lock)
        return {"ok": False, "result": f"{stamp} Fehler: {err}"}
    new, ok = 0, False
    try:
        args = SimpleNamespace(host=host, port=port, units=",".join(str(u) for u in units), verbose=False, dry_run=False,
                               **{**READ_DEFAULTS, **overrides})
        try:
            new = core.cmd_read(args, db, tz)
            ok = True
            result = f"{stamp} ok, {new} neu, {round((datetime.now(timezone.utc) - t0).total_seconds())} s"
        except SystemExit as err:  # „Akku nicht erreichbar“, „abgebrochen“ … – normaler Ausgang, kein Absturz
            result = f"{stamp} Fehler: {err}"
        except Exception as err:  # noqa: BLE001 – nie mit einer Ausnahme aus dem Thread
            _LOGGER.exception("BMS-Log lesen")
            result = f"{stamp} Fehler: {type(err).__name__}: {err}"
        try:
            db.execute("INSERT OR REPLACE INTO meta VALUES ('letzter_lauf', ?)", (result,))
            db.commit()
        except core.sqlite3.Error:
            pass
        exported = None
        try:
            exported = core.export_json(db, tz, json_out, days)
        except (OSError, core.sqlite3.Error) as err:
            _LOGGER.warning("BMS-Ereignisliste nicht geschrieben: %s", err)
        try:
            summ = _summary(db, tz)
        except core.sqlite3.Error:
            summ = None
        return {"ok": ok, "result": result, "new": new, "summary": summ, "exported": exported}
    finally:
        db.close()
        _remove(lock)


def _remove(path: str) -> None:
    try:
        os.remove(path)
    except OSError:
        pass
