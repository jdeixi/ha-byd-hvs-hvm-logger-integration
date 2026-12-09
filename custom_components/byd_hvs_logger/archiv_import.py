"""Fremde Tage ins Tagesarchiv aufnehmen und wieder entfernen – für die Karte „Daten-Import“ des Kartenpakets.

Die Karte rechnet die Tageslogs des BYD-Loggers im Browser um und schickt fertige Tage (gleiches Format wie archiv_core).
Vorhandene Tage werden nie überschrieben, entfernt werden nur Tage, die allein aus dem Logger stammen. Blockierend
(Dateien), darum nur im Executor aufrufen. Fehler kommen als ImportFehler(schlüssel) zurück.
"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import date
import json
import os
import re

from . import archiv_core as core, archiv_reader

_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
_LISTS = ("dt", "soc", "p", "u", "tmin", "tmax", "lo")
_TOWER = ("ts", "ul")  # ab 1.1.0, nur bei mehreren Türmen: je Zeile eine Liste mit einem Wert je Turm (Zahl oder null)
_ENTRY = ("n", "socMin", "socMax", "spMax", "lo", "swMin")
TW = True  # nimmt _TOWER an (die Karte fragt das über GET ab und schickt die Listen sonst nicht mit)


class ImportFehler(Exception):
    """Grund als Schlüssel: belegt, index, format."""


def _num(v) -> bool:
    return v is None or (isinstance(v, (int, float)) and not isinstance(v, bool))


def _valid(x) -> bool:
    """Ein Tag der Karte: {"file": Tagesdatei, "entry": Zeile für index.json}."""
    try:
        o, e = x["file"], x["entry"]
        day, n, cells = e["day"], len(o["dt"]), o["cells"]
        if not _DAY.fullmatch(day) or o["day"] != day or date.fromisoformat(day) > date.today():
            return False
        if e.get("src") != "logger" or not all(_num(e[k]) for k in _ENTRY) or set(e) - {"day", "src", *_ENTRY}:
            return False
        if o["v"] not in (1, 2) or not all(type(o[k]) is int for k in ("cells", "per", "step", "t0")) or not 1 <= n <= 5000:
            return False
        if not all(len(o[k]) == n and all(map(_num, o[k])) for k in _LISTS) or len(o["cv"]) != n or len(o["bal"]) != n:
            return False
        if not all(re.fullmatch(r"[A-Za-z0-9_-]*", c) and len(c) == 2 * cells for c in o["cv"]):
            return False
        if not all(re.fullmatch(r"[0-9a-f|]*", b) for b in o["bal"]):
            return False
        towers = o.get("towers", [])
        for k in _TOWER:  # nur mit „towers“, je Zeile genau ein Wert je Turm
            if k in o and not (towers and isinstance(o[k], list) and len(o[k]) == n and all(
                    isinstance(r, list) and len(r) == len(towers) and all(map(_num, r)) for r in o[k])):
                return False
        return (o["v"] == 2) == bool(towers) and all(type(t[k]) is int for t in towers for k in ("t", "modules", "per")) and (
            not set(o) - {"v", "day", "step", "cells", "per", "t0", "towers", "cv", "bal", *_LISTS, *_TOWER})
    except (KeyError, TypeError, ValueError):
        return False


def _load(out_dir: str) -> dict:
    try:
        with open(os.path.join(out_dir, "index.json"), encoding="utf-8") as fh:
            return {e["day"]: e for e in json.load(fh)}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, KeyError, TypeError) as err:
        raise ImportFehler("index") from err  # nie einen unlesbaren Index durch einen neuen ersetzen


def _write(path: str, data) -> None:
    with open(path + ".tmp", "w", encoding="utf-8") as fh:
        json.dump(data, fh, separators=(",", ":"))
    os.replace(path + ".tmp", path)


@contextmanager
def _locked(out_dir: str):
    """Gleiche Sperren wie der nächtliche Lauf (im Prozess und gegen das Skript des Paketteils)."""
    if not archiv_reader._RUN.acquire(timeout=60):  # noqa: SLF001 – dieselbe Sperre
        raise ImportFehler("belegt")
    try:
        os.makedirs(out_dir, exist_ok=True)
        lock = core.take_lock(out_dir)
        if not lock:
            raise ImportFehler("belegt")
        try:
            yield
        finally:
            try:
                os.remove(lock)
            except OSError:
                pass
    finally:
        archiv_reader._RUN.release()  # noqa: SLF001


def days(out_dir: str) -> list[str]:
    """Tage, die es im Archiv schon gibt."""
    return sorted(_load(out_dir))


def add(out_dir: str, new: list) -> list[str]:
    """Tage aufnehmen, die es noch nicht gibt. Ergebnis: geschriebene Tage."""
    if not isinstance(new, list) or not all(map(_valid, new)):
        raise ImportFehler("format")
    done = []
    with _locked(out_dir):
        idx = _load(out_dir)
        for x in new:
            day, path = x["entry"]["day"], os.path.join(out_dir, x["entry"]["day"].replace("-", "") + ".json")
            if day in idx:
                continue
            if os.path.exists(path):  # Rest eines abgebrochenen Imports: nur aufnehmen, wenn der Inhalt derselbe ist
                try:
                    with open(path, encoding="utf-8") as fh:
                        if json.load(fh) != x["file"]:
                            continue
                except (OSError, ValueError):
                    continue
            else:
                _write(path, x["file"])
            idx[day] = x["entry"]
            done.append(day)
        if done:
            _write(os.path.join(out_dir, "index.json"), [idx[d] for d in sorted(idx)])
    return done


def remove(out_dir: str, old: list) -> list[str]:
    """Aufgenommene Tage wieder entfernen – nur solche, die allein aus dem Logger stammen."""
    if not isinstance(old, list) or not all(isinstance(d, str) and _DAY.fullmatch(d) for d in old):
        raise ImportFehler("format")
    with _locked(out_dir):
        idx = _load(out_dir)
        done = [d for d in old if idx.get(d, {}).get("src") == "logger"]
        for d in done:
            del idx[d]
        if done:
            _write(os.path.join(out_dir, "index.json"), [idx[d] for d in sorted(idx)])
        for d in done:
            try:
                os.remove(os.path.join(out_dir, d.replace("-", "") + ".json"))
            except OSError:
                pass
    return done
