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
   **Seltenere Abfragen (ab 1.5.0):** Wer üblicherweise alle 25 bis TAKT_MAX_S Sekunden abfragt, lernt aus Paaren bis zum
   PAAR_FAKTOR-Fachen seines üblichen Abstands. Nach einem Stromsprung gibt die Spannung der Zelle noch nach; je später
   die nächste Abfrage, desto größer schiene der Widerstand: R(Δt) = R(22 s) · (1 + NACHGEBEN · ln(Δt / 22 s)). Das wird je
   Paar herausgerechnet, sonst käme ein weit zurückliegendes Modul zu schlecht weg. Bis PAAR_S ändert sich nichts.
   Über TAKT_MAX_S kommt kein Sprung dazu; den üblichen Abstand (abstand(), ab 1.4.1) zeigt die Karte dann als Grund.
3. **Messen:** Beim Laden (mindestens LADEN_AH) kreuzt jede Zelle die Stufe bei STUFEN mV – die Spannung um
   Strom × Widerstand berichtigt, über MEDIAN_N Abfragen geglättet. Wo eine Zelle die Stufe später kreuzt als der
   Median der Module, ist sie weniger geladen; der Abstand in Ah ist ihr Rückstand, je Modul der Median seiner Zellen.
   Nur bis STROM_MAX_A (bei mehr Strom ungeprüft), nur mit gelerntem Widerstand.
   Eine Stufe zählt nur, wenn alle Module sie kreuzen und jedes vorher mindestens VORLAUF_AH geladen hat (ab 1.6.0): Steht
   ein Modul schon über der Stufe, drückt ein kurzes Entladen die Spannung darunter. Beim Weiterladen kommen dann seine
   Zellen fast gleichzeitig zurück – das ist die Erholung nach dem Entladen und sagt nichts über den Rückstand. Endet die
   Ladung, bevor das leerste Modul durch ist, gibt es ebenfalls keine Messung. Der Vorlauf gilt bis zum ersten Überschreiten
   (ab 1.6.1): Bricht der Strom später ein und fällt die Spannung noch einmal unter die Stufe, liegt die Mitte viel weiter hinten.
4. **Dazwischen fortschreiben:** Ausgleichsminuten des Moduls gegen den Median der Module × AUSGLEICH_MA. Eine neue
   Messung wird mit dem Stand gemittelt (Gewicht nach Spanne). Die Spanne wächst mit den Tagen seit der Messung.
5. **Dauerverlust je Modul lernen (ab 1.4.0):** Verliert ein Modul jeden Tag etwas mehr als die anderen, wächst sein
   Rückstand stetig. Aus den Messungen wird eine Gerade gerechnet: Messwert = Anfang + Verlust × Tage + k × Ausgleich
   (Anfang je Modul und lückenlosem Abschnitt, k = wahrer Ausgleichsstrom / AUSGLEICH_MA, für alle Module gemeinsam).
   k ist nur auf VERLUST_K_SD genau bekannt und wird mitgeschätzt – sonst sähe ein falscher Ausgleichsstrom bei viel
   Ausgleich wie ein Verlust aus. Gilt erst ab VERLUST_N Messungen über VERLUST_TAGE Tage und nur, wenn der Verlust
   mindestens dreimal so groß ist wie seine Unsicherheit; bis dahin rechnet das Fortschreiben wie ohne ihn.

**Modul getauscht (ab 1.6.0):** Mit anderer Modul- oder Zellzahl fängt ein Turm von selbst neu an. Einen Tausch gegen ein
gleiches Modul verrät nichts in den Daten; dafür gibt es die Option „Modul getauscht am“ (``lauf``, ``tausch``).

**Modul ausgebaut (ab 1.6.3):** Der Sensor des letzten Moduls bleibt noch rund zehn Tage im Recorder, bis 1.6.2 gab es so lange kein
Ergebnis. Als Ausbau gilt nur, wenn der Akku selbst seit WEG_S weniger Module meldet und die überzähligen so lange keine Zellwerte haben –
ein Turm, der neu anfängt, verliert alles Gelernte. byd_hvs zählt danach neu durch, darum wird nur ab dem Ausbau gelesen (``_module``).

