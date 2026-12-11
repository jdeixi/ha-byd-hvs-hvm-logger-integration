"""Rückstand je Modul an der Ladestufe („A mit C“, experimentell, ab 1.3.0).

Rechnet nur aus dem Recorder von Home Assistant (über archiv_core.rows, also mit SQLite, MariaDB und PostgreSQL), ohne
numpy. Je Turm für sich:

1. **Abfragen bündeln:** byd_hvs schreibt je Abfrage alle Module und den Turmstrom kurz nacheinander (bis ~50 ms).
   Zeilen eines Turms, die höchstens BUENDEL_S auseinander liegen, sind eine Abfrage. (Wer nur die Zeit von Modul 1
   nimmt und „letzter Wert bis dahin“, bekommt die übrigen Module aus der Abfrage davor – dann scheint bei jedem
   Stromsprung Modul 1 allein zu springen.)
2. **Widerstand je Zelle lernen:** zwei aufeinanderfolgende Abfragen höchstens PAAR_S auseinander, Stromsprung mindestens
   SPRUNG_A, Ladestand 30–90 %, alle Module in beiden Abfragen frisch geschrieben: R = −Σ(ΔU·ΔI) / ΣΔI² je Zelle, als
   laufende Summen mit langsamem Vergessen (HALBWERT_TAGE). Erst ab R_MIN Sprüngen gilt er als gelernt.
3. **Messen:** Beim Laden (mindestens LADEN_AH) kreuzt jede Zelle die Stufe bei STUFEN mV – die Spannung um
   Strom × Widerstand berichtigt, über MEDIAN_N Abfragen geglättet. Wo eine Zelle die Stufe später kreuzt als der
   Median der Module, ist sie weniger geladen; der Abstand in Ah ist ihr Rückstand, je Modul der Median seiner Zellen.
   Nur bis STROM_MAX_A (bei mehr Strom ungeprüft), nur mit gelerntem Widerstand.
4. **Dazwischen fortschreiben:** Ausgleichsminuten des Moduls gegen den Median der Module × AUSGLEICH_MA. Eine neue
   Messung wird mit dem Stand gemittelt (Gewicht nach Spanne). Die Spanne wächst mit den Tagen seit der Messung; einen
   Dauerverlust kennt die Rechnung nicht, darum ist sie vorsichtig gewählt.

Geprüft ist das nur an einer HVS (Laden aus dem Netz im Winter, unter 5 A). Reine Funktionen und ein JSON-Zustand;
blockierend (liest die Datenbank), darum im Executor aufrufen.
"""

from __future__ import annotations

import json
import math
from statistics import median

from . import archiv_core as ac

BUENDEL_S = 2.0  # Zeilen eines Turms höchstens so weit auseinander = eine Abfrage
PAAR_S = 25.0  # Sprungpaare: höchstens so weit auseinander
SPRUNG_A = 2.0  # … mit mindestens so viel Stromänderung
SOC_LERNEN = (30.0, 90.0)  # … bei Ladestand von–bis (an den Enden ist die Spannungskurve steil)
HALBWERT_TAGE = 60.0  # alte Sprünge zählen nach so vielen Tagen nur noch halb (Jahreszeit, Alterung)
R_MIN = 100  # so viele Sprünge, bis der Widerstand als gelernt gilt
LADEN_EIN, GEGEN_A, PAUSE_S, LUECKE_S = -0.8, 0.3, 90.0, 180.0  # Ladeabschnitt: Strom ≤ −0,8 A, Pausen ≤ 90 s, kein Entladen > 0,3 A
LADEN_AH = 5.0  # Ladeabschnitt mindestens so viel Ah
STUFEN = (3338.0, 3343.0, 3348.0)  # Stufe beim Laden (mV, berichtigt um Strom × Widerstand)
ZELLEN_MIN = 0.5  # Anteil der Zellen (und je Modul), der die Stufe sauber kreuzen muss
STROM_MAX_A = 6.0  # Messung nur bis zu diesem Ladestrom (darüber nicht geprüft)
MEDIAN_N = 5  # gleitender Median über so viele Abfragen
AUSGLEICH_MA = 66.0  # Ausgleichsstrom je Zelle (mA), gemessen an einer HVS
AUSGLEICH_GAP_S = 600.0  # Ausgleichsminuten: Abstand zwischen zwei Abfragen höchstens so viel (wie im Tagesarchiv)
MESS_SD = 0.3  # Streuung einer Messung (Ah, HVS)
SPANNE_START, SPANNE_TAG = 0.45, 0.025  # Spanne (Ah, HVS): direkt nach einer Messung, Zuwachs je Tag
ZU_ALT_TAGE = 42  # länger ohne Messung → keine Zahl
UNBEKANNT_S = 2 * 3600  # Lücke in den Daten über so lange → Stand unbekannt bis zur nächsten Messung
LAUF_MAX_S = 20 * 3600  # ein offener Ladeabschnitt, der länger ist, wird verworfen
FENSTER_S = 86400  # so viel wird auf einmal gelesen
RUECKBLICK_S = 10 * 86400  # beim ersten Lauf so weit zurück (Recorder hält meist 10 Tage)
ZELL_AH = {32: 25.0, 16: 54.0}  # Nennkapazität je Zelle nach Zellen je Modul: HVS 2,56 kWh, HVM 2,76 kWh
MESSUNGEN_MAX = 10
VERSION = 1


