"""Lesen aus der Datenbank von Home Assistant über den Recorder (ab 1.0.0) – für das Tagesarchiv (archiv_core).

archiv_core (erzeugt aus dem Paket-Skript archiv/akku_archiv.py) fragt wie mit sqlite3: ``con.execute(sql, parameter)``
mit ?-Platzhaltern, dann ``fetchone``/``fetchall`` oder Iteration, am Ende ``close``. Hier geht jede Abfrage über die
Recorder-Sitzung von HA – nur lesend, im Datenbank-Executor des Recorders, wie es HA für Integrationen vorsieht. So geht
es mit SQLite, MariaDB/MySQL und PostgreSQL, ohne eigene Verbindung, ohne Passwort und ohne eigenen Treiber.

Der Lauf selbst bleibt im normalen Executor: Er schreibt Dateien, auch auf ein NAS, und der Recorder hat nur wenige
Datenbank-Threads. Darum springt nur jede einzelne Abfrage in den Recorder und kommt mit fertigen Zeilen zurück.

Ohne Home Assistant prüfbar: ``Verbindung`` nimmt eine beliebige Funktion (sql mit :p0, :p1 …, Parameter) → Zeilen;
die Tests geben ihr sqlite3, HA gibt ihr den Recorder (``fuer_recorder``).
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterator, Sequence
import concurrent.futures
from decimal import Decimal
import threading
import time
from typing import Any

WARTEN_S = 300  # höchstens so lange auf eine Abfrage warten (große Datenbank, Recorder beschäftigt)

Ausfuehren = Callable[[str, dict[str, Any]], Sequence[Sequence[Any]]]


class LeseFehler(Exception):
    """Eine Abfrage ging nicht: Recorder nicht bereit, Datenbankfehler, Zeitüberschreitung, Stopp."""


def benannt(sql: str, params: Sequence[Any] | None) -> tuple[str, dict[str, Any]]:
    """?-Platzhalter → :p0, :p1 … (für SQLAlchemy ``text``). Die Abfragen des Archivs haben kein ? in Zeichenketten."""
    werte = tuple(params or ())
    teile = sql.split("?")
    if len(teile) - 1 != len(werte):
        raise LeseFehler(f"Abfrage mit {len(teile) - 1} Platzhaltern, aber {len(werte)} Werten")
    text = teile[0] + "".join(f":p{i}{rest}" for i, rest in enumerate(teile[1:]))
    return text, {f"p{i}": w for i, w in enumerate(werte)}


def _wert(v: Any) -> Any:
    """Werte wie sqlite3 sie liefert: Zahlen als float/int, Text als str (MariaDB/PostgreSQL können anders liefern)."""
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, (bytes, bytearray, memoryview)):
        return bytes(v).decode("utf-8")
    return v


class Zeilen:
    """Ergebnis einer Abfrage, so weit archiv_core es braucht: fetchone, fetchall, Iteration."""

    def __init__(self, zeilen: list[tuple]) -> None:
        self._z = zeilen
        self._i = 0

    def fetchone(self) -> tuple | None:
        if self._i >= len(self._z):
            return None
        self._i += 1
        return self._z[self._i - 1]

    def fetchall(self) -> list[tuple]:
        rest, self._i = self._z[self._i:], len(self._z)
        return rest

    def __iter__(self) -> Iterator[tuple]:
        return iter(self.fetchall())


class Verbindung:
    """Wie sqlite3.Connection für archiv_core: execute(sql mit ?, Parameter) → Zeilen; close() gibt nichts frei."""

    def __init__(self, ausfuehren: Ausfuehren, namen: dict[str, str] | None = None) -> None:
        self._aus = ausfuehren
        self.namen = namen or {}  # {übliche ID: echte ID}, siehe byd_namen und archiv_core.echt (ab 1.6.4)

    def execute(self, sql: str, params: Sequence[Any] | None = ()) -> Zeilen:
        text, werte = benannt(sql, params)
        return Zeilen([tuple(_wert(x) for x in z) for z in self._aus(text, werte)])

    def close(self) -> None:
        """Nichts zu tun: Jede Abfrage hat ihre eigene Sitzung."""


def fuer_recorder(hass: Any, stop: threading.Event, warten_s: float = WARTEN_S,
                  namen: dict[str, str] | None = None) -> Callable[[str], Verbindung]:
    """CONNECT für archiv_core: eine Verbindung, deren Abfragen über die Recorder-Sitzung von HA laufen.

    Nur aus einem Executor-Thread benutzen (nie aus der Ereignisschleife – dort würde das Warten sie anhalten).
    ``stop`` (je Eintrag ein eigenes Signal) bricht das Warten ab, wenn die Integration entladen wird oder HA herunterfährt.
    ``namen``: Zuordnung aus byd_namen für Sensoren von byd_hvs, die anders heißen als üblich."""

    def ohne_ids(text: str) -> str:  # SQLAlchemy nennt im Fehler die Parameter; echte IDs können die Seriennummer enthalten
        for soll, ist in (namen or {}).items():
            text = text.replace(ist, soll)
        return text

    def ausfuehren(sql: str, werte: dict[str, Any]) -> list[tuple]:
        if getattr(hass, "loop_thread_id", None) == threading.get_ident():
            raise LeseFehler("Abfrage aus der Ereignisschleife – nur im Executor erlaubt")
        try:
            from homeassistant.helpers.recorder import get_instance, session_scope  # noqa: PLC0415 – nur in HA
            from sqlalchemy import text  # noqa: PLC0415 – kommt mit dem Recorder
        except ImportError as err:
            raise LeseFehler(f"Recorder nicht verfügbar ({err})") from err

        def abfrage() -> list[tuple]:  # im Datenbank-Executor des Recorders
            with session_scope(hass=hass, read_only=True) as sitzung:
                return [tuple(z) for z in sitzung.execute(text(sql), werte).all()]

        async def auftrag() -> list[tuple]:  # in der Ereignisschleife: async_add_executor_job ist ein Callback
            return await get_instance(hass).async_add_executor_job(abfrage)

        if stop.is_set():
            raise LeseFehler("abgebrochen (Integration entladen oder Home Assistant fährt herunter)")
        coro = auftrag()
        try:
            fut = asyncio.run_coroutine_threadsafe(coro, hass.loop)
        except RuntimeError as err:  # Ereignisschleife zu
            coro.close()
            raise LeseFehler(f"Home Assistant nimmt keine Aufträge mehr an ({err})") from err
        ende = time.monotonic() + warten_s
        while not fut.done():
            concurrent.futures.wait([fut], timeout=1)
            if fut.done():
                break
            if stop.is_set():
                fut.cancel()
                raise LeseFehler("abgebrochen (Integration entladen oder Home Assistant fährt herunter)")
            if time.monotonic() > ende:
                fut.cancel()
                raise LeseFehler(f"Datenbank antwortet nicht (über {int(warten_s)} s)")
        try:
            return fut.result()
        except LeseFehler:
            raise
        except concurrent.futures.CancelledError as err:
            raise LeseFehler("Abfrage abgebrochen") from err
        except Exception as err:  # noqa: BLE001 – SQLAlchemy, Recorder nicht bereit … → ein Fehler für archiv_core
            raise LeseFehler(ohne_ids(f"{type(err).__name__}: {err}")) from err

    return lambda _db: Verbindung(ausfuehren, namen)


def dialekt(hass: Any) -> str | None:
    """Art der Recorder-Datenbank (sqlite, mysql, postgresql) – nur die Art, nie die Adresse (die kann Zugangsdaten
    enthalten). None, wenn der Recorder nicht läuft oder noch nicht verbunden ist."""
    try:
        from homeassistant.helpers.recorder import get_instance  # noqa: PLC0415

        d = get_instance(hass).dialect_name
    except Exception:  # noqa: BLE001
        return None
    if d is None:
        return None
    return str(getattr(d, "value", d))