Geprüft ist das nur an einer HVS (Laden aus dem Netz im Winter, unter 5 A). Reine Funktionen und ein JSON-Zustand;
blockierend (liest die Datenbank), darum im Executor aufrufen.
"""

from __future__ import annotations

import json
import math
from statistics import median

from . import archiv_core as ac

BUENDEL_S = 2.0  # Zeilen eines Turms höchstens so weit auseinander = eine Abfrage
PAAR_S = 25.0  # Sprungpaare: höchstens so weit auseinander …
TAKT_MAX_S, PAAR_FAKTOR = 80.0, 1.25  # … oder bis zum 1,25-Fachen des üblichen Abstands, wenn der höchstens 80 s ist
# Nachgeben der Zelle nach dem Sprung: bestimmt an einer HVS über zehn Monate (22 bis 121 s, jeden Monat gleich auf ±5 %).
# 0,15 bis 0,30 gäben bei 66 s fast dasselbe Ergebnis. An HVM nicht geprüft.
NACHGEBEN, NACHGEBEN_S = 0.235, 22.0
SPRUNG_A = 2.0  # … mit mindestens so viel Stromänderung
SOC_LERNEN = (30.0, 90.0)  # … bei Ladestand von–bis (an den Enden ist die Spannungskurve steil)
HALBWERT_TAGE = 60.0  # alte Sprünge zählen nach so vielen Tagen nur noch halb (Jahreszeit, Alterung)
R_MIN = 100  # so viele Sprünge, bis der Widerstand als gelernt gilt
# Abstand der Abfragen (ab 1.4.1): Median der letzten ABSTAND_N Paare, erst ab ABSTAND_MIN. Nur Paare mit Strom – in Ruhe
# ändern sich die Zellwerte kaum, und der Recorder schreibt dann seltener, als abgefragt wird.
ABSTAND_N, ABSTAND_MIN, ABSTAND_A = 20, 5, 1.0
LADEN_EIN, GEGEN_A, PAUSE_S, LUECKE_S = -0.8, 0.3, 90.0, 180.0  # Ladeabschnitt: Strom ≤ −0,8 A, Pausen ≤ 90 s, kein Entladen > 0,3 A
LADEN_AH = 5.0  # Ladeabschnitt mindestens so viel Ah
STUFEN = (3338.0, 3343.0, 3348.0)  # Stufe beim Laden (mV, berichtigt um Strom × Widerstand)
ZELLEN_MIN = 0.5  # Anteil der Zellen (und je Modul), der die Stufe sauber kreuzen muss
# So viel muss vor der Stufe geladen sein (Median der Module, Ah, HVS). An einer HVS über elf Monate nachgerechnet: Unter etwa
# 0,1 Ah verschwindet der Rückstand fast ganz, darüber wird es schnell besser. 1 Ah ist mit Absicht vorsichtig gewählt; Ladungen
# von unten erreichen die Stufe erst nach mehreren Ah.
VORLAUF_AH = 1.0
STROM_MAX_A = 6.0  # Messung nur bis zu diesem Ladestrom (darüber nicht geprüft)
MEDIAN_N = 5  # gleitender Median über so viele Abfragen
AUSGLEICH_MA = 66.0  # Ausgleichsstrom je Zelle (mA), gemessen an einer HVS
AUSGLEICH_GAP_S = 600.0  # Ausgleichsminuten: Abstand zwischen zwei Abfragen höchstens so viel (wie im Tagesarchiv)
MESS_SD = 0.3  # Streuung einer Messung (Ah, HVS)
SPANNE_START, SPANNE_TAG = 0.45, 0.025  # Spanne (Ah, HVS): direkt nach einer Messung, Zuwachs je Tag
ZU_ALT_TAGE = 42  # länger ohne Messung → keine Zahl
UNBEKANNT_S = 2 * 3600  # Lücke in den Daten über so lange → Stand unbekannt bis zur nächsten Messung
WEG_S = 86400  # ein Modul gilt erst als ausgebaut, wenn es so lange keine Zellwerte hat (und der Akku weniger Module meldet)
LAUF_MAX_S = 20 * 3600  # ein offener Ladeabschnitt, der länger ist, wird verworfen
FENSTER_S = 86400  # so viel wird auf einmal gelesen
RUECKBLICK_S = 10 * 86400  # beim ersten Lauf so weit zurück (Recorder hält meist 10 Tage)
ZELL_AH = {32: 25.0, 16: 54.0}  # Nennkapazität je Zelle nach Zellen je Modul: HVS 2,56 kWh, HVM 2,76 kWh
MESSUNGEN_MAX = 10
# Dauerverlust (Ah/Tag, HVS; ab 1.4.0). Geprüft an einer HVS mit bekanntem Verlust und an erfundenen Verläufen.
VERLUST_N, VERLUST_TAGE = 5, 21.0  # so viele Messungen über so viele Tage, bis er gelten darf
VERLUST_HALBWERT = 120.0  # Tage, nach denen eine Messung nur noch halb zählt
VERLUST_K_SD = 0.14  # Unsicherheit des Ausgleichsstroms (66 ± 9 mA)
VERLUST_K_MIN, VERLUST_K_MAX = 0.5, 1.5  # außerhalb passt die Rechnung nicht zum Ausgleich – dann nichts behaupten
VERLUST_R_SD = 0.5  # schwache Vorgabe, damit die Rechnung immer lösbar ist
VERLUST_SIGMA, VERLUST_NU = 0.15, 6.0  # erwartete Streuung einer Messung und ihr Gewicht (in Messungen)
VERLUST_SYS = 0.008  # kleinste Unsicherheit: über Monate schwankte der Verlust um etwa so viel
VERLUST_SE_MAX = 0.02  # darüber noch „lernt“
VERLUST_Z, VERLUST_Z_AUS = 3.0, 2.0  # gilt ab z × Unsicherheit (geprüft wird bei jeder Messung, 2 wäre zu oft falsch), bleibt bis z_aus
VERLUST_KEINER, VERLUST_Z_KEINER = 0.03, 2.5  # „keiner“ nur, wenn Schätzung + z × Unsicherheit darunter liegt, sonst weiter „lernt“
VERLUST_MAX = 0.3  # mehr ist kein Dauerverlust, sondern ein Fehler – dann nicht anwenden
VERLUST_PUNKTE = 120  # so viele Messungen bleiben gemerkt
VERLUST_LUECKE_AH = 0.1  # so viel unbekannter Ausgleich (Ah) seit der letzten Messung → neuer Abschnitt
SPUR_S, SPUR_MAX_S = 1800, 26 * 3600  # Ausgleichssumme alle SPUR_S merken, so lange zurück (ein offener Ladeabschnitt)
VERSION = 1
# Nach welcher Regel ein Stand gemessen hat (Merker „regel“ je Turm, ab 1.6.0; ältere Stände haben keinen): 2 = mit Vorlauf und allen Modulen
MESSREGEL = 2
# Früher kann kein gespeicherter Stand beginnen: Den Sensor gibt es seit 1.3.0 (11.12.2026), der erste Lauf liest höchstens
# zehn Tage zurück. Für Stände von vor 1.6.0, die ihren Anfang („seit“) nicht kennen.
SEIT_MIN = 1796083200.0  # 2026-12-01 00:00 UTC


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


def abfragen(d: dict, a: float, b: float, zellen: int | None = None) -> tuple[list[dict], float]:
    """Abfragen aus den Rohzeilen: [{t, c (alle Zellen), f (alle Module frisch), i, soc, bal}], dazu der Zeitpunkt, ab dem
    das nächste Fenster lesen muss. Eine Abfrage zählt erst, wenn sie vollständig ist (keine Zeile mehr nach ihr bis b
    innerhalb von BUENDEL_S); sonst beginnt das nächste Fenster bei ihr. ``zellen`` (ab 1.6.0): nur Abfragen mit so vielen
    Zellen – nach einem Tausch gegen Module mit anderer Zellzahl hält der Recorder noch Tage der alten."""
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
        if not cells or (zellen is not None and len(cells) != zellen):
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
    return {"layout": per_modul, "verlust": _verlust_neu(len(per_modul)),
            "lern": {"ab": None, "cursor": None, "prev": None, "num": [0.0] * n, "den": 0.0, "n": 0.0, "t": None, "lang": True},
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


def _abstaende(lern: dict) -> list:
    x = lern.get("abst")  # fehlt in einem Speicher von vor 1.4.1
    if not isinstance(x, list):
        return []
    return [e for e in x if isinstance(e, list) and len(e) == 2 and all(isinstance(v, (int, float)) for v in e)]


def _paar_grenze(abst: list) -> float:
    """So weit dürfen zwei Abfragen für ein Sprungpaar auseinanderliegen – nach dem üblichen Abstand der letzten. Bei
    üblichen 20 s bleibt es bei PAAR_S: Ein Paar über eine ausgefallene Abfrage hinweg zählt weiter nicht."""
    d = [dt for _t, dt in abst[-ABSTAND_N:]]
    ueblich = median(d) if len(d) >= ABSTAND_MIN else 0.0
    return max(PAAR_S, PAAR_FAKTOR * ueblich) if ueblich <= TAKT_MAX_S else PAAR_S


def abstand(tz: dict, seit: float | None = None) -> int | None:
    """Üblicher Abstand der letzten Abfragen (s) oder None, solange zu wenig da ist. ``seit``: nur Paare ab diesem
    Zeitpunkt (das Abfrageintervall wurde geändert – ältere Abstände gelten dann nicht mehr)."""
    d = [dt for t, dt in _abstaende(tz["lern"]) if seit is None or t >= seit]
    return int(round(median(d))) if len(d) >= ABSTAND_MIN else None


def lernen(tz: dict, polls: list[dict]) -> None:
    """Sprungpaare in die Summen (nur Abfragen nach dem Lern-Zeiger – nie doppelt)."""
    lern = tz["lern"]
    prev = lern["prev"]
    abst = _abstaende(lern)
    for p in polls:
        if lern["cursor"] is not None and p["t"] <= lern["cursor"]:
            continue
        if prev is not None and len(prev["c"]) == len(p["c"]):
            dt, di = p["t"] - prev["t"], p["i"] - prev["i"]
            soc = prev["soc"]
            if dt > 0 and max(abs(prev["i"]), abs(p["i"])) >= ABSTAND_A:
                abst.append([round(prev["t"], 1), round(dt, 1)])
            if (dt > 0 and abs(di) >= SPRUNG_A and prev["f"] and p["f"] and soc is not None
                    and SOC_LERNEN[0] <= soc < SOC_LERNEN[1] and (dt <= PAAR_S or dt <= _paar_grenze(abst))):
                _vergessen(lern, p["t"])
                w = di if dt <= PAAR_S else di / (1 + NACHGEBEN * math.log(dt / NACHGEBEN_S))
                lern["num"] = [x + (b - a) * w for x, a, b in zip(lern["num"], prev["c"], p["c"])]
                lern["den"] += di * di
                lern["n"] += 1
        prev = p
        lern["cursor"] = p["t"]
    lern["prev"] = prev
    lern["abst"] = abst[-ABSTAND_N:]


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
    warum nicht: 'kurz' (zu wenig geladen), 'zellen' (Stufe nicht sauber oder zu früh gekreuzt), 'strom' (über STROM_MAX_A)."""
    T = [p["t"] for p in polls]
    pos = geladen(polls)
    if pos[-1] < LADEN_AH:
        return None, "kurz"
    vc = _medfilt([[c + p["i"] * r for c, r in zip(p["c"], R)] for p in polls])
    z = len(R)
    grenzen = [sum(per_modul[:m]) for m in range(len(per_modul) + 1)]
    vorlauf = VORLAUF_AH * ZELL_AH.get(per_modul[0], ZELL_AH[32]) / ZELL_AH[32]
    summe = [[] for _ in range(z)]
    bereich = []
    for thr in STUFEN:
        cr, idx = _kreuzung(vc, pos, thr)
        if sum(1 for x in cr if x is not None) < ZELLEN_MIN * z:
            continue
        mm, erst = [], []
        for m in range(len(per_modul)):
            v = [c for c in range(grenzen[m], grenzen[m + 1]) if cr[c] is not None]
            if len(v) >= ZELLEN_MIN * per_modul[m]:
                mm.append(median(cr[c] for c in v))
                erst.append(median(pos[idx[c][0]] for c in v))  # Vorlauf bis zum ersten Überschreiten, nicht bis zur Mitte
        # nur mit allen Modulen: Lag eines beim Beginn schon über der Stufe, fehlt es im Median, und die übrigen stünden zu gut da.
        # Aus demselben Grund braucht jedes Modul den Vorlauf, nicht nur ihr Median: Ein volleres Modul kann schon darüber liegen und
        # nach einem kurzen Entladen trotzdem kreuzen – dann ist sein Abstand viel zu klein
        if len(mm) < len(per_modul) or min(erst) < vorlauf:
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