# ---------------------------------------------------------------------------------------------------------------------
# Lesen und bündeln

def _zellen(js):
    try:
        cv = (json.loads(js) if js else {}).get("cell_voltages")
    except (ValueError, AttributeError):
        return None
    if not isinstance(cv, list) or len(cv) < 8:
        return None
    try:
        c = [float(x) for x in cv]
    except (TypeError, ValueError):
        return None
    return c if min(c) >= 1000 else None


def lesen(con, prefix: str, turm: int, eids: list[str], a: float, b: float, strom_eid: str) -> dict:
    """Rohzeilen eines Turms im Zeitraum [a, b) plus je Sensor die letzte davor."""
    mods = [[(ts, c) for ts, _s, js in ac.rows(con, eid, a, b, attrs=True) if (c := _zellen(js)) is not None]
            for eid in eids]

    def zahl(eid):
        return [(ts, v) for ts, s, _ in ac.rows(con, eid, a, b) if (v := ac.num(s)) is not None]

    soc = zahl(f"sensor.{prefix}_tower_{turm}_soc_diagnosis") or zahl(f"sensor.{prefix}_state_of_charge")
    bal = [(ts, s) for ts, s, _ in ac.rows(con, f"sensor.{prefix}_tower_{turm}_balancing_status", a, b)]
    return {"mods": mods, "i": zahl(strom_eid), "soc": soc, "bal": bal}


def _wert_bis(ser, t, ptr):
    i = ptr[0]
    while i + 1 < len(ser) and ser[i + 1][0] <= t:
        i += 1
    ptr[0] = i
    return (ser[i][0], ser[i][1]) if ser and ser[i][0] <= t else (None, None)


def abfragen(d: dict, a: float, b: float) -> tuple[list[dict], float]:
    """Abfragen aus den Rohzeilen: [{t, c (alle Zellen), f (alle Module frisch), i, soc, bal}], dazu der Zeitpunkt, ab dem
    das nächste Fenster lesen muss. Eine Abfrage zählt erst, wenn sie vollständig ist (keine Zeile mehr nach ihr bis b
    innerhalb von BUENDEL_S); sonst beginnt das nächste Fenster bei ihr."""
    mods = d["mods"]
    zeiten = sorted(ts for ser in mods for ts, _ in ser if a <= ts < b)
    gruppen: list[list[float]] = []
    for ts in zeiten:
        if gruppen and ts - gruppen[-1][1] <= BUENDEL_S:
            gruppen[-1][1] = ts
        else:
            gruppen.append([ts, ts])
    weiter = b
    if gruppen and gruppen[-1][1] + BUENDEL_S >= b:
        weiter = gruppen.pop()[0]
    pm = [[0] for _ in mods]
    pi, ps, pb = [0], [0], [0]
    out = []
    for t0, t1 in gruppen:
        cells, frisch = [], True
        for k, ser in enumerate(mods):
            ts, c = _wert_bis(ser, t1, pm[k])
            if c is None:
                cells = None
                break
            frisch = frisch and ts >= t0
            cells += c
        if not cells:
            continue
        _, i = _wert_bis(d["i"], t1 + BUENDEL_S, pi)
        if i is None:
            continue
        _, soc = _wert_bis(d["soc"], t1 + BUENDEL_S, ps)
        _, bal = _wert_bis(d["bal"], t1 + BUENDEL_S, pb)
        out.append({"t": t0, "c": cells, "f": frisch, "i": i, "soc": soc, "bal": bal})
    return out, weiter


