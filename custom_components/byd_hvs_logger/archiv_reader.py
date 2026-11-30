"""Tagesarchiv in der Integration schreiben – blockierend (SQLite, Dateien), darum nur im Executor aufrufen.

Wie bmslog_reader: `run` kehrt immer mit einem Ergebnis zurück und lässt nie eine Ausnahme heraus – die Archiv-Logik
(archiv_core, erzeugt aus dem Paket-Skript archiv/akku_archiv.py) meldet Fehler mit SystemExit. Dazu die Zeitplan-Regel
`due`, ohne Home Assistant, damit sie sich für sich prüfen lässt.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import logging
import threading

from . import archiv_core as core

_LOGGER = logging.getLogger(__name__)

# ein Lauf zur Zeit im ganzen Prozess (archiv_core merkt sich die Zeitzone in einer Modul-Variablen);
# gegen das Skript des Paketteils schützt die Sperrdatei im Archivordner (archiv_core.take_lock)
_RUN = threading.Lock()


def busy() -> bool:
    return _RUN.locked()


def run(db_path: str, out_dir: str, tz_name: str, catchup: int) -> dict:
    """Ein Lauf wie `akku_archiv.py --catchup N`. Ergebnis: ok, skipped, result (Text), done (Tage), filled."""
    if not _RUN.acquire(blocking=False):
        return {"ok": True, "skipped": True, "result": "übersprungen – es läuft schon ein Lauf", "done": [], "filled": 0}
    try:
        r = core.run(out_dir, db_path, tzname=tz_name, catchup=catchup)
        return {"ok": True, "skipped": r["skipped"], "result": r["text"], "done": r["done"], "filled": r["filled"]}
    except SystemExit as err:  # Datenbank nicht lesbar, keine Modul-Sensoren … – normaler Ausgang, kein Absturz
        return {"ok": False, "skipped": False, "result": f"Fehler: {err}", "done": [], "filled": 0}
    except Exception as err:  # noqa: BLE001 – nie mit einer Ausnahme aus dem Thread
        _LOGGER.exception("Tagesarchiv schreiben")
        return {"ok": False, "skipped": False, "result": f"Fehler: {type(err).__name__}: {err}", "done": [], "filled": 0}
    finally:
        _RUN.release()


def due(now: datetime, last: datetime | None, ok: bool | None, at: tuple[int, int] = (0, 20),
        retry: timedelta = timedelta(hours=1)) -> bool:
    """Ist ein Lauf fällig? now und last in Ortszeit.

    Einmal am Tag ab der Uhrzeit `at` – das holt auch verpasste Nächte nach (HA war um 00:20 aus: Lauf kurz nach dem
    Start). Ein Lauf ab Mitternacht zählt für den Tag (der Vortag ist dann vollständig, auch über den Knopf).
    Nach einem Fehler frühestens nach `retry` noch einmal (die Meldung wird dabei nur ersetzt, nicht wiederholt)."""
    if (now.hour, now.minute) < at:
        return False
    if last is None or last.date() < now.date():
        return True
    return ok is False and now - last >= retry