# ---------------------------------------------------------------------------------------------------------------------
# Dauerverlust je Modul

def _verlust_neu(m: int) -> dict:
    """b = aufsummierter Ausgleich je Modul (Ah gegen den Median, mit AUSGLEICH_MA), seg = lückenloser Abschnitt,
    extra = unbekannter Ausgleich seit der letzten Messung, t = bis hierher gerechnet, spur = b über die letzten Stunden,
    punkte = Messungen {t, seg, b, y}, erg = letztes Ergebnis."""
    return {"b": [0.0] * m, "seg": 0, "extra": 0.0, "t": None, "spur": [], "punkte": [], "erg": None}


def _verlust_ok(v, m: int) -> bool:
    """Form der Merker wie _verlust_neu (m = Module)?"""
    def zahlen(x, n):
        return isinstance(x, list) and len(x) == n and all(isinstance(y, (int, float)) and math.isfinite(y) for y in x)

    try:
        return bool(isinstance(v, dict) and zahlen(v["b"], m) and zahlen([v["seg"], v["extra"]], 2)
                    and (v["t"] is None or zahlen([v["t"]], 1)) and all(zahlen(s, m + 1) for s in v["spur"])
                    and all(zahlen([p["t"], p["seg"]], 2) and zahlen(p["b"], m) and len(p["y"]) == m
                            and all(y is None or zahlen([y], 1) for y in p["y"]) for p in v["punkte"])
                    and (v["erg"] is None or (zahlen(v["erg"]["r"], m) and zahlen(v["erg"]["sd"], m)
                                              and zahlen([v["erg"]["k"], v["erg"]["n"], v["erg"]["tage"]], 3)
                                              and len(v["erg"]["status"]) == m)))
    except (KeyError, TypeError):
        return False