# ---------------------------------------------------------------------------------------------------------------------
# Zustand

def neuer_turm(per_modul: list[int]) -> dict:
    n = sum(per_modul)
    return {"layout": per_modul,
            "lern": {"ab": None, "cursor": None, "prev": None, "num": [0.0] * n, "den": 0.0, "n": 0.0, "t": None},
            "mess": {"ab": None, "cursor": None, "prev": None, "resume": None},
            "mods": [{"ah": None, "gemessen": None, "messwert": None, "extra": 0.0, "unbekannt": False} for _ in per_modul],
            "messungen": [], "skip": {"strom": 0, "zellen": 0, "r": 0}, "grund": None}


def _vergessen(lern: dict, t: float) -> None:
    if lern["t"] is not None and t > lern["t"]:
        f = 0.5 ** ((t - lern["t"]) / (HALBWERT_TAGE * 86400))
        lern["num"] = [x * f for x in lern["num"]]
        lern["den"] *= f
        lern["n"] *= f
    if lern["t"] is None or t > lern["t"]:
        lern["t"] = t


def widerstand(tz: dict) -> list[float] | None:
    """Widerstand je Zelle (mΩ) oder None, solange zu wenig Sprünge da sind."""
    lern = tz["lern"]
    if lern["n"] < R_MIN or lern["den"] <= 0:
        return None
    return [-x / lern["den"] for x in lern["num"]]


def lernen(tz: dict, polls: list[dict]) -> None:
    """Sprungpaare in die Summen (nur Abfragen nach dem Lern-Zeiger – nie doppelt)."""
    lern = tz["lern"]
    prev = lern["prev"]
    for p in polls:
        if lern["cursor"] is not None and p["t"] <= lern["cursor"]:
            continue
        if prev is not None and len(prev["c"]) == len(p["c"]):
            dt, di = p["t"] - prev["t"], p["i"] - prev["i"]
            soc = prev["soc"]
            if (0 < dt <= PAAR_S and abs(di) >= SPRUNG_A and prev["f"] and p["f"] and soc is not None
                    and SOC_LERNEN[0] <= soc < SOC_LERNEN[1]):
                _vergessen(lern, p["t"])
                lern["num"] = [x + (b - a) * di for x, a, b in zip(lern["num"], prev["c"], p["c"])]
                lern["den"] += di * di
                lern["n"] += 1
        prev = p
        lern["cursor"] = p["t"]
    lern["prev"] = prev


# ---------------------------------------------------------------------------------------------------------------------
# Messen

def ladeabschnitte(polls: list[dict], b: float) -> list[tuple[int, int, bool]]:
    """Ladeabschnitte (Anfang, Ende, abgeschlossen): Strom ≤ LADEN_EIN, Pausen bis PAUSE_S überbrückt, Schluss bei
    Entladen > GEGEN_A oder einer Lücke > LUECKE_S. Offen = bis zum Ende der Daten gelaufen."""
    n = len(polls)
    out, k = [], 0
    while k < n:
        if polls[k]["i"] > LADEN_EIN:
            k += 1
            continue
        a, last = k, k
        k += 1
        while (k < n and polls[k]["t"] - polls[k - 1]["t"] <= LUECKE_S and polls[k]["i"] <= GEGEN_A
               and (polls[k]["i"] <= LADEN_EIN or polls[k]["t"] - polls[last]["t"] <= PAUSE_S)):
            if polls[k]["i"] <= LADEN_EIN:
                last = k
            k += 1
        offen = k >= n and b - polls[n - 1]["t"] <= LUECKE_S
        out.append((a, last, not offen))
    return out


