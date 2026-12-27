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
AUSGLEICH_MA = 66  # Ausgleichsstrom je Zelle (mA), gemessen an einer HVS (±15 %); bei HVM nicht gemessen
AUSGLEICH_TAGE = (7, 30, 90)  # Zeiträume für „aufgeholt“ (Kalendertage bis zum neuesten Archivtag); Zustand = 30 Tage
AUSGLEICH_KURZ_MIN = 10  # importierte Logger-Tage: letztes Modul 0 min, die übrigen im Median ab so viel → Ausgleich unvollständig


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


def tausch_tag(wert) -> date | None:
    """Option „Modul getauscht am“ (JJJJ-MM-TT) als Datum; None, wenn sie leer oder kein Datum ist."""
    try:
        return date.fromisoformat(wert) if wert else None
    except (TypeError, ValueError):
        return None


def nach_tausch(days: list[dict], tag: date | None) -> list[dict]:
    """Nur die Tage nach dem Tausch eines Moduls. Der Tag selbst zählt nicht: Er enthält noch das alte Modul."""
    return [e for e in days if e["day"] > tag.isoformat()] if tag else days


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


def _bm_row(e: dict, t: int) -> list[float] | None:
    """Ausgleich des Tages je Modul eines Turms (Minuten je Zelle, Ø) oder None, wenn er fehlt oder unbrauchbar ist."""
    bm = e.get("bm")
    row = bm[t] if isinstance(bm, list) and t < len(bm) and isinstance(bm[t], list) else None
    if not row or not all(_num(x) for x in row):
        return None
    return [float(x) for x in row]


def balancing_gain(days: list[dict], strom_ma: float = AUSGLEICH_MA) -> dict | None:
    """Wie viel jedes Modul durch den Ausgleich gegenüber dem Median seines Turms aufgeholt hat (Ah, ohne Messung):
    je Tag (Turm-Median der Ausgleichsminuten je Zelle − Minuten des Moduls) × Ausgleichsstrom. + = aufgeholt (die
    anderen Module wurden mehr ausgeglichen, also mehr entladen), − = mehr ausgeglichen als der Median.

    Zeiträume AUSGLEICH_TAGE Kalendertage bis zum neuesten Tag mit Ausgleichswerten. Tage, an denen ein Turm anders
    viele Module hatte als heute, zählen für ihn nicht. Importierte Logger-Tage, an denen das letzte Modul 0 min hat,
    die übrigen aber deutlich ausgeglichen wurden, zählen auch nicht: Dort hatte der Ausgleich zu wenige Zeichen
    (ältere Logger-Dateien). Wo das Modul steht, sagt das nicht – nur, wie viel der Ausgleich verschoben hat.
    Zustand: größter Wert über 30 Tage; None ohne Ausgleichswerte."""
    have = sorted((e for e in days if isinstance(e.get("bm"), list) and any(isinstance(r, list) and r for r in e["bm"])),
                  key=lambda e: e["day"])
    if not have:
        return None
    last = have[-1]
    shape = [len(r) if isinstance(r, list) else 0 for r in last["bm"]]
    end = date.fromisoformat(last["day"])
    tables, used, skipped = {}, {}, {}
    for n in AUSGLEICH_TAGE:
        acc = [[0.0] * k for k in shape]
        cnt, skip = [0] * len(shape), [0] * len(shape)
        for e in have:
            age = (end - date.fromisoformat(e["day"])).days
            if age < 0 or age >= n:
                continue
            for t, k in enumerate(shape):
                row = _bm_row(e, t)
                if row is None or len(row) != k or k < 2:
                    if k >= 2:
                        skip[t] += 1
                    continue
                med = median(row)
                if ("logger" in str(e.get("src") or "") and row[-1] == 0 and median(row[:-1]) >= AUSGLEICH_KURZ_MIN):
                    skip[t] += 1
                    continue
                for m in range(k):
                    acc[t][m] += (med - row[m]) * strom_ma / 60000
                cnt[t] += 1
        tables[n] = [[round(x, 2) + 0.0 for x in r] for r in acc]  # + 0.0: kein „-0.0“
        used[n], skipped[n] = cnt, skip
    cand = [(v, t, m) for t, row in enumerate(tables[30]) for m, v in enumerate(row) if used[30][t]]
    if not cand:
        return None
    v, t, m = max(cand)
    return {
        "value": v, "turm": t + 1, "modul": m + 1, "bis": last["day"], "strom_ma": strom_ma,
        **{f"module_ah_{n}": tables[n] for n in AUSGLEICH_TAGE},
        **{f"tage_{n}": used[n] for n in AUSGLEICH_TAGE},
        "tage_unvollstaendig_30": skipped[30],
    }