def _verlust(tz: dict) -> dict:
    """Merker für den Dauerverlust; fehlt er (Stand aus 1.3.x) oder passt er nicht, wird nur er neu angefangen – der
    gelernte Widerstand und der Rückstand bleiben."""
    if not _verlust_ok(tz.get("verlust"), len(tz["layout"])):
        tz["verlust"] = _verlust_neu(len(tz["layout"]))
    return tz["verlust"]


def _bruch(v: dict) -> None:
    v["seg"] += 1
    v["extra"] = 0.0
    v["spur"] = []


def _spur(v: dict) -> None:
    """Ausgleichssumme alle SPUR_S merken (v["t"] = jetzt)."""
    if not v["spur"] or v["t"] - v["spur"][-1][0] >= SPUR_S:
        v["spur"] = [s for s in v["spur"] if s[0] >= v["t"] - SPUR_MAX_S] + [[v["t"]] + [round(x, 4) for x in v["b"]]]


def _b_bei(v: dict, t: float) -> list[float]:
    """Ausgleichssumme zur Zeit t (aus der Spur, dazwischen geradlinig)."""
    vor = None
    for s in v["spur"]:
        if s[0] >= t:
            if vor is None or s[0] <= vor[0]:
                return list(s[1:])
            f = (t - vor[0]) / (s[0] - vor[0])
            return [a + f * (b - a) for a, b in zip(vor[1:], s[1:])]
        vor = s
    if vor is not None and v["t"] is not None and v["t"] > vor[0] and t < v["t"]:
        f = (t - vor[0]) / (v["t"] - vor[0])
        return [a + f * (b - a) for a, b in zip(vor[1:], v["b"])]
    return list(v["b"])


def _loese(a: list[list[float]]) -> list[list[float]]:
    """Kehrmatrix (Gauß-Jordan mit Pivot)."""
    n = len(a)
    m = [list(a[i]) + [1.0 if i == j else 0.0 for j in range(n)] for i in range(n)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(m[r][c]))
        m[c], m[p] = m[p], m[c]
        d = m[c][c]
        m[c] = [x / d for x in m[c]]
        for r in range(n):
            if r != c and m[r][c]:
                f = m[r][c]
                m[r] = [x - f * y for x, y in zip(m[r], m[c])]
    return [z[n:] for z in m]