def _medfilt(rows: list[list[float]], w: int = MEDIAN_N) -> list[list[float]]:
    h, n = w // 2, len(rows)
    out = []
    for k in range(n):
        win = [rows[min(max(j, 0), n - 1)] for j in range(k - h, k + h + 1)]
        out.append([sorted(col)[h] for col in zip(*win)])
    return out


def _kreuzung(vc, pos, thr):
    """Je Zelle die Ah-Stelle, an der die Stufe gekreuzt wird (Mitte zwischen letzter Abfrage darunter und erster
    darüber), sonst None (schon vorher darüber oder nie erreicht). Dazu je Zelle der Bereich (erste, nächste)."""
    n, z = len(vc), len(vc[0])
    out, idx = [None] * z, [None] * z
    for c in range(z):
        first = lastnot = None
        for k in range(n):
            if vc[k][c] >= thr:
                if first is None:
                    first = k
            else:
                lastnot = k
        if first is None or first == 0 or lastnot is None:
            continue
        nxt = min(lastnot + 1, n - 1)
        out[c] = (pos[first] + pos[nxt]) / 2
        idx[c] = (min(first, nxt), max(first, nxt))
    return out, idx


def geladen(polls: list[dict]) -> list[float]:
    """Geladene Ah seit dem Anfang, je Abfrage (Strom × Zeit, Lücken über LUECKE_S zählen nicht)."""
    q, pos = 0.0, [0.0]
    for k in range(1, len(polls)):
        dt = polls[k]["t"] - polls[k - 1]["t"]
        if 0 < dt <= LUECKE_S:
            q -= polls[k]["i"] * dt / 3600.0
        pos.append(q)
    return pos


def messung(polls: list[dict], R: list[float], per_modul: list[int]) -> tuple[dict | None, str | None]:
    """Rückstand je Modul aus einem Ladeabschnitt (Ah, + = weniger geladen als der Median der Module) – oder der Grund,
    warum nicht: 'kurz' (zu wenig geladen), 'zellen' (Stufe nicht sauber gekreuzt), 'strom' (über STROM_MAX_A)."""
    T = [p["t"] for p in polls]
    pos = geladen(polls)
    if pos[-1] < LADEN_AH:
        return None, "kurz"
    vc = _medfilt([[c + p["i"] * r for c, r in zip(p["c"], R)] for p in polls])
    z = len(R)
    grenzen = [sum(per_modul[:m]) for m in range(len(per_modul) + 1)]
    summe = [[] for _ in range(z)]
    bereich = []
    for thr in STUFEN:
        cr, idx = _kreuzung(vc, pos, thr)
        if sum(1 for x in cr if x is not None) < ZELLEN_MIN * z:
            continue
        mm = []
        for m in range(len(per_modul)):
            v = [x for x in cr[grenzen[m]:grenzen[m + 1]] if x is not None]
            if len(v) >= ZELLEN_MIN * per_modul[m]:
                mm.append(median(v))
        if len(mm) < max(1, math.ceil(ZELLEN_MIN * len(per_modul))):
            continue
        ref = median(mm)
        for c in range(z):
            if cr[c] is not None:
                summe[c].append(cr[c] - ref)
        bereich += [i for i in idx if i is not None]
    if not bereich:
        return None, "zellen"
    lo, hi = min(i[0] for i in bereich), max(i[1] for i in bereich)
    strom = median(abs(polls[k]["i"]) for k in range(lo, hi + 1))
    if strom > STROM_MAX_A:
        return None, "strom"
    lag = [sum(v) / len(v) if v else None for v in summe]
    ah = []
    for m in range(len(per_modul)):
        v = [x for x in lag[grenzen[m]:grenzen[m + 1]] if x is not None]
        ah.append(round(median(v), 3) if len(v) >= ZELLEN_MIN * per_modul[m] else None)
    k = (lo + hi) // 2
    return {"t": T[k], "ah": ah, "strom": round(strom, 2), "zellen": sum(1 for x in lag if x is not None)}, None


def _faktor(tz: dict) -> float:
    per = tz["layout"][0] if tz["layout"] else 32
    return ZELL_AH.get(per, ZELL_AH[32]) / ZELL_AH[32]


