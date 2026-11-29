"""Kennzahlen für die Frühwarnung aus dem Tagesarchiv (index.json, Archiv-Skript des Kartenpakets ab 1.2.0).

Reine Funktionen ohne Home Assistant – blockierend (Datei lesen), darum im Executor aufrufen.
"""

from __future__ import annotations

from datetime import date
import json
from statistics import median

VGL_SOC = 10  # vergleichbar sind nur Tage, an denen der Ladestand bis höchstens so tief fiel (sonst schwankt der Wert mit der Jahreszeit)
VGL_TAGE = 7  # Median über die letzten so vielen vergleichbaren Tage
VGL_ABSTAND = 30  # Vergleich mit den vergleichbaren Tagen 30–60 Tage davor
SKALA_TAGE, SKALA_PUNKTE = 30, 40  # Entladeenergie je 100 SOC-Punkte (30–95 %): letzte 30 Tage, mindestens 40 Punkte


def load_index(path: str) -> list[dict] | None:
    """Tage aus index.json (None, wenn es die Datei nicht gibt oder sie nicht lesbar ist)."""
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return None
    if not isinstance(data, list):
        return None
    return sorted((e for e in data if isinstance(e, dict) and isinstance(e.get("day"), str)), key=lambda e: e["day"])


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _ml(e: dict, t: int, m: int):
    row = e["ml"][t] if t < len(e["ml"]) and isinstance(e["ml"][t], list) else []
    v = row[m] if m < len(row) else None
    return v if _num(v) else None


def weakest_module(days: list[dict]) -> dict | None:
    """Schwächstes Modul: tiefste Zelle des Moduls minus Turm-Median beim tiefsten Ladestand des Tages (ml, mV),
    Median über die letzten VGL_TAGE vergleichbaren Tage. None ohne vergleichbare Tage."""
    comp = [e for e in days if isinstance(e.get("ml"), list) and _num(e.get("msoc")) and e["msoc"] <= VGL_SOC]
    if not comp:
        return None
    recent = comp[-VGL_TAGE:]
    last_day = date.fromisoformat(recent[-1]["day"])
    older = [e for e in comp if VGL_ABSTAND <= (last_day - date.fromisoformat(e["day"])).days < 2 * VGL_ABSTAND][-VGL_TAGE:]

    def med(rows, t, m):
        v = [x for x in (_ml(r, t, m) for r in rows) if x is not None]
        return median(v) if v else None

    towers = [len(row) if isinstance(row, list) else 0 for row in recent[-1]["ml"]]
    table = [[med(recent, t, m) for m in range(n)] for t, n in enumerate(towers)]
    cand = [(v, t, m) for t, row in enumerate(table) for m, v in enumerate(row) if v is not None]
    if not cand:
        return None
    v, t, m = min(cand)
    old = med(older, t, m) if older else None
    return {
        "value": int(round(v)), "turm": t + 1, "modul": m + 1, "tage": len(recent), "letzter_tag": recent[-1]["day"],
        "letzter_wert_mv": _ml(recent[-1], t, m), "soc_letzter_tag": recent[-1].get("msoc"),
        "vergleich_mv": int(round(old)) if old is not None else None,
        "aenderung_mv": int(round(v - old)) if old is not None else None,
        "module_mv": [[None if x is None else int(round(x)) for x in row] for row in table], "soc_grenze": VGL_SOC,
    }


def capacity(days: list[dict]) -> dict | None:
    """Nutzbare Kapazität: letzte Messung zwischen leer und voll (km), dazu die Entladeenergie je 100 Punkte der
    SOC-Anzeige im Bereich 30–95 % (kd/ks) – stimmt die Anzeige, ist das ungefähr die nutzbare Kapazität."""
    meas = sorted((dict(k, day=e["day"]) for e in days for k in (e.get("km") or [])
                   if isinstance(k, dict) and _num(k.get("e")) and k.get("k") in ("l", "v") and _num(k.get("a")) and _num(k.get("b"))),
                  key=lambda k: k["b"])
    last = {"l": None, "v": None}
    for k in meas:
        last[k["k"]] = k
    scale = None
    ix = [e for e in days if _num(e.get("kd")) and _num(e.get("ks"))]
    if ix:
        end = date.fromisoformat(ix[-1]["day"])
        win = [e for e in ix if (end - date.fromisoformat(e["day"])).days < SKALA_TAGE]
        ks = sum(e["ks"] for e in win)
        if ks >= SKALA_PUNKTE:
            scale = round(sum(e["kd"] for e in win) / ks / 10, 2)  # Wh je SOC-Punkt × 100 / 1000
    if not meas and scale is None:
        return None
    main = last["v"] or last["l"]  # „entnommen voll → leer“ ist das, was im Haus ankommt
    kwh = lambda k: round(k["e"] / 1000, 2) if k else None  # noqa: E731
    return {
        "value": kwh(main), "richtung": None if not main else ("entnommen" if main["k"] == "v" else "geladen"),
        "gemessen_am": main["day"] if main else None, "dauer_h": round((main["b"] - main["a"]) / 3600, 1) if main else None,
        "entnommen_kwh": kwh(last["v"]), "entnommen_am": last["v"]["day"] if last["v"] else None,
        "geladen_kwh": kwh(last["l"]), "geladen_am": last["l"]["day"] if last["l"] else None,
        "messungen": len(meas), "kwh_je_100_soc": scale,
    }