def verlust_fit(punkte: list[dict], module: int, f: float = 1.0) -> dict | None:
    """Gerade je Modul (r, Ah/Tag, gegen den Median der Module) und gemeinsames k aus den Messpunkten, mit Unsicherheit
    (sd, ohne VERLUST_SYS). Messwerte und Ausgleichssummen haben je Zeitpunkt einen eigenen gemeinsamen Versatz (der Median
    wechselt das Modul) – darum zählen nur die Unterschiede zwischen den Modulen: je Messpunkt wird das Mittel abgezogen."""
    if not punkte:
        return None
    jetzt, n_p = punkte[-1]["t"], module + 1
    gruppen: dict = {}  # Abschnitt und gemessene Module → Punkte
    for p in punkte:
        da = tuple(m for m in range(module) if p["y"][m] is not None)
        if len(da) < 2:
            continue
        my, mb = (sum(p[k][m] for m in da) / len(da) for k in ("y", "b"))
        w = 0.5 ** ((jetzt - p["t"]) / 86400 / VERLUST_HALBWERT)
        gruppen.setdefault((p["seg"], da), []).append((p["t"] / 86400, w, {m: (p["b"][m] - mb, p["y"][m] - my) for m in da}))
    xx = [[0.0] * n_p for _ in range(n_p)]
    xy = [0.0] * n_p
    zeilen = []
    frei = 0  # freie Messwerte: je Punkt und je Anfang einer weniger als Module (Mittel abgezogen)
    for (_seg, da), q in gruppen.items():
        if len(q) < 2:
            continue
        frei += (len(q) - 1) * (len(da) - 1)
        w_sum = sum(w for _t, w, _v in q)
        tm = sum(t * w for t, w, _v in q) / w_sum
        for m in da:
            bm, ym = (sum(v[m][i] * w for _t, w, v in q) / w_sum for i in (0, 1))
            for t, w, v in q:
                dt, db, dy = t - tm, v[m][0] - bm, v[m][1] - ym
                zeilen.append((m, dt, db, dy, w))
                xx[m][m] += w * dt * dt
                xx[m][module] += w * dt * db
                xx[module][m] += w * dt * db
                xx[module][module] += w * db * db
                xy[m] += w * dt * dy
                xy[module] += w * db * dy
    if not zeilen:
        return None
    s0 = (VERLUST_SIGMA * f) ** 2
    s2 = s0
    for _ in range(5):
        a = [[x / s2 for x in z] for z in xx]
        rs = [y / s2 for y in xy]
        for m in range(module):
            a[m][m] += 1 / (VERLUST_R_SD * f) ** 2
        a[module][module] += 1 / VERLUST_K_SD ** 2
        rs[module] += 1.0 / VERLUST_K_SD ** 2
        inv = _loese(a)
        th = [sum(inv[i][j] * rs[j] for j in range(n_p)) for i in range(n_p)]
        ssr = sum(w * (dy - th[m] * dt - th[module] * db) ** 2 for m, dt, db, dy, w in zeilen)
        s2 = (ssr + VERLUST_NU * s0) / (max(0.0, frei - module) + VERLUST_NU)
    # gegen den Median der Module: bei gerader Zahl das Mittel der beiden mittleren
    da = sorted({z[0] for z in zeilen}, key=lambda m: th[m])
    mitte = {da[(len(da) - 1) // 2], da[len(da) // 2]}
    r, sd = [], []
    for m in range(module):
        c = [(1.0 if i == m else 0.0) - (1 / len(mitte) if i in mitte else 0.0) for i in range(module)]
        r.append(sum(x * y for x, y in zip(c, th)))
        sd.append(math.sqrt(max(0.0, sum(c[i] * inv[i][j] * c[j] for i in range(module) for j in range(module)))))
    return {"r": r, "sd": sd, "k": th[module], "k_sd": math.sqrt(max(0.0, inv[module][module]))}


def _verlust_lernen(tz: dict) -> None:
    v = tz["verlust"]
    f, module = _faktor(tz), len(tz["layout"])
    g = verlust_fit(v["punkte"], module, f)
    if g is None:
        v["erg"] = None
        return
    je_seg: dict = {}
    for p in v["punkte"]:
        je_seg.setdefault(p["seg"], []).append(p["t"])
    n = sum(len(x) for x in je_seg.values() if len(x) > 1)
    tage = sum(max(x) - min(x) for x in je_seg.values()) / 86400
    reif = n >= VERLUST_N and tage >= VERLUST_TAGE and VERLUST_K_MIN <= g["k"] <= VERLUST_K_MAX
    alt = v["erg"]["status"] if v["erg"] else [None] * module
    status, sds = [], []
    for m in range(module):
        sd = math.hypot(g["sd"][m], VERLUST_SYS * f)
        sds.append(sd)
        z = VERLUST_Z_AUS if alt[m] == "gelernt" else VERLUST_Z
        if not reif or sd > VERLUST_SE_MAX * f or abs(g["r"][m]) > VERLUST_MAX * f:
            status.append("lernt")
        elif abs(g["r"][m]) > z * sd:
            status.append("gelernt")
        else:  # nicht gefunden heißt nicht ausgeschlossen
            status.append("keiner" if abs(g["r"][m]) + VERLUST_Z_KEINER * sd < VERLUST_KEINER * f else "lernt")
    v["erg"] = {"r": [round(x, 5) for x in g["r"]], "sd": [round(x, 5) for x in sds], "k": round(g["k"], 4),
                "status": status, "n": n, "tage": round(tage, 2)}


def _verlust_anwenden(tz: dict) -> tuple[list[float], float]:
    """Verlust je Modul (Ah/Tag) und k fürs Fortschreiben; solange nichts gelernt ist, 0 und 1 (wie bis 1.3.x)."""
    e = tz["verlust"]["erg"]
    if e is None or "gelernt" not in e["status"]:
        return [0.0] * len(tz["layout"]), 1.0
    return [r if s == "gelernt" else 0.0 for r, s in zip(e["r"], e["status"])], e["k"]


def _auf_median(werte: list) -> list:
    """Gemeinsamen Versatz entfernen: Der Rückstand gilt gegen den Median der Module. Beim Fortschreiben wandert der
    mit (Module gleichen zu verschiedenen Zeiten aus), darum neu beziehen."""
    da = [x for x in werte if x is not None]
    md = median(da) if da else 0.0
    return [None if x is None else x - md for x in werte]


def _bezug(tz: dict) -> None:
    for st, x in zip(tz["mods"], _auf_median([st["ah"] for st in tz["mods"]])):
        st["ah"] = x


def _uebernehmen(tz: dict, mess: dict) -> None:
    v = tz["verlust"]
    b_mess = _b_bei(v, mess["t"])
    r, k = _verlust_anwenden(tz)
    # Die Messung gilt für ihre Zeit; bis zum Stand (v["t"], ein langer Ladeabschnitt wird erst am Ende ausgewertet) den
    # Ausgleich und Verlust dazurechnen – sonst ginge der Ausgleich am Ladeende verloren.
    spaeter = max(0.0, (v["t"] or mess["t"]) - mess["t"]) / 86400 if v["spur"] else 0.0
    dazu = [k * (b1 - b0) + x * spaeter if spaeter else 0.0 for b0, b1, x in zip(b_mess, v["b"], r)]
    if v["punkte"] and v["extra"] > VERLUST_LUECKE_AH * _faktor(tz):
        _bruch(v)
    v["extra"] = 0.0
    v["punkte"] = (v["punkte"] + [{"t": mess["t"], "seg": v["seg"], "b": [round(x, 4) for x in b_mess],
                                   "y": [None if x is None else round(x, 4) for x in mess["ah"]]}])[-VERLUST_PUNKTE:]
    _verlust_lernen(tz)
    _bezug(tz)
    jetzt = _auf_median([None if wert is None else wert + d for wert, d in zip(mess["ah"], dazu)])
    for st, wert, x in zip(tz["mods"], mess["ah"], jetzt):
        if x is None:
            continue
        sp = spanne(tz, st, mess["t"])
        if st["ah"] is None or st["unbekannt"] or sp is None:
            st["ah"] = x
        else:
            sd = MESS_SD * _faktor(tz)
            w = sp * sp / (sp * sp + sd * sd)
            st["ah"] = st["ah"] + w * (x - st["ah"])
        st.update(gemessen=mess["t"], messwert=wert, extra=0.0, unbekannt=False)
    tz["messungen"] = (tz["messungen"] + [mess])[-MESSUNGEN_MAX:]


def _ausgleich(tz: dict, prev: dict, p: dict) -> None:
    """Ausgleich im Abschnitt prev → p fortschreiben (Bits von prev gelten bis p), Lücken in die Spanne bzw. unbekannt."""
    g = p["t"] - prev["t"]
    if g <= 0:
        return
    mods, v = tz["mods"], tz["verlust"]
    if v["t"] is not None and abs(v["t"] - prev["t"]) > 1:
        _bruch(v)  # dazwischen lief eine ältere Fassung (oder der Zeiger wurde zurückgesetzt): Summe nicht lückenlos
    v["t"] = p["t"]
    if g > UNBEKANNT_S:
        for st in mods:
            st["unbekannt"] = st["gemessen"] is not None or st["unbekannt"]
        _bruch(v)
        return
    r, k = _verlust_anwenden(tz)
    for st, x in zip(mods, r):
        if st["ah"] is not None:
            st["ah"] += x * g / 86400
    if g > AUSGLEICH_GAP_S:
        for st in mods:
            st["extra"] += (g - AUSGLEICH_GAP_S) / 3600 * AUSGLEICH_MA / 1000
        v["extra"] += (g - AUSGLEICH_GAP_S) / 3600 * AUSGLEICH_MA / 1000
        g = AUSGLEICH_GAP_S
    h = prev.get("bal")
    per_modul = tz["layout"]
    z = sum(per_modul)
    if not ac.hexok(h):  # nur Nullen = kein Ausgleich; sonst kein Wert: ein Verlust ist dann nicht vom Ausgleich zu trennen
        if isinstance(h, str) and len(h) * 4 >= z and not set(h) - {"0"}:
            _spur(v)
        else:
            v["extra"] += g / 3600 * AUSGLEICH_MA / 1000
        return
    if len(h) * 4 < z:  # zu kurz (z. B. 32 statt 40 Zeichen): nicht verwertbar, wie eine Lücke
        for st in mods:
            st["extra"] += g / 3600 * AUSGLEICH_MA / 1000
        v["extra"] += g / 3600 * AUSGLEICH_MA / 1000
        return
    try:
        bits = ac._bits(h)
    except ValueError:
        v["extra"] += g / 3600 * AUSGLEICH_MA / 1000
        return
    grenzen = [sum(per_modul[:m]) for m in range(len(per_modul) + 1)]
    minuten = [sum(bits[grenzen[m]:grenzen[m + 1]]) / per_modul[m] * g / 60 for m in range(len(per_modul))]
    med = median(minuten)
    for m, (st, x) in enumerate(zip(mods, minuten)):
        v["b"][m] += (x - med) * AUSGLEICH_MA / 60000
        if st["ah"] is not None:
            st["ah"] += k * (x - med) * AUSGLEICH_MA / 60000
    _spur(v)


def messen(tz: dict, polls: list[dict], b: float, R: list[float] | None) -> float | None:
    """Ausgleich fortschreiben und abgeschlossene Ladeabschnitte messen. Gibt den Anfang eines offenen Abschnitts zurück
    (dort muss das nächste Fenster wieder lesen), sonst None."""
    _verlust(tz)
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
    _bezug(tz)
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


def _neu_lernen(tz: dict) -> bool:
    """Stand von vor 1.5.0, der wegen zu seltener Abfragen nichts gelernt hat: einmal von vorn, dann zählen auch die
    letzten Tage aus dem Recorder. Es geht nichts verloren – gemessen wurde ohne gelernten Widerstand noch nie."""
    lern = tz["lern"]
    if lern.get("lang") or tz["messungen"] or lern["n"] >= R_MIN:
        return False
    return not lern["n"] or (abstand(tz) or 0) > PAAR_S


def _neue_regel(tz: dict) -> None:
    """Einmal je Stand von vor 1.6.0: Seine Messungen können falsche Nullen sein. Ohne Trennung sähe der Sprung zur ersten
    richtigen Messung wie ein Dauerverlust aus. Der Rückstand selbst und der gelernte Widerstand bleiben. Kein _bruch():
    Die Ausgleichssumme läuft lückenlos weiter, eine gerade offene Ladung braucht ihre Spur noch."""
    if tz.get("regel") != MESSREGEL:
        if tz["messungen"] and _verlust_ok(tz.get("verlust"), len(tz["layout"])):
            tz["verlust"]["seg"] += 1
        tz["regel"] = MESSREGEL


def _seit(tz: dict) -> float:
    """Ab wann der Stand gelernt hat („seit“, ab 1.6.0); fehlt es, der früheste mögliche Zeitpunkt."""
    s = tz.get("seit")
    return float(s) if isinstance(s, (int, float)) and math.isfinite(s) else SEIT_MIN


def _vor_tausch(tz: dict, tausch: tuple[str, float] | None) -> bool:
    """Steckt im Stand noch etwas von vor dem Modul-Tausch? Wurde für genau diesen Tag schon geprüft („tausch“), nie wieder –
    sonst finge er nach einem Wechsel der Zeitzone noch einmal von vorn an."""
    return tausch is not None and tz.get("tausch") != tausch[0] and _seit(tz) < tausch[1]


def _modulzahl(con, prefix: str, a: float, b: float) -> tuple[int | None, float, float]:
    """Zahl der Module je Turm, die der Akku selbst meldet (byd_hvs, „Modules“), seit wann sie gilt (0 = im Zeitraum immer gleich)
    und seit wann sie belegt ist. Nicht verfügbar zählt nicht. None: kein Wert im Recorder."""
    n, seit, belegt = None, 0.0, 0.0
    for ts, s, _ in ac.rows(con, f"sensor.{prefix}_modules", a, b):
        x = ac.num(s)
        if x is None or not x.is_integer() or x < 1:
            continue
        if int(x) != n:
            seit, belegt = (0.0 if n is None else ts), ts
        n = int(x)
    return n, seit, belegt


def _letzter_wert(con, eid: str, b: float) -> float | None:
    """Wann ein Modul-Sensor zuletzt Zellwerte hatte. Ohne Zellwerte ist sein Zustand „unknown“, nach dem Entfernen leer."""
    z = con.execute("SELECT s.last_updated_ts FROM states s JOIN states_meta m ON s.metadata_id = m.metadata_id WHERE m.entity_id = ? "
                    "AND s.last_updated_ts < ? AND s.state IS NOT NULL AND s.state NOT IN ('unavailable', 'unknown', '') "
                    "ORDER BY s.last_updated_ts DESC LIMIT 1", (ac.echt(con, eid), b)).fetchone()
    return z[0] if z else None


def _module(con, prefix: str, eids: list[str], tz: dict | None, a: float, ende: float) -> tuple[list[str], float]:
    """Module, die der Turm jetzt hat, und ab wann ihre Nummern gelten (ab 1.6.3). HA kennt den Sensor eines ausgebauten Moduls noch
    lange. Gilt das noch keine WEG_S lang, bleibt alles wie vorher."""
    n, seit, belegt = _modulzahl(con, prefix, a, ende)
    schon = isinstance(tz, dict) and len(tz.get("layout") or ()) == n
    if n is None and isinstance(tz, dict):  # nicht (mehr) im Recorder: bei dem bleiben, was schon erkannt ist
        n = len(tz.get("layout") or eids)
    if n is None or n >= len(eids):
        return eids, seit
    weg = [ts for eid in eids[n:] if (ts := _letzter_wert(con, eid, ende)) is not None]
    # Auch die Modulzahl muss WEG_S lang gelten: Nach einer langen Pause von HA fehlen die Zellwerte ohnehin so lange
    if (weg and ende - max(weg) < WEG_S) or (not schon and ende - belegt < WEG_S):
        return eids, seit
    return eids[:n], max([seit] + [ts + BUENDEL_S for ts in weg])


def lauf(con, prefix: str, zustand: dict | None, jetzt: float, stop=None, info: dict | None = None,
         tausch: tuple[str, float] | None = None) -> dict:
    """Alles seit dem letzten Lauf nachholen (beim ersten Mal RUECKBLICK_S zurück, erst lernen, dann messen).

    ``info`` (ab 1.3.1, nicht im Store): gefundene Türme (``tuerme``) und je übersprungenem Turm der Grund (``ohne``:
    ``keine_zellen`` = mindestens ein Modul ohne Zellwerte in der letzten Stunde) – damit die Karte „kein Ergebnis“
    begründen kann, statt nichts zu zeigen.

    ``tausch`` (ab 1.6.0): der Tag, an dem ein Modul getauscht wurde, und Mitternacht danach (Unix-s). Gelesen wird nur ab
    dann. Ein Turm, der noch etwas von davor weiß, fängt einmal von vorn an. Ohne ``tausch`` oder mit einem früheren Tag
    bleibt alles Gelernte."""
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
        eids, ab_modul = _module(con, prefix, eids, z["towers"].get(key), jetzt - RUECKBLICK_S, ende)
        per = _per_modul(con, eids, ende)
        if not per:
            if info is not None:
                info["ohne"][key] = "keine_zellen"
            # Modul ausgebaut: HA führt dessen Sensor noch lange als „nicht verfügbar“. Mit Datum gilt das Alte trotzdem nicht mehr
            if isinstance(z["towers"].get(key), dict) and _vor_tausch(z["towers"][key], tausch):
                del z["towers"][key]
            continue
        tz = z["towers"].get(key)
        if not isinstance(tz, dict) or tz.get("layout") != per or _neu_lernen(tz) or _vor_tausch(tz, tausch):
            tz = neuer_turm(per)
            z["towers"][key] = tz
        tz["lern"]["lang"] = True
        _neue_regel(tz)
        start = max(jetzt - RUECKBLICK_S, ab_modul, tausch[1] if tausch else 0.0)
        # Zwei Merker, die 1.5.5 nicht kennt und stehen lässt: seit = Anfang des Gelernten, tausch = für diesen Tag geprüft
        if tz["lern"]["ab"] is None and tz["mess"]["ab"] is None:  # noch nichts gelesen
            tz["seit"], tz["tausch"] = start, None
        else:
            start = max(start, _seit(tz))
        if tausch:
            tz["tausch"] = tausch[0]
        # 1. lernen (Lese-Position „ab“ = erste noch nicht vollständige Abfrage; der Zeiger verhindert doppelte Paare)
        lern = tz["lern"]
        a = lern["ab"] if lern["ab"] is not None else start
        while a < ende and not (stop is not None and stop.is_set()):
            b = min(a + FENSTER_S, ende)
            polls, weiter = abfragen(lesen(con, prefix, t, eids, a, b, strom), a, b, sum(per))
            if polls and lern["cursor"] is None:  # die erste gelesene Abfrage: Der Recorder reicht oft nicht so weit zurück wie ``start``
                tz["seit"] = max(_seit(tz), polls[0]["t"])
            lernen(tz, polls)
            if weiter <= a:
                break
            a = lern["ab"] = weiter
        # 2. messen und fortschreiben (mit dem Widerstand von jetzt); offener Ladeabschnitt → dort wieder anfangen
        R = widerstand(tz)
        # Stand aus 1.3.x: Messungen sind da, die Merker für den Dauerverlust noch nicht
        nachholen = bool(tz["messungen"]) and not _verlust_ok(tz.get("verlust"), len(per))
        _messlauf(con, prefix, t, eids, strom, tz, R, start, ende, stop)
        if nachholen and not (stop is not None and stop.is_set()):
            # Die letzten Tage noch einmal an einem zweiten Turm rechnen und nur dessen Merker übernehmen – das Lernen
            # fängt so nicht bei null an, der Rückstand bleibt, wie er ist.
            schatten = neuer_turm(per)
            _messlauf(con, prefix, t, eids, strom, schatten, R, start, ende, stop)
            if schatten["mess"]["cursor"] == tz["mess"]["cursor"]:
                tz["verlust"] = schatten["verlust"]
                nachholen = False
        if nachholen:  # nicht bis zum Ende gekommen: beim nächsten Lauf noch einmal versuchen
            tz.pop("verlust", None)
    return z


def _messlauf(con, prefix, t, eids, strom, tz, R, start, ende, stop) -> None:
    m = tz["mess"]
    a = m["resume"] if m["resume"] is not None else (m["ab"] if m["ab"] is not None else start)
    while a < ende and not (stop is not None and stop.is_set()):
        b = min(a + FENSTER_S, ende)
        polls, weiter = abfragen(lesen(con, prefix, t, eids, a, b, strom), a, b, sum(tz["layout"]))
        resume = messen(tz, polls, b, R) if polls else None
        m["ab"] = weiter
        nxt = resume if resume is not None and resume > a else weiter
        if nxt <= a:
            break
        a = nxt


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

def ergebnis(zustand: dict | None, jetzt: float, seit: float | None = None) -> dict | None:
    """Je Turm: Zellen-Ah, Widerstand (Anzahl Sprünge, gelernt?, Module relativ in mΩ) und je Modul Rückstand (Ah),
    Spanne, Status (lernt, wartet, gemessen, gerechnet, zu_alt, unbekannt), gemessen am, Messwert. ``seit``: abstand()."""
    if not gueltig(zustand) or not zustand["towers"]:
        return None
    try:
        return _ergebnis(zustand, jetzt, seit)
    except (KeyError, TypeError, ValueError, IndexError, AttributeError, ZeroDivisionError):
        return None  # Inhalt passt trotz richtiger Form nicht – lieber „kein Wert“ als ein Fehler beim Start


def _ergebnis(zustand: dict, jetzt: float, seit: float | None) -> dict:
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
        v = tz["verlust"] if _verlust_ok(tz.get("verlust"), len(per)) else {}
        e = v.get("erg")
        for m, x in enumerate(mods):
            s = e["status"][m] if e else "lernt"
            x.update(verlust_status=s, verlust=round(e["r"][m], 3) + 0.0 if e and s == "gelernt" else 0.0 if s == "keiner" else None,
                     verlust_sd=round(e["sd"][m], 3) if e and s != "lernt" else None)
        last = tz["messungen"][-1] if tz["messungen"] else None
        tuerme.append({"turm": int(key), "ah_zelle": ZELL_AH.get(per[0]) if per else None,
                       "spruenge": int(round(tz["lern"]["n"])), "r_min": R_MIN, "r_bereit": R is not None, "r_modul": r_mod,
                       "abstand": abstand(tz, seit),
                       "module": mods, "grund": tz.get("grund"), "skip": dict(tz["skip"]),
                       "letzte_messung": None if last is None else {"t": last["t"], "strom": last["strom"],
                                                                     "zellen": last["zellen"]},
                       "verlust_messungen": e["n"] if e else min(1, len(v.get("punkte") or [])),
                       "verlust_tage": round(e["tage"], 1) if e else 0.0,
                       "verlust_grenze": round(VERLUST_KEINER * _faktor(tz), 3),
                       "ausgleich_ma": round(AUSGLEICH_MA * e["k"]) if e and "gelernt" in e["status"] else None})
    return {"tuerme": tuerme}