def spanne(tz: dict, st: dict, jetzt: float) -> float | None:
    if st["gemessen"] is None:
        return None
    tage = max(0.0, (jetzt - st["gemessen"]) / 86400)
    return (SPANNE_START + SPANNE_TAG * tage) * _faktor(tz) + st["extra"]


def _uebernehmen(tz: dict, mess: dict) -> None:
    for st, x in zip(tz["mods"], mess["ah"]):
        if x is None:
            continue
        sp = spanne(tz, st, mess["t"])
        if st["ah"] is None or st["unbekannt"] or sp is None:
            st["ah"] = x
        else:
            sd = MESS_SD * _faktor(tz)
            w = sp * sp / (sp * sp + sd * sd)
            st["ah"] = st["ah"] + w * (x - st["ah"])
        st.update(gemessen=mess["t"], messwert=x, extra=0.0, unbekannt=False)
    tz["messungen"] = (tz["messungen"] + [mess])[-MESSUNGEN_MAX:]


def _ausgleich(tz: dict, prev: dict, p: dict) -> None:
    """Ausgleich im Abschnitt prev → p fortschreiben (Bits von prev gelten bis p), Lücken in die Spanne bzw. unbekannt."""
    g = p["t"] - prev["t"]
    if g <= 0:
        return
    mods = tz["mods"]
    if g > UNBEKANNT_S:
        for st in mods:
            st["unbekannt"] = st["gemessen"] is not None or st["unbekannt"]
        return
    if g > AUSGLEICH_GAP_S:
        for st in mods:
            st["extra"] += (g - AUSGLEICH_GAP_S) / 3600 * AUSGLEICH_MA / 1000
        g = AUSGLEICH_GAP_S
    h = prev.get("bal")
    if not ac.hexok(h):
        return
    per_modul = tz["layout"]
    z = sum(per_modul)
    if len(h) * 4 < z:  # zu kurz (z. B. 32 statt 40 Zeichen): nicht verwertbar, wie eine Lücke
        for st in mods:
            st["extra"] += g / 3600 * AUSGLEICH_MA / 1000
        return
    try:
        bits = ac._bits(h)
    except ValueError:
        return
    grenzen = [sum(per_modul[:m]) for m in range(len(per_modul) + 1)]
    minuten = [sum(bits[grenzen[m]:grenzen[m + 1]]) / per_modul[m] * g / 60 for m in range(len(per_modul))]
    med = median(minuten)
    for st, x in zip(mods, minuten):
        if st["ah"] is not None:
            st["ah"] += (x - med) * AUSGLEICH_MA / 60000


def messen(tz: dict, polls: list[dict], b: float, R: list[float] | None) -> float | None:
    """Ausgleich fortschreiben und abgeschlossene Ladeabschnitte messen. Gibt den Anfang eines offenen Abschnitts zurück
    (dort muss das nächste Fenster wieder lesen), sonst None."""
    mess = tz["mess"]
    cur = mess["cursor"]
    neu = [p for p in polls if cur is None or p["t"] > cur]
    resume = None
    ergebnisse = []
    for a, e, zu in ladeabschnitte(polls, b):
        if not zu:
            if polls[-1]["t"] - polls[a]["t"] <= LAUF_MAX_S:
                resume = polls[a]["t"]
            continue
        if mess["resume"] is None and cur is not None and polls[e]["t"] <= cur:
            continue  # schon gezählt
        if R is None:
            if geladen(polls[a:e + 1])[-1] >= LADEN_AH:
                tz["skip"]["r"] += 1
                tz["grund"] = "r"
            continue
        if len(R) != len(polls[a]["c"]):
            continue
        res, why = messung(polls[a:e + 1], R, tz["layout"])
        if why == "kurz":
            continue
        if res is None:
            tz["skip"][why] += 1
            tz["grund"] = why
            continue
        tz["grund"] = None
        ergebnisse.append(res)
    # in Zeitfolge: Ausgleich bis zur Messung, dann Messung übernehmen, dann weiter
    ergebnisse.sort(key=lambda r: r["t"])
    prev = mess["prev"]
    j = 0
    for p in neu:
        while j < len(ergebnisse) and ergebnisse[j]["t"] <= p["t"]:
            _uebernehmen(tz, ergebnisse[j])
            j += 1
        if prev is not None:
            _ausgleich(tz, prev, p)
        prev = p
    for r in ergebnisse[j:]:
        _uebernehmen(tz, r)
    if neu:
        mess["cursor"] = neu[-1]["t"]
        mess["prev"] = {k: neu[-1][k] for k in ("t", "i", "soc", "bal")}  # ohne Zellen: der Ausgleich braucht sie nicht
    mess["resume"] = resume
    return resume


# ---------------------------------------------------------------------------------------------------------------------
# Lauf

def neu() -> dict:
    return {"v": VERSION, "towers": {}}


_LERN = {"ab", "cursor", "prev", "num", "den", "n", "t"}
_MESS = {"ab", "cursor", "prev", "resume"}
_MOD = {"ah", "gemessen", "messwert", "extra", "unbekannt"}


def gueltig(zustand) -> bool:
    """Passt ein gespeicherter Zustand zu dieser Fassung (Form wie neu()/neuer_turm)? Sonst wird neu angefangen –
    ein kaputter oder fremder Speicher (z. B. nach einem Downgrade) darf weder den Lauf noch den Start stören."""
    if not isinstance(zustand, dict) or zustand.get("v") != VERSION or not isinstance(zustand.get("towers"), dict):
        return False
    for key, tz in zustand["towers"].items():
        if not (isinstance(key, str) and key.isdigit() and isinstance(tz, dict)):
            return False
        per, lern, mess, mods = tz.get("layout"), tz.get("lern"), tz.get("mess"), tz.get("mods")
        if not (isinstance(per, list) and per and all(isinstance(x, int) and x > 0 for x in per)):
            return False
        if not (isinstance(lern, dict) and _LERN <= lern.keys() and isinstance(lern["num"], list)
                and len(lern["num"]) == sum(per) and isinstance(mess, dict) and _MESS <= mess.keys()):
            return False
        if not (isinstance(mods, list) and len(mods) == len(per) and all(isinstance(m, dict) and _MOD <= m.keys() for m in mods)):
            return False
        if not (isinstance(tz.get("messungen"), list) and isinstance(tz.get("skip"), dict) and "grund" in tz):
            return False
    return True


def lauf(con, prefix: str, zustand: dict | None, jetzt: float, stop=None, info: dict | None = None) -> dict:
    """Alles seit dem letzten Lauf nachholen (beim ersten Mal RUECKBLICK_S zurück, erst lernen, dann messen).

    ``info`` (ab 1.3.1, nicht im Store): gefundene Türme (``tuerme``) und je übersprungenem Turm der Grund (``ohne``:
    ``keine_zellen`` = mindestens ein Modul ohne Zellwerte in der letzten Stunde) – damit die Karte „kein Ergebnis“
    begründen kann, statt nichts zu zeigen."""
    z = zustand if gueltig(zustand) else neu()
    layout = ac.discover(con, prefix)
    if info is not None:
        info.clear()
        info["tuerme"], info["ohne"] = sorted(layout), {}
    ende = jetzt - 2 * BUENDEL_S
    for t, eids in layout.items():
        if stop is not None and stop.is_set():
            break
        key = str(t)
        strom = f"sensor.{prefix}_tower_{t}_current"
        if not ac.rows(con, strom, ende - 3600, ende):
            if len(layout) == 1 and ac.rows(con, f"sensor.{prefix}_current", ende - 3600, ende):
                strom = f"sensor.{prefix}_current"
        per = _per_modul(con, eids, ende)
        if not per:
            if info is not None:
                info["ohne"][key] = "keine_zellen"
            continue
        tz = z["towers"].get(key)
        if not isinstance(tz, dict) or tz.get("layout") != per:
            tz = neuer_turm(per)
            z["towers"][key] = tz
        start = jetzt - RUECKBLICK_S
        # 1. lernen (Lese-Position „ab“ = erste noch nicht vollständige Abfrage; der Zeiger verhindert doppelte Paare)
        lern = tz["lern"]
        a = lern["ab"] if lern["ab"] is not None else start
        while a < ende and not (stop is not None and stop.is_set()):
            b = min(a + FENSTER_S, ende)
            polls, weiter = abfragen(lesen(con, prefix, t, eids, a, b, strom), a, b)
            lernen(tz, polls)
            if weiter <= a:
                break
            a = lern["ab"] = weiter
        # 2. messen und fortschreiben (mit dem Widerstand von jetzt); offener Ladeabschnitt → dort wieder anfangen
        R = widerstand(tz)
        m = tz["mess"]
        a = m["resume"] if m["resume"] is not None else (m["ab"] if m["ab"] is not None else start)
        while a < ende and not (stop is not None and stop.is_set()):
            b = min(a + FENSTER_S, ende)
            polls, weiter = abfragen(lesen(con, prefix, t, eids, a, b, strom), a, b)
            resume = messen(tz, polls, b, R) if polls else None
            m["ab"] = weiter
            nxt = resume if resume is not None and resume > a else weiter
            if nxt <= a:
                break
            a = nxt
    return z


def _per_modul(con, eids, ende) -> list[int]:
    out = []
    for eid in eids:
        c = None
        for _ts, _s, js in reversed(ac.rows(con, eid, ende - 3600, ende, attrs=True)):
            c = _zellen(js)
            if c:
                break
        if not c:
            return []
        out.append(len(c))
    return out


# ---------------------------------------------------------------------------------------------------------------------
# Ergebnis für den Sensor

def ergebnis(zustand: dict | None, jetzt: float) -> dict | None:
    """Je Turm: Zellen-Ah, Widerstand (Anzahl Sprünge, gelernt?, Module relativ in mΩ) und je Modul Rückstand (Ah),
    Spanne, Status (lernt, wartet, gemessen, gerechnet, zu_alt, unbekannt), gemessen am, Messwert."""
    if not gueltig(zustand) or not zustand["towers"]:
        return None
    try:
        return _ergebnis(zustand, jetzt)
    except (KeyError, TypeError, ValueError, IndexError, AttributeError, ZeroDivisionError):
        return None  # Inhalt passt trotz richtiger Form nicht – lieber „kein Wert“ als ein Fehler beim Start


def _ergebnis(zustand: dict, jetzt: float) -> dict:
    tuerme = []
    for key in sorted(zustand["towers"], key=int):
        tz = zustand["towers"][key]
        R = widerstand(tz)
        per = tz["layout"]
        grenzen = [sum(per[:m]) for m in range(len(per) + 1)]
        r_mod = None
        if R is not None:
            med = median(R)
            r_mod = [round(median(R[grenzen[m]:grenzen[m + 1]]) - med, 2) + 0.0 for m in range(len(per))]
        mods = []
        for st in tz["mods"]:
            sp = spanne(tz, st, jetzt)
            if st["gemessen"] is None:
                status = "wartet" if R is not None else "lernt"
            elif st["unbekannt"]:
                status = "unbekannt"
            elif jetzt - st["gemessen"] > ZU_ALT_TAGE * 86400:
                status = "zu_alt"
            else:
                status = "gemessen" if jetzt - st["gemessen"] < 86400 else "gerechnet"
            zahl = status in ("gemessen", "gerechnet") and st["ah"] is not None
            mods.append({"ah": round(st["ah"], 2) + 0.0 if zahl else None,
                         "spanne": round(sp, 2) if zahl and sp is not None else None, "status": status,
                         "gemessen": st["gemessen"], "messwert": None if st["messwert"] is None else round(st["messwert"], 2)})
        last = tz["messungen"][-1] if tz["messungen"] else None
        tuerme.append({"turm": int(key), "ah_zelle": ZELL_AH.get(per[0]) if per else None,
                       "spruenge": int(round(tz["lern"]["n"])), "r_min": R_MIN, "r_bereit": R is not None, "r_modul": r_mod,
                       "module": mods, "grund": tz.get("grund"), "skip": dict(tz["skip"]),
                       "letzte_messung": None if last is None else {"t": last["t"], "strom": last["strom"],
                                                                     "zellen": last["zellen"]}})
    return {"tuerme": tuerme}
