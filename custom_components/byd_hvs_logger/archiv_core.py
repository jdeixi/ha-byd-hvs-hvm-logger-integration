"""Tagesarchiv schreiben – AUTOMATISCH ERZEUGT aus archiv/akku_archiv.py des Kartenpakets „HA BYD HVS/HVM Logger“
(tools/bmslog_vendor.py). Nicht von Hand ändern: Änderungen im Paket-Skript machen und neu erzeugen.

In Home Assistant: Ausgaben gehen ins Protokoll (_say), Wartezeiten enden sofort, wenn STOP gesetzt ist (_sleep).
"""
# ruff: noqa
import argparse
import bisect
import json
import math
import os
import re
import sqlite3
import sys
import time
from array import array
from datetime import date, datetime, timedelta

try:
    from zoneinfo import ZoneInfo
except ImportError:  # sehr altes Python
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

VERSION = "1.10.0"
DEFAULT_OUT, DEFAULT_DB = "/config/byd_hvs_logger/archiv", "/config/home-assistant_v2.db"
LOCK = ".akku_archiv.lock"      # Sperrdatei im Archivordner (Skript und Begleit-Integration)
LOCK_MAX_S = 3600               # ältere Sperrdatei gilt als Rest eines abgebrochenen Laufs
B64 ="ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
STEP = 120
IX = 4                          # Stand der Tageskennzahlen im Index (älter → nachrechnen)
FULL_MV, EMPTY_MV = 3640, 2865  # das BMS setzt 100 % bei höchster Zelle ≈ 3,65 V, 1 % bei tiefster Zelle ≈ 2,85 V
NEAR_MV = 3050                  # „fast leer“: Löst vorher eine Entlade-Bremse, kommt die Zelle nie auf EMPTY_MV (ab 1.9.0)
NEAR_WH = 50                    # der Punkt „fast leer“ rückt nach, solange so viel mehr entnommen wird
PAIR_DAYS, PAIR_OTHER = 7, 0.15  # Kapazitäts-Messung: höchstens 7 Tage, Gegenrichtung höchstens 15 %
GAP, BRIDGE = 600, 1800         # Lücken zwischen zwei Abfragen: bis GAP normal, bis BRIDGE nur bei gleicher Leistung (s)
EN_MAX_WH = 15000               # Akku-Zähler: mehr als 15 kWh in einer Stunde gilt als Ausreißer (Stunde → BMS)
EN_MIN_WH = 20                  # zeigt das BMS in einer Stunde weniger, wird die Zählerenergie nach der Zeit verteilt
EN_BAND = (0.5, 2.0)            # Zähler/BMS je Tag und Richtung (ab 1 kWh, nur Tage ohne BMS-Lücken); außerhalb → BMS
EN_WRONG = 0.3                  # mehr als 30 % der Zählerenergie in Stunden, in denen das BMS klar in die andere Richtung
                                # arbeitet → falscher oder vertauschter Zähler, der Tag bleibt beim BMS
EN_CHECK = (0.8, 1.3)           # Prüfung der Einstellung über 30 Tage: Zähler/BMS je Richtung
EN_KEYS = ("es", "ek", "ezq", "ezf", "ein_b", "eout_b")
UNIT_WH = {"Wh": 1.0, "kWh": 1000.0, "MWh": 1000000.0}
UNIT_W = {"kW": 1000.0, "MW": 1000000.0}  # Leistungssensor in HA umgestellt; W oder ohne Einheit bleibt, wie es ist
TZ = None
CONNECT = None                  # andere Lese-Verbindung statt der SQLite-Datei: CONNECT(db) → Objekt wie sqlite3.Connection
                                # (execute mit ?-Platzhaltern, close). Die Begleit-Integration liest so über den Recorder
                                # von HA – SQLite, MariaDB, PostgreSQL, ohne eigene Verbindung zur Datenbank (ab 1.7.0)
DB_ERRORS = (sqlite3.Error,)    # Lesefehler der Datenbank; die Begleit-Integration ergänzt den Fehler ihrer Verbindung


def ha_timezone(db):
    """Zeitzone aus /config/.storage/core.config (neben der Datenbank)."""
    p = os.path.join(os.path.dirname(os.path.abspath(db)), ".storage", "core.config")
    try:
        return json.load(open(p, encoding="utf-8"))["data"]["time_zone"]
    except (OSError, ValueError, KeyError):
        return None


def enc(cells):
    out = []
    for v in cells:
        x = max(0, min(4095, int(round(v)) - 2000))
        out.append(B64[x >> 6] + B64[x & 63])
    return "".join(out)


def dec(s):
    """Umkehrung von enc(): je Zelle 2 Zeichen Base64url → mV."""
    return [B64.index(s[i]) * 64 + B64.index(s[i + 1]) + 2000 for i in range(0, len(s) - 1, 2)]


def enc_dev(values):
    """Abweichungen (mV, −2048…+2047) je Zelle als 2 Zeichen Base64url (Wert + 2048)."""
    out = []
    for v in values:
        x = max(0, min(4095, int(round(v)) + 2048))
        out.append(B64[x >> 6] + B64[x & 63])
    return "".join(out)


def module_summary(o):
    """Kennzahl je Modul zum Zeitpunkt des tiefsten Ladestands (dort zeigen sich schwache Module/Zellen):
    Ø und tiefste Zelle des Moduls minus Median aller Zellen des Turms (mV), dazu je Zelle die Abweichung vom
    Turm-Median (cd, je Turm ein Text, siehe enc_dev). None, wenn es nicht geht."""
    socs, cvs = o.get("soc") or [], o.get("cv") or []
    best = None
    for i, soc in enumerate(socs):
        if soc is None or i >= len(cvs) or not cvs[i]:
            continue
        if best is None or soc < socs[best]:
            best = i
    if best is None:
        return None
    try:
        cells = dec(cvs[best])
    except ValueError:
        return None
    per0 = int(o.get("per") or 0)
    towers = o.get("towers") or [{"t": 1, "modules": len(cells) // per0 if per0 else 0, "per": per0}]
    md, ml, cd, pos = [], [], [], 0
    for tw in towers:
        per, nm = int(tw.get("per") or per0 or 0), int(tw.get("modules") or 0)
        if per <= 0 or nm <= 0 or len(cells) < pos + per * nm:
            return None
        tc = cells[pos:pos + per * nm]
        pos += per * nm
        c = sorted(tc)
        n = len(c)
        med = c[n // 2] if n % 2 else (c[n // 2 - 1] + c[n // 2]) / 2
        md.append([int(round(sum(tc[m * per:(m + 1) * per]) / per - med)) for m in range(nm)])
        ml.append([int(round(min(tc[m * per:(m + 1) * per]) - med)) for m in range(nm)])
        cd.append(enc_dev([v - med for v in tc]))
    return {"msoc": round(socs[best], 1), "mt": int(o["t0"] + o["dt"][best]), "md": md, "ml": ml, "cd": cd}


def _bits(h):
    """Ausgleich als Hex wie byd_hvs (16-Bit-Worte, höchstes Byte zuerst; Bit b des Worts w = Zelle 16·w + b + 1)
    → 0/1 je Zelle. Bis 1.6.0 von links gelesen („Zeichen 0 = Zellen 1–4“): je 16 Zellen gespiegelt. Für die Summen je
    Modul (bm/bn) war das gleich, solange ein Modul 16 oder 32 Zellen hat."""
    out = []
    for i in range(0, len(h), 4):
        v = int(h[i:i + 4].ljust(4, "0"), 16)
        out += [(v >> b) & 1 for b in range(16)]
    return out


def bal_flip(h):
    """Ausgleich aus der alten Schreibweise importierter Logger-Tage (Zeichen 0 = Zellen 1–4, höchstes Bit = niedrigste
    Zelle) in die von byd_hvs: je 16 Bit die Reihenfolge umdrehen; mehrere Türme („|“) einzeln. Zweimal = unverändert.
    Was kein Hex ist, bleibt, wie es ist."""
    out = []
    for part in str(h or "").split("|"):
        try:
            out.append("".join("%04x" % int(format(int(part[i:i + 4].ljust(4, "0"), 16), "016b")[::-1], 2)
                               for i in range(0, len(part), 4)))
        except ValueError:
            out.append(part)
    return "|".join(out)


def day_metrics(o, ch=None):
    """Energie, Kapazitäts-Anker und Ausgleich eines Tages (aus der Tagesdatei), für „Verlauf & Bericht“.
    ch: Stundenwerte der Akku-Zähler {"in": {Stunde: Wh}, "out": {…}} (load_counters) – dann kommt die Energie aus den
    Zählern, innerhalb der Stunde nach dem Leistungsverlauf des BMS verteilt (zusätzlicher Schlüssel zq = Anteil der
    Stunden des Tages mit beiden Zählerwerten, %).

    ein/eout   geladen/entladen (Wh); ecv = Anteil des Tages mit Leistungswerten (%), gs = Änderung des Ladestands
               in Lücken ohne Leistungswerte (Punkte) – dann fehlt dort Energie
    kd/ks      Entladeenergie (Wh) und SOC-Punkte dabei, nur im mittleren Bereich 30–95 % ohne Sprünge – daraus die
               kWh je 100 %, mit denen das BMS rechnet
    an         Anker [[t, "v"|"l", ein bis dahin, eout bis dahin, soc]]: v = voll (höchste Zelle ≥ FULL_MV oder
               SOC ≥ 99,5 %), l = leer (tiefste Zelle ≤ EMPTY_MV bei SOC < 30 % oder SOC ≤ 2 %). Dort setzt das BMS
               seinen Ladestand auf 100 % bzw. 1 % – die Energie zwischen zwei Ankern ist die tatsächlich nutzbare.
    af         Punkte „fast leer“ [[t, ein bis dahin, eout bis dahin, soc]] (ab 1.9.0): Die tiefste Zelle kam bei SOC < 30 % auf
               ≤ NEAR_MV; der Punkt liegt dort, wo danach am wenigsten im Akku war (auf NEAR_WH genau) – eine kurze Lastspitze setzt
               ihn so nicht zu früh. Für die ungefähren Messungen (kf); mit den Ankern in an haben sie nichts zu tun
    bm/bn      je Turm und Modul: Ausgleich in Minuten je Zelle (Ø) und Zahl der Zellen, die ausgeglichen wurden
    """
    dts, soc, p, lo, cv, bal = o["dt"], o["soc"], o["p"], o["lo"], o["cv"], o.get("bal") or []
    n = len(dts)
    per0 = int(o.get("per") or 0)
    towers = o.get("towers") or [{"t": 1, "modules": int(o.get("cells") or 0) // per0 if per0 else 0, "per": per0}]
    ein = eout = kd = ks = gs = 0.0
    cov = 0
    an, af = [], []
    arm_v = arm_l = arm_f = True
    prev_v = prev_l = prev_f = low = None

    def is_full(i):
        s = soc[i]
        if s is not None and s >= 99.5:
            return True
        if s is None or s < 70 or not cv[i]:
            return False
        try:
            return max(dec(cv[i])) >= FULL_MV
        except ValueError:
            return False

    def is_empty(i):
        s = soc[i]
        return s is not None and (s <= 2 or (s < 30 and lo[i] is not None and lo[i] <= EMPTY_MV))

    def is_near(i):
        s = soc[i]
        return s is not None and s < 30 and lo[i] is not None and lo[i] <= NEAR_MV

    E = [None] * n  # Energie je Abfrage-Abstand laut BMS (Wh, + = entladen)
    for i in range(1, n):
        g, pp, pn = dts[i] - dts[i - 1], p[i - 1], p[i]
        if 0 < g <= GAP and pp is not None:
            E[i] = pp * g / 3600.0
        elif GAP < g <= BRIDGE and pp is not None and pn is not None and abs(pn - pp) <= max(300, 0.35 * abs(pp)):
            E[i] = (pp + pn) / 2 * g / 3600.0  # Lücke bei gleichmäßiger Leistung überbrücken (z. B. Neustart)
    CI = [0.0 if e is None or e > 0 else -e for e in E]  # geladen je Abstand
    CO = [e if e is not None and e > 0 else 0.0 for e in E]  # entladen je Abstand
    extra, zq, zw = [], None, None  # Zählerenergie in Stunden ohne BMS-Werte: (Zeit, geladen, entladen)
    if ch is not None:
        extra, zq, zw = _counter_energy(o, ch, E, CI, CO)
    xi = 0
    for i in range(n):
        if i:
            g, pp, pn = dts[i] - dts[i - 1], p[i - 1], p[i]
            s0, s1 = soc[i - 1], soc[i]
            if E[i] is not None:
                cov += g
                eout += CO[i]
                ein += CI[i]
                if (g <= 300 and pp > 100 and pn is not None and pn > 100 and s0 is not None and s1 is not None
                        and s1 >= 30 and s0 <= 95 and 0 <= s0 - s1 <= 3):
                    kd += CO[i]
                    ks += s0 - s1
            elif s0 is not None and s1 is not None:
                gs += abs(s1 - s0)  # Ladestand hat sich in einer nicht überbrückten Lücke geändert
        while xi < len(extra) and extra[xi][0] <= o["t0"] + dts[i]:
            ein += extra[xi][1]
            eout += extra[xi][2]
            xi += 1
        s = soc[i]
        if s is not None:
            if s < 70:
                arm_v = True
            if s > 30:
                arm_l = arm_f = True
        f, m, w = is_full(i), is_empty(i), is_near(i)
        # nur am Übergang (nicht am Tagesbeginn mitten in einem vollen bzw. leeren Abschnitt)
        if f and prev_v is False and arm_v:
            an.append([int(o["t0"] + dts[i]), "v", int(round(ein)), int(round(eout)), s])
            arm_v = False
        if m and prev_l is False and arm_l:
            an.append([int(o["t0"] + dts[i]), "l", int(round(ein)), int(round(eout)), s])
            arm_l = False
        if w and prev_f is False and arm_f:
            af.append(None)
            arm_f, low = False, None
        if af and not arm_f and s is not None and (low is None or eout - ein >= low + NEAR_WH):
            af[-1], low = [int(o["t0"] + dts[i]), int(round(ein)), int(round(eout)), s], eout - ein
        prev_v, prev_l, prev_f = f, m, w
    mins = [[0.0] * (int(tw.get("modules") or 0) * int(tw.get("per") or per0 or 0)) for tw in towers]
    for i in range(min(n, len(bal))):
        b = bal[i]
        if not b:
            continue
        g = (dts[i + 1] - dts[i]) if i + 1 < n else (dts[i] - dts[i - 1] if i else 0)
        g = min(max(g, 0), GAP)
        for ti, h in enumerate((b.split("|") if len(towers) > 1 else [b])[:len(towers)]):
            if not h or set(h) <= {"0"}:
                continue
            try:
                bb = _bits(h)
            except ValueError:
                continue
            row = mins[ti]
            for c in range(min(len(row), len(bb))):
                if bb[c]:
                    row[c] += g / 60.0
    bm, bn = [], []
    for ti, tw in enumerate(towers):
        per, nm, row = int(tw.get("per") or per0 or 0), int(tw.get("modules") or 0), mins[ti]
        if per <= 0:
            bm.append([]); bn.append([])
            continue
        bm.append([round(sum(row[k * per:(k + 1) * per]) / per, 1) for k in range(nm)])
        bn.append([sum(1 for x in row[k * per:(k + 1) * per] if x > 0) for k in range(nm)])
    for x in extra[xi:]:
        ein += x[1]
        eout += x[2]
    res = {"ix": IX, "ein": int(round(ein)), "eout": int(round(eout)), "ecv": int(round(100 * cov / 86400)), "gs": round(gs, 1),
           "kd": int(round(kd)), "ks": round(ks, 1), "an": an, "af": af, "bm": bm, "bn": bn}
    if zq is not None:
        res["zq"], res["zw"] = zq, zw
    return res


def _counter_energy(o, ch, E, CI, CO):
    """Zählerenergie je Stunde auf die Abfrage-Abstände der Stunde verteilen (CI/CO werden ersetzt): nach dem
    Leistungsverlauf des BMS, zeigt das BMS in dieser Richtung < EN_MIN_WH, gleichmäßig nach der Zeit. Stunden ohne
    Zählerwert behalten die BMS-Werte; Stunden ohne BMS-Abstände kommen als eigene Posten dazu.
    Ergebnis: (zusätzliche Posten [(Zeit, geladen, entladen)], Anteil Stunden mit beiden Zählerwerten in %,
    [Wh geladen in Entlade-Stunden, Wh geladen gesamt, Wh entladen in Lade-Stunden, Wh entladen gesamt] laut Zähler)."""
    dts, t0 = o["dt"], o["t0"]
    a, b = day_bounds(date.fromisoformat(o["day"]))
    a, b = int(round(a)), int(round(b))
    by_h = {}
    for i in range(1, len(dts)):
        if E[i] is not None:
            by_h.setdefault(int((t0 + dts[i - 1]) // 3600) * 3600, []).append(i)
    extra, both, hours, wrong = [], 0, 0, [0.0, 0.0, 0.0, 0.0]
    h = -(-a // 3600) * 3600  # nur Stunden ganz im Tag (bei Zeitzonen mit halben Stunden bleiben die Ränder beim BMS)
    while h + 3600 <= b:
        hours += 1
        idxs = by_h.get(h, [])
        cin, cout = ch["in"].get(h), ch["out"].get(h)
        both += cin is not None and cout is not None
        b_in, b_out = sum(CI[i] for i in idxs), sum(CO[i] for i in idxs)  # BMS, vor dem Ersetzen
        if cin is not None:
            wrong[1] += cin
            wrong[0] += cin if b_out >= 100 and b_out > 3 * b_in else 0.0
        if cout is not None:
            wrong[3] += cout
            wrong[2] += cout if b_in >= 100 and b_in > 3 * b_out else 0.0
        add_in = add_out = 0.0
        for C, arr in ((cin, CI), (cout, CO)):
            if C is None:
                continue
            B = sum(arr[i] for i in idxs)
            if B >= EN_MIN_WH:
                for i in idxs:
                    arr[i] = arr[i] * C / B
            elif idxs:
                dur = sum(dts[i] - dts[i - 1] for i in idxs) or 1
                for i in idxs:
                    arr[i] = C * (dts[i] - dts[i - 1]) / dur
            elif arr is CI:
                add_in = C
            else:
                add_out = C
        if add_in or add_out:
            extra.append((h + 3600, add_in, add_out))
        h += 3600
    return extra, (int(round(100 * both / hours)) if hours else 0), wrong


def _wrong(zw):
    """Anteil der Zählerenergie in Stunden der Gegenrichtung (geladen, entladen); None bei < 500 Wh."""
    return [zw[0] / zw[1] if zw[1] >= 500 else None, zw[2] / zw[3] if zw[3] >= 500 else None]


def _metrics(o, ch=None, ek=None):
    """Kennzahlen eines Tages. Mit Zählern (ch, ek): Energie vom Zähler. Der Tag bleibt beim BMS (ezf = Zähler/BMS),
    wenn ein Zähler zu oft in Stunden der Gegenrichtung zählt (EN_WRONG: falscher oder vertauschter Zähler) oder – nur
    an Tagen ohne BMS-Lücken – das Verhältnis außerhalb EN_BAND liegt. An Tagen mit Lücken fehlt dem BMS Energie, der
    Zähler hat sie (dort ist er gerade nützlich)."""
    try:
        m = day_metrics(o)
        if ch is None:
            return m
        w = day_metrics(o, ch)
        zq, zw = w.pop("zq", 0), w.pop("zw", None)
        if not zq:
            return {**m, "es": "bms", "ek": ek, "ezq": 0}
        r = [w[k] / m[k] if m[k] else None for k in ("ein", "eout")]
        full = m.get("ecv", 0) >= 90 and m.get("gs", 0) <= 2
        if (any(x is not None and x > EN_WRONG for x in _wrong(zw))
                or full and any(m[k] >= 1000 and not EN_BAND[0] <= x <= EN_BAND[1] for k, x in zip(("ein", "eout"), r))):
            return {**m, "es": "bms", "ek": ek, "ezq": zq, "ezf": [round(x, 3) if x is not None else None for x in r]}
        return {**w, "es": "wr", "ek": ek, "ezq": zq, "ein_b": m["ein"], "eout_b": m["eout"]}
    except (KeyError, IndexError, TypeError, ValueError, ZeroDivisionError):
        return {"ix": IX, **({"ek": ek} if ek else {})}


def load_counters(con, energy, t_from, t_to):
    """Stundenwerte zweier Akku-Energiezähler (geladen, entladen) aus der Langzeitstatistik von HA, nur lesend:
    {"in": {Stunde (Unix-s): Wh}, "out": {…}}. Nur Stunden, deren Vorstunde auch da ist (sonst steckt eine Lücke darin)
    und mit 0 ≤ Wh ≤ EN_MAX_WH (Ausreißer bleiben beim BMS). Fehler (keine Statistik, Einheit) als SystemExit."""
    out = {}
    for key, eid in zip(("in", "out"), energy):
        m = con.execute("SELECT id, unit_of_measurement, has_sum FROM statistics_meta WHERE statistic_id = ?", (eid,)).fetchone()
        if not m:
            sys.exit(f"Keine Langzeitstatistik für {eid} – einen Energiezähler (state_class total_increasing) wählen.")
        if not m[2]:
            sys.exit(f"{eid} hat keine Summen in der Langzeitstatistik – einen Energiezähler (total_increasing) wählen.")
        k = UNIT_WH.get(m[1])
        if k is None:
            sys.exit(f"{eid}: Einheit {m[1]!r} unbekannt (erwartet Wh, kWh oder MWh).")
        rows = con.execute("SELECT start_ts, sum FROM statistics WHERE metadata_id = ? AND start_ts >= ? AND start_ts < ? "
                           "ORDER BY start_ts", (m[0], t_from - 3600, t_to)).fetchall()
        hours, prev = {}, None
        for ts, s in rows:
            ts = int(round(ts))
            if prev is not None and ts - prev[0] == 3600 and s is not None and prev[1] is not None and ts >= t_from:
                d = (s - prev[1]) * k
                if 0 <= d <= EN_MAX_WH:
                    hours[ts] = d
            prev = (ts, s)
        out[key] = hours
    return out


def capacity_pairs(idx):
    """Messungen der nutzbaren Kapazität aus den Ankern: Energie von leer bis voll (geladen) bzw. von voll bis leer
    (entnommen), über höchstens PAIR_DAYS Tage, alle Tage dazwischen vollständig (ecv ≥ 90 %, gs ≤ 2) und kaum
    Energie in der Gegenrichtung (≤ PAIR_OTHER), nie über einen Aus- oder Einbau von Modulen hinweg. Ergebnis am Tag des zweiten Ankers:
    km = [{a, b (Unix-s), k ("l" = leer→voll, "v" = voll→leer), e (netto Wh), x (Gegenrichtung Wh), sa, sb (SOC)}].
    kf (ab 1.9.0) = ungefähre Messungen, gleich aufgebaut: „leer“ ist dort nur fast leer (af). Das letzte Stück fehlt, sie fallen
    etwas zu klein aus. Nur, wo es zu diesem „voll“ in dieser Richtung keine genaue Messung gibt.
    Gibt True zurück, wenn sich etwas geändert hat."""
    days = sorted(d for d, e in idx.items() if e.get("ix") == IX and "ein" in e)
    cin = cout = 0.0
    anchors, near, ok_days, af_days = [], [], set(), set()
    for day in days:
        e = idx[day]
        for a in e.get("an") or []:
            anchors.append((a[0], a[1], cin + a[2], cout + a[3], day, a[4]))
        for a in e.get("af") or []:
            near.append((a[0], "f", cin + a[1], cout + a[2], day, a[3]))
        cin += e["ein"]
        cout += e["eout"]
        if e.get("ecv", 0) >= 90 and e.get("gs", 0) <= 2:
            ok_days.add(day)
            if "af" in e:
                af_days.add(day)
    form = {day: [len(m) for m in idx[day].get("bm") or []] for day in days}  # Module je Turm

    def pairs(points, ok):
        for x, y in zip(points, points[1:]):
            if (x[1] == "v") == (y[1] == "v"):
                continue
            d0, d1 = date.fromisoformat(x[4]), date.fromisoformat(y[4])
            if (d1 - d0).days > PAIR_DAYS or not all((d0 + timedelta(days=k)).isoformat() in ok for k in range((d1 - d0).days + 1)):
                continue
            if form[x[4]] and form[y[4]] and form[x[4]] != form[y[4]]:
                continue  # dazwischen kam ein Modul weg oder dazu: Die Energie passt zu keiner der beiden Größen
            ein, eout = y[2] - x[2], y[3] - x[3]
            main, other = (eout, ein) if x[1] == "v" else (ein, eout)
            if main <= 0 or other > PAIR_OTHER * main:
                continue
            yield x, y, {"a": x[0], "b": y[0], "k": "v" if x[1] == "v" else "l", "e": int(round(main - other)),
                         "x": int(round(other)), "sa": x[5], "sb": y[5]}

    res, exact = {"km": {}, "kf": {}}, set()
    for x, y, r in pairs(anchors, ok_days):
        res["km"].setdefault(y[4], []).append(r)
        exact.add((r["k"], r["a"] if r["k"] == "v" else r["b"]))
    for x, y, r in pairs(sorted(anchors + near, key=lambda a: a[0]), af_days) if near else ():
        if "f" in (x[1], y[1]) and (r["k"], r["a"] if r["k"] == "v" else r["b"]) not in exact:
            res["kf"].setdefault(y[4], []).append(r)
    changed = False
    for day in days:
        for key, found in res.items():
            new = found.get(day)
            if idx[day].get(key) != new:
                if new:
                    idx[day][key] = new
                else:
                    idx[day].pop(key, None)
                changed = True
    return changed


def _near(e, o, ch, ek):
    """Punkte „fast leer“ für einen fertig gerechneten Tag nachtragen (Archiv vor 1.9.0). Sonst ändert sich an ihm nichts: Passt die
    Energie nicht mehr zu der im Index (z. B. fehlen die alten Zählerwerte), bleibt es ohne Punkte."""
    met = _metrics(o, ch, ek) if o else {}
    same = "ein" in met and met.get("es") == e.get("es") and all(abs(met[k] - e[k]) <= max(20, 0.01 * e[k]) for k in ("ein", "eout"))
    return met["af"] if same else []


def backfill(out_dir, idx, budget=25.0, ch=None, ek=None):
    """Ältere Tage ohne aktuelle Kennzahlen (Modul-Abstand, Energie, Ausgleich) aus den Tagesdateien nachrechnen,
    höchstens budget Sekunden je Lauf. Mit Akku-Zählern (ch, ek) auch alle Tage, die noch nicht mit genau diesen
    Zählern gerechnet sind; ohne Zähler die Tage, die noch Zählerwerte tragen (zurück auf das BMS)."""
    start, n = time.time(), 0
    for day in sorted(idx, reverse=True):  # neueste zuerst – die braucht die Karte zuerst
        e = idx[day]
        ready = e.get("ix") == IX and e.get("ek") == ek
        if ready and ("af" in e or "ein" not in e):
            continue
        if time.time() - start > budget:
            break
        path = os.path.join(out_dir, day.replace("-", "") + ".json")
        try:
            o = json.load(open(path))
        except (OSError, ValueError):
            o = None
        if ready:
            e["af"] = _near(e, o, ch, ek)
            n += 1
            continue
        summ = met = None
        if o:
            try:
                summ = module_summary(o)
            except (KeyError, IndexError, TypeError, ValueError):
                summ = None
            met = _metrics(o, ch, ek)
        if summ or "md" not in e:
            e.update(summ or {"md": None})  # None = nicht möglich, nicht jedes Mal neu versuchen
        for k in EN_KEYS:
            e.pop(k, None)
        e.update(met or {"ix": IX, **({"ek": ek} if ek else {})})
        if e.get("fehlt"):
            _merken(e, e["fehlt"])
        n += 1
    return n


def day_bounds(d):
    if TZ:
        a = datetime(d.year, d.month, d.day, tzinfo=TZ)
        n = d + timedelta(days=1)
        b = datetime(n.year, n.month, n.day, tzinfo=TZ)  # über die Zeitumstellung: Mitternacht des Folgetags neu bilden
    else:
        a = datetime(d.year, d.month, d.day).astimezone()
        b = (a + timedelta(days=1)).replace(hour=0, minute=0, second=0)
    return a.timestamp(), b.timestamp()


def connect(db):
    """Nur lesende Verbindung zur Datenbank von HA (siehe CONNECT)."""
    if CONNECT is not None:
        return CONNECT(db)
    # Begleit-Integration: nur über den Recorder von HA (archiv_reader setzt CONNECT), nie die Datei direkt
    raise SystemExit("Datenbank nicht lesbar (keine Verbindung zum Recorder von Home Assistant)")


def echt(con, eid):
    """Die Entitäts-ID, unter der dieser Sensor in der Datenbank steht. Alles hier rechnet mit den üblichen Namen von byd_hvs
    (sensor.<prefix>_…). Heißen sie in HA anders, gibt die Begleit-Integration der Verbindung eine Zuordnung mit:
    con.namen = {üblicher Name: echte ID} (ab 1.10.0). Die echte ID kann die Seriennummer enthalten: nie ausgeben."""
    return (getattr(con, "namen", None) or {}).get(eid, eid)


def discover(con, prefix):
    """Türme/Module aus states_meta: {t: [entity_id Modul 1, 2, …]} – mit den üblichen Namen, siehe echt()"""
    rx = re.compile(rf"^sensor\.{re.escape(prefix)}_tower_(\d+)_module_(\d+)$")
    found = {}
    eids = [eid for (eid,) in con.execute("SELECT entity_id FROM states_meta WHERE entity_id LIKE ?", (f"sensor.{prefix}_tower_%_module_%",))]
    eids += [eid for eid, ist in (getattr(con, "namen", None) or {}).items()
             if rx.match(eid) and con.execute("SELECT 1 FROM states_meta WHERE entity_id = ?", (ist,)).fetchone()]
    for eid in eids:
        m = rx.match(eid)
        if m:
            found.setdefault(int(m.group(1)), {})[int(m.group(2))] = eid
    return {t: [mods[k] for k in sorted(mods)] for t, mods in sorted(found.items())}


def _lesbar(con, eid, a, b):
    """Gab es an dem Tag [a, b) einen lesbaren Zustand dieses Sensors? Auch einer von vorher zählt, solange er noch gilt."""
    m = con.execute("SELECT metadata_id FROM states_meta WHERE entity_id = ?", (echt(con, eid),)).fetchone()
    z = con.execute("SELECT state FROM states WHERE metadata_id = ? AND last_updated_ts < ? ORDER BY last_updated_ts DESC LIMIT 1",
                    (m[0], b)).fetchone() if m else None
    if not z or z[0] not in LOGS_BAD:
        return bool(z)
    return bool(con.execute("SELECT 1 FROM states WHERE metadata_id = ? AND last_updated_ts >= ? AND last_updated_ts < ? AND state IS NOT NULL "
                            "AND state NOT IN ('unavailable', 'unknown', '') LIMIT 1", (m[0], a, b)).fetchone())


MUSS = ("state_of_charge", "power")  # ohne Ladestand oder Leistung ist ein Tag im Archiv unvollständig (ab 1.10.0)
WORT = {"state_of_charge": "Ladestand", "power": "Leistung"}


def ohne_werte(con, prefix, a, b, stand=None):
    """Welche Sensoren aus MUSS am Tag [a, b) keinen einzigen Wert haben, obwohl es Zellwerte gibt: in byd_hvs deaktiviert oder in
    HA umbenannt. stand: {üblicher Name: (Zustand jetzt, …)} aus HA. Was dort einen Wert hat, fehlt nicht: HA löscht nach der
    Aufbewahrungszeit auch den letzten Stand eines Sensors, der sich seither nicht geändert hat (Akku im Winter in Ruhe). Das Skript
    hat keinen stand: Dort zählt es nur, wenn es den Ladestand unter einem anderen Namen gibt."""
    weg = [n for n in MUSS if not _lesbar(con, f"sensor.{prefix}_{n}", a, b)]
    if stand is not None:
        return [n for n in weg if num((stand.get(f"sensor.{prefix}_{n}") or (None,))[0]) is None]
    return weg if "state_of_charge" in weg and con.execute(
        "SELECT 1 FROM states_meta WHERE entity_id LIKE ? AND entity_id != ? LIMIT 1",
        (f"sensor.%{prefix}%state_of_charge%", f"sensor.{prefix}_state_of_charge")).fetchone() else []


def _luecke(e):
    """Was diesem Tag im Index fehlt ([] = nichts). Bis 1.9.0 stand es nicht dabei, zu erkennen an Ladestand bzw. Leistung ganz ohne Werte."""
    return e.get("fehlt") or [n for n, x in (("state_of_charge", e.get("socMin") is None), ("power", e.get("ecv") == 0)) if x]


def _merken(e, fehlt):
    """Im Index festhalten, was fehlt. Ohne Leistung gibt es keine Energie vom BMS: „0 Wh“ wäre falsch."""
    e.pop("fehlt", None)
    e["complete"] = not fehlt
    if fehlt:
        e["fehlt"] = list(fehlt)
        if "power" in fehlt and e.get("es") != "wr":
            for k in ("ein", "eout", "kd", "ks"):
                e.pop(k, None)


def layout_tag(con, layout, a, b):
    """Türme und Module, die es am Tag [a, b) gab. HA führt den Sensor eines ausgebauten Moduls noch lange als „nicht
    verfügbar“ – bis 1.8.1 fehlten dadurch ab dem zweiten Tag alle Tage. Weg fällt nur, was am Ende der Zählung steht und den
    ganzen Tag keinen lesbaren Zustand hatte: das letzte Modul eines Turms, der letzte Turm (nach einem Ausbau zählt byd_hvs neu
    durch). Alles andere ist ein Ausfall und bleibt drin: eine Lücke mittendrin, oder wenn gar kein Modul Werte hat."""
    out = {t: list(eids) for t, eids in sorted(layout.items())}
    for eids in out.values():
        while eids and not _lesbar(con, eids[-1], a, b):
            eids.pop()
    while out and not out[max(out)]:
        del out[max(out)]
    return out if out and all(out.values()) else layout


def rows(con, eid, a, b, attrs=False):
    """Zeilen eines Sensors im Zeitraum [a, b) plus die letzte davor (für Treppenwerte am Tagesbeginn)."""
    m = con.execute("SELECT metadata_id FROM states_meta WHERE entity_id = ?", (echt(con, eid),)).fetchone()
    if not m:
        return []
    sel = ("SELECT s.last_updated_ts, s.state, a.shared_attrs FROM states s LEFT JOIN state_attributes a "
           "ON s.attributes_id = a.attributes_id" if attrs else "SELECT s.last_updated_ts, s.state, NULL FROM states s")
    before = con.execute(sel + " WHERE s.metadata_id = ? AND s.last_updated_ts < ? ORDER BY s.last_updated_ts DESC LIMIT 1", (m[0], a)).fetchall()
    within = con.execute(sel + " WHERE s.metadata_id = ? AND s.last_updated_ts >= ? AND s.last_updated_ts < ? ORDER BY s.last_updated_ts", (m[0], a, b)).fetchall()
    return [tuple(r) for r in before] + [tuple(r) for r in within]


def num(s):
    """Zahl oder None. „nan“ und „inf“ sind keine Messwerte (ab 1.10.0; vorher brach ein einziges „nan“ den ganzen Lauf ab)."""
    try:
        x = float(s)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def leistung_w(state, unit):
    """Zustand des Leistungssensors in W. byd_hvs liefert W, die Einheit lässt sich in HA aber umstellen (kW, MW). In W
    und ohne Einheit bleibt der Zustand genau der Text, der er war; ebenso, was keine Zahl ist (nicht verfügbar)."""
    k = UNIT_W.get(unit)
    x = num(state) if k else None
    return state if x is None else str(round(x * k, 6))  # gerundet: 1.0015 kW sind 1001.5 W, nicht 1001.4999…


def temperatur_c(state, unit):
    """Zustand eines Temperatursensors in °C. byd_hvs liefert ganze °C; HA zeigt °F, wenn es auf US-Einheiten steht oder der
    Sensor umgestellt ist (auch K). Je nach Fassung speichert HA dann „70“ (gerundet) oder „69.80000000000001“ (ungerundet):
    Ohne Nachkommastelle kommen ganze °C zurück, sonst Zehntel – beides wird wieder „21“. In °C und ohne Einheit bleibt der
    Text, wie er war; ebenso, was keine Zahl ist."""
    x = num(state) if unit in ("°F", "K") else None
    if x is None:
        return state
    return "%g" % (round((x - 32) / 1.8 if unit == "°F" else x - 273.15, 1 if "." in str(state) else 0) + 0.0)  # + 0.0: nie „-0“


def power_rows(con, eid, a, b, fn=leistung_w):
    """rows() für den Leistungssensor, Zustände in W – mit fn=temperatur_c für die Temperaturen, in °C. Die Einheit steht in den
    Attributen jeder Zeile und gilt je Zeile: Sie kann mitten am Tag umgestellt worden sein."""
    units, out = {}, []
    for ts, s, js in rows(con, eid, a, b, attrs=True):
        if js not in units:
            try:
                at = json.loads(js) if js else None
            except ValueError:
                at = None
            units[js] = at.get("unit_of_measurement") if isinstance(at, dict) else None
        out.append((ts, fn(s, units[js]), None))
    return out


# Reihen, deren Einheit sich in HA umstellen lässt, und wie sie wieder zur Einheit im Archiv kommen
UNIT_FN = {"p": leistung_w, "tmin": temperatur_c, "tmax": temperatur_c, "tbatt": temperatur_c}


def value_rows(con, k, eid, a, b):
    """rows() für die Reihe k (Schlüssel wie in LOGS_NEED), wo nötig umgerechnet."""
    return power_rows(con, eid, a, b, UNIT_FN[k]) if k in UNIT_FN else rows(con, eid, a, b)


def step_at(series, t, ptr):
    """letzter Wert mit Zeit <= t (ptr = Liste mit einem Zeiger, wird weitergeschoben)."""
    i = ptr[0]
    while i + 1 < len(series) and series[i + 1][0] <= t:
        i += 1
    ptr[0] = i
    return series[i][1] if series and series[i][0] <= t else None


def hexok(s):
    return isinstance(s, str) and bool(s) and set(s) - {"0"} and all(ch in "0123456789abcdefABCDEF" for ch in s)


def build(con, d, layout, prefix):
    a, b = day_bounds(d)
    mods, meta = [], []
    for t, eids in layout.items():
        per = None
        for eid in eids:
            ser = []
            for ts, s, js in rows(con, eid, a, b, attrs=True):
                try:
                    cv = (json.loads(js) if js else {}).get("cell_voltages")
                except ValueError:
                    cv = None
                if isinstance(cv, list) and len(cv) >= 8:
                    ser.append((ts, [float(x) for x in cv]))
            mods.append(ser)
            if ser and per is None:
                per = len(ser[-1][1])
        meta.append({"t": t, "modules": len(eids), "per": per or 0})
    if not mods or not all(mods):
        return None
    oth = {k: [(ts, num(s)) for ts, s, _ in value_rows(con, k, f"sensor.{prefix}_{name}", a, b)]
           for k, name in (("soc", "state_of_charge"), ("p", "power"), ("u", "battery_voltage"), ("tmin", "min_temperature"), ("tmax", "max_temperature"))}
    bals = [[(ts, s) for ts, s, _ in rows(con, f"sensor.{prefix}_tower_{m['t']}_balancing_status", a, b)] for m in meta]
    # ab 1.8.0, nur bei mehreren Türmen: Ladestand und Link-Spannung je Turm (Kurven und „getrennt“ beim Abspielen)
    tws = {k: [[(ts, num(s)) for ts, s, _ in rows(con, f"sensor.{prefix}_tower_{m['t']}_{name}", a, b)] for m in meta]
           for k, name in (("ts", "soc_diagnosis"), ("ul", "output_voltage"))} if len(meta) > 1 else {}
    # alle Abfragen (Zeitpunkte von Modul 1) → Kennzahlen; Zeitfenster → Momentaufnahme
    ptr = [[0] for _ in mods]
    W, stats = {}, {"sp": 0, "lo": 1e9, "sw": 0}
    for t, _ in mods[0]:
        if t < a:  # Zeile vom Vortag (nur als Startwert gedacht)
            continue
        cells = []
        for i, ser in enumerate(mods):
            v = step_at(ser, t + 30, ptr[i])
            if v is None:
                cells = None
                break
            cells += v
        if not cells or min(cells) < 1000:
            continue
        c = sorted(cells)
        n = len(c)
        med = c[n // 2] if n % 2 else (c[n // 2 - 1] + c[n // 2]) / 2
        stats["sp"] = max(stats["sp"], c[-1] - c[0]); stats["lo"] = min(stats["lo"], c[0]); stats["sw"] = min(stats["sw"], c[0] - med)
        k = int(t // STEP)
        w = W.get(k)
        W[k] = (t, cells, min(c[0], w[2]) if w else c[0])
    if not W:
        return None
    optr = {k: [0] for k in oth}
    bptr = [[0] for _ in bals]
    tptr = {k: [[0] for _ in v] for k, v in tws.items()}
    out = []
    for k in sorted(W):
        t, cells, lo = W[k]
        g = {key: step_at(oth[key], t + 30, optr[key]) for key in oth}
        bl = []
        for i, ser in enumerate(bals):
            v = step_at(ser, t + 30, bptr[i])
            bl.append(v.lower() if hexok(v) else "")
        x = {"t": t, "cells": cells, "lo": lo, **g, "bal": bl}
        for k, sers in tws.items():
            x[k] = [step_at(ser, t + 30, tptr[k][i]) for i, ser in enumerate(sers)]
        out.append(x)
    socs = [x["soc"] for x in out if x["soc"] is not None]
    return out, stats, socs, meta


def write_day(out_dir, d, samples, stats, socs, meta, idx, ch=None, ek=None):
    key = d.strftime("%Y%m%d")
    path = os.path.join(out_dir, key + ".json")
    multi = len(meta) > 1
    ncells = len(samples[0]["cells"])
    old = None
    if os.path.exists(path):
        try:
            old = json.load(open(path))
        except ValueError:
            old = None
    first = samples[0]["t"]
    o = {"v": 2 if multi else 1, "day": d.isoformat(), "step": STEP, "cells": ncells, "per": meta[0]["per"], "t0": None,
         "dt": [], "soc": [], "p": [], "u": [], "tmin": [], "tmax": [], "lo": [], "cv": [], "bal": []}
    if multi:
        o["towers"] = meta
    src = ["ha"]
    keep = []
    # War der Tag bisher nur importiert (Logger-Dateien, src ohne „ha“), steht sein Ausgleich in der alten Schreibweise:
    # beim Behalten umrechnen, damit in einer Datei nur die von byd_hvs steht (ab 1.6.1). Fehlt der Eintrag im Index
    # ganz, kann die Datei nur der Rest eines abgebrochenen Imports sein – also ebenfalls alt.
    legacy = "ha" not in str((idx.get(d.isoformat()) or {}).get("src") or "")
    # Logger-Werte vor dem ersten HA-Wert behalten – nur bei gleichem Aufbau (Zellzahl, Format)
    if old and old.get("dt") and old.get("cells") == ncells and old.get("v", 1) == o["v"]:
        for i, dt in enumerate(old["dt"]):
            t = old["t0"] + dt
            if t < first - STEP:
                x = {k: old[k][i] for k in ("soc", "p", "u", "tmin", "tmax", "lo", "cv", "bal")}
                x["t"] = t
                x["tw"] = {k: old[k][i] for k in ("ts", "ul") if isinstance(old.get(k), list) and i < len(old[k])}
                if legacy and x["bal"]:
                    x["bal"] = bal_flip(x["bal"])
                keep.append(x)
        if keep:
            src = ["logger", "ha"]
    t0 = int(keep[0]["t"] if keep else first)
    o["t0"] = t0
    tw = {"ts": [], "ul": []}  # je Zeile die Werte aller Türme (Ladestand %, Link-Spannung ×10 V) oder None
    for x in keep:
        o["dt"].append(int(x["t"]) - t0)
        for k in ("soc", "p", "u", "tmin", "tmax", "lo", "cv", "bal"):
            o[k].append(x[k])
        for k in tw:
            tw[k].append(x["tw"].get(k))
    for x in samples:
        tw["ts"].append([round(v, 1) if v is not None else None for v in x["ts"]] if x.get("ts") else None)
        tw["ul"].append([int(round(v * 10)) if v is not None else None for v in x["ul"]] if x.get("ul") else None)
        o["dt"].append(int(x["t"]) - t0)
        o["soc"].append(round(x["soc"], 1) if x["soc"] is not None else None)
        o["p"].append(int(round(x["p"])) if x["p"] is not None else None)
        o["u"].append(int(round(x["u"] * 10)) if x["u"] is not None else None)
        o["tmin"].append(x["tmin"]); o["tmax"].append(x["tmax"])
        o["lo"].append(int(round(x["lo"]))); o["cv"].append(enc(x["cells"]))
        o["bal"].append("|".join(x["bal"]) if multi else x["bal"][0])
    # nur bei mehreren Türmen und nur, wenn es überhaupt einen Wert gibt (ein Turm: Datei wie bisher)
    if multi:
        for k, lst in tw.items():
            if any(v is not None for r in lst if r for v in r):
                o[k] = [r if r and len(r) == len(meta) else [None] * len(meta) for r in lst]
    tmp = path + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(o, fh, separators=(",", ":"))
    os.replace(tmp, path)
    summ = module_summary(o)
    e = idx.get(d.isoformat(), {})
    lg = "logger" in src
    allsoc = socs + ([e["socMin"], e["socMax"]] if lg and e.get("socMin") is not None else [])
    idx[d.isoformat()] = {"day": d.isoformat(), "n": len(o["dt"]),
                          "socMin": min(allsoc) if allsoc else None, "socMax": max(allsoc) if allsoc else None,
                          "spMax": int(round(max(stats["sp"], e.get("spMax", 0) if lg else 0))),
                          "lo": int(round(min(stats["lo"], e.get("lo", 1e9) if lg else 1e9))),
                          "swMin": int(round(min(stats["sw"], e.get("swMin", 0) if lg else 0))),
                          "src": "+".join(src), "complete": True, **(summ or {"md": None}), **_metrics(o, ch, ek)}
    return len(o["dt"]), "+".join(src)


# ── Tageslogs im Format des BYD-Loggers (gen24_bydctrl), ab 1.6.0 ─────────────────────────────────────────────────────
# Jede Abfrage des Tages als Zeile, Aufbau wie die Dateien des BYD-Loggers (gemessen an 301 Tagen, 25.01.–28.11.2026):
#   JJJJMMTT_BATT.log          INI, nennt die beiden Datendateien (diese Datei öffnet man im BYD-Logger)
#   JJJJMMTT_BYD_BMS1.log      date SOC P U I tmin tmax Uc_delta Uc_min Uc_max Uc_av Um_Av1…n Ucell1…N, Zeilen enden mit Tab
#   JJJJMMTT_BYD_BMS1_SEC.log  date Ulink E_charged E_discharged BAL0…BAL9, die Zeilen haben 12 Worte, kein Tab am Ende
#   JJJJMMTT_BYD_BMS1_HA.log   Zusatz (nicht vom BYD-Logger): was HA mehr weiß – Temperatur je Fühler, SOH, Zustand …
# ASCII, Zeilenende LF, Tabulator, drei Kopfzeilen, Zeit = Ortszeit ohne Zone. Für HVS mit 1–3 Türmen; für HVM/HVL gibt
# es keine Vorlage aus dem BYD-Logger, dort wird nichts geschrieben.
# Mehrere Türme (ab Paket 1.35.0, Vorlage: Dateien des BYD-Loggers von einem HVS mit 2 Türmen, siehe B-036): je Turm ein
# eigenes Paar …_BYD_BMS{t}.log / …_BYD_BMS{t}_SEC.log (+ …_BYD_BMS{t}_HA.log), aufgebaut wie bei einem Turm, Zellen und
# Module zählen je Turm ab 1. Alle Dateien eines Tages haben dieselben Zeitstempel: Eine Zeile gibt es nur, wenn alle
# Türme vollständig sind. P ist die Leistung der Anlage (in allen Dateien gleich), U, I, tmin, tmax und Ulink sind die
# Werte des Turms (LOGS_TOWER). BATT.log: NUMBMS = Zahl der Türme, NMODULES = Module je Turm. Drei Türme sind daraus
# abgeleitet (Platz dafür steht in jeder BATT.log), nie an einer echten Anlage gesehen; byd_hvs liest höchstens drei.
LOGS_LEDGER = "tageslogs.json"  # Merkliste im Archivordner: welche Logger-Dateien dieses Skript geschrieben hat
LOGS_GAP = 4.0                  # Zeitstempel bis 4 s nach dem ersten einer Abfrage gehören zur selben Abfrage
LOGS_KEEP = 60                  # so viele Tage je Zielordner in der Merkliste behalten
LOGS_REV = 2                    # Stand der Dateien (Merkliste "r"): 2 = Ausgleichs-Worte richtig herum (ab 1.6.1); Tage
                                # mit älterem Stand schreibt der nächste Lauf neu, solange HA den Verlauf noch hat
LOGS_BUDGET = 35.0              # Skript: danach keinen weiteren Tag beginnen (shell_command bricht nach 60 s ab)
LOGS_BAD = ("unavailable", "unknown", "", None)
# Spalte → Sensor von byd_hvs ({t} = Turm). Fehlt einer dieser Werte, gibt es zu dem Zeitpunkt keine Zeile.
LOGS_NEED = (("soc", "tower_{t}_soc_diagnosis"), ("p", "power"), ("u", "battery_voltage"), ("i", "current"),
             ("tmin", "min_temperature"), ("tmax", "max_temperature"), ("lo", "tower_{t}_min_cell_voltage_mv"),
             ("hi", "tower_{t}_max_cell_voltage_mv"), ("ulink", "output_voltage"), ("ech", "tower_{t}_charge_total"),
             ("edis", "tower_{t}_discharge_total"))
# Ausgleich, Zusatzdatei und Kopf: fehlt der Wert, bleibt das Feld leer bzw. 0
LOGS_HA = (("socb", "state_of_charge", "SOC_BMU"), ("soh", "tower_{t}_state_of_health", "SOH"),
           ("state", "tower_{t}_state", "State"), ("err", "error_number", "Error"),
           ("tbatt", "battery_temperature", "T_batt"), ("baln", "tower_{t}_balancing_count", "BAL_count"),
           ("nlo", "tower_{t}_voltage_min_cell_no", "Ucmin_no"), ("nhi", "tower_{t}_voltage_max_cell_no", "Ucmax_no"),
           ("ntlo", "tower_{t}_temperature_min_cell_no", "Tmin_no"), ("nthi", "tower_{t}_temperature_max_cell_no", "Tmax_no"))
LOGS_STATIC_SENSORS = (("serial", "serial_number"), ("fwbmu", "bmu_firmware"), ("fwbms", "bms_firmware"), ("typ", "battery_type"))
LOGS_MORE = (("bal", "tower_{t}_balancing_status"),) + tuple(x[:2] for x in LOGS_HA) + LOGS_STATIC_SENSORS
# nur für die Zeitbasis: Jede Änderung eines Akku-Sensors verrät eine Abfrage (HA speichert nur Änderungen)
LOGS_TICK = ("charge_total", "discharge_total", "eta", "max_voltage", "min_voltage", "state_of_health", "voltage_difference",
             "error_string", "param_t", "tower_{t}_battery_voltage", "tower_{t}_current", "tower_{t}_eta",
             "tower_{t}_output_voltage", "tower_{t}_state_string", "tower_{t}_temperature_max_cell",
             "tower_{t}_temperature_min_cell")
# Ab 2 Türmen: diese Spalten je Turm statt von der Anlage (BMU). Bei einem Turm bleibt es bei der Anlage – sonst wären
# alle schon geschriebenen Tage nicht mehr byte-gleich (die BMU liest zu einem etwas anderen Zeitpunkt).
LOGS_TOWER = {"u": "tower_{t}_battery_voltage", "i": "tower_{t}_current", "tmin": "tower_{t}_temperature_min_cell",
              "tmax": "tower_{t}_temperature_max_cell", "ulink": "tower_{t}_output_voltage"}
LOGS_MAX_TOWERS = 3  # Platz in BATT.log (BMSLOG1…3); die Bibliothek von byd_hvs liest höchstens drei Türme


def logs_entities(prefix="byd", t=1, multi=False):
    """Sensoren von byd_hvs für die Tageslogs: ({Schlüssel: entity_id} für Spalten und Kopf, [entity_id] nur Zeitbasis).
    multi: Anlage mit mehreren Türmen – U, I, tmin, tmax und Ulink vom Turm t (LOGS_TOWER), die nicht mehr in der Zeitbasis."""
    names = dict(LOGS_NEED + LOGS_MORE)
    if multi:
        names.update(LOGS_TOWER)
    ids = {k: f"sensor.{prefix}_{n.format(t=t)}" for k, n in names.items()}
    tick = [n for n in LOGS_TICK if not (multi and n in LOGS_TOWER.values())]
    return ids, [f"sensor.{prefix}_{n.format(t=t)}" for n in tick]


def logs_bal_words(hexs, n_words=12):
    """Ausgleich von byd_hvs (Hex: 16-Bit-Worte, höchstes Byte zuerst) → Worte des BYD-Loggers. Es sind dieselben
    Register: Wort w = die Zeichen 4w…4w+3 als Zahl; Bit b (niedrigstes zuerst) = Zelle w·16 + b + 1. Die Worte 11 und 12
    (Merker) kennt HA nicht: 0. Bis 1.6.0 wurde das Hex von links gelesen – die Bits jedes Worts standen gespiegelt in
    den Tageslogs (LOGS_REV 2 schreibt solche Tage neu)."""
    words = [0] * n_words
    if isinstance(hexs, str) and hexs and all(c in "0123456789abcdefABCDEF" for c in hexs):
        for w in range(min(n_words, (len(hexs) + 3) // 4)):
            words[w] = int(hexs[4 * w:4 * w + 4].ljust(4, "0"), 16)
    return words


def _logs_f(x, n):
    """Zahl mit n Nachkommastellen; „-0.0“ schreibt der BYD-Logger nie."""
    s = "%.*f" % (n, x)
    return s[1:] if s[0] == "-" and float(s) == 0 else s


def _logs_at(tv, t):
    """letzter Wert mit Zeit <= t aus (Zeiten, Werte)."""
    i = bisect.bisect_right(tv[0], t) - 1
    return tv[1][i] if i >= 0 else None


def logger_day(d, mods, vals, a, b, battery=None, extra=True):
    """Ein Tag im Format des BYD-Loggers für einen Turm – unabhängig von der Quelle (HA-Datenbank oder gesicherte Rohwerte).
    mods: je Modul [(Zeit, Attribute des Modul-Sensors oder None)]; vals: {Schlüssel: [(Zeit, Zustand oder None)]} mit
    den Schlüsseln aus LOGS_NEED und LOGS_MORE, weitere Schlüssel zählen nur für die Zeitbasis. None = nicht verfügbar
    (so wird nichts über einen Ausfall hinweg weitergetragen). a, b: Tagesgrenzen (Unix-s); Werte vor a sind Startwerte.
    battery: fertige Kopfzeile „Battery  : …“ (sonst aus dem Sensor serial_number).
    Ergebnis: {"files": {Dateiname: Text} (leer ohne Zeile; BATT.log zuletzt), "n": Zeilen, "polls": Abfragen,
               "per": Zellen je Modul, "miss": Schlüssel aus LOGS_NEED, die den ganzen Tag fehlen}"""
    r = logger_towers(d, [(mods, vals)], a, b, battery, extra)
    r["miss"] = [k for _, k in r["miss"]]
    return r


def logger_towers(d, towers, a, b, battery=None, extra=True):
    """Ein Tag im Format des BYD-Loggers für 1–3 Türme. towers: [(mods, vals)] je Turm, Turm 1 zuerst (wie bei logger_day;
    bei mehreren Türmen mit der Zuordnung aus logs_entities(…, multi=True)). Kopf und BATT.log kommen aus den Werten von
    Turm 1 (Seriennummer, Firmware gelten für die Anlage).

    Abfragen erkennen: HA speichert nur Änderungen. Alle Zeitstempel des Tages (aller Türme) zusammen; was näher als
    LOGS_GAP am Beginn einer Abfrage liegt, ist dieselbe Abfrage, die Zeile bekommt deren letzten Zeitstempel. Eine Zeile
    gibt es nur, wenn bei **allen** Türmen alle Module und alle Werte aus LOGS_NEED da sind und alle Türme gleich viele
    Zellen je Modul haben – dann stehen in allen Dateien dieselben Zeitstempel (wie beim BYD-Logger). Türme mit verschieden
    vielen Modulen: keine Dateien (dafür gibt es in BATT.log nur einen Wert NMODULES).
    Ergebnis wie logger_day, aber "miss": [(Turm, Schlüssel)]."""
    key = d.strftime("%Y%m%d")
    TW = [([([t for t, _ in s], [v for _, v in s]) for s in mods], {k: ([t for t, _ in s], [v for _, v in s]) for k, s in vals.items()})
          for mods, vals in towers]
    ts = sorted({t for MT, VT in TW for T in [x for x, _ in MT] + [x for x, _ in VT.values()] for t in T if a <= t < b})
    polls = []
    for t in ts:
        if polls and t - polls[-1][0] < LOGS_GAP:
            polls[-1][1] = t
        else:
            polls.append([t, t])
    need, nt = [k for k, _ in LOGS_NEED], len(TW)
    seen = [set() for _ in TW]
    n_mods = [len(MT) for MT, _ in TW]
    n_mod, per, n_temp = n_mods[0] if n_mods else 0, 0, [0] * nt
    bms, sec, ha = [[] for _ in TW], [[] for _ in TW], [[] for _ in TW]
    res = {"files": {}, "n": 0, "polls": len(polls), "per": 0, "miss": []}
    if not TW or len(set(n_mods)) > 1:
        return res
    for _, t in polls:
        rows = []
        for i, (MT, VT) in enumerate(TW):
            v = {k: num(_logs_at(VT[k], t)) if k in VT else None for k in need}
            seen[i].update(k for k, x in v.items() if x is not None)
            rows.append((v, [_logs_at(tv, t) for tv in MT]))
        if any(not ms or any(m is None for m in ms) or any(x is None for x in v.values()) for v, ms in rows):
            continue
        try:
            calc = []
            for v, ms in rows:
                mv = [float(c) for m in ms for c in m["cell_voltages"]]
                avg = [(float(m["avg_voltage"]) if m.get("avg_voltage") is not None
                        else sum(float(c) for c in m["cell_voltages"]) / len(m["cell_voltages"])) / 1000 for m in ms]
                calc.append((mv, [c / 1000 for c in mv], avg))
        except (TypeError, ValueError):
            continue
        if any(min(cells) < 1.0 or len(cells) % n_mod or (per and len(cells) != n_mod * per) for _, cells, _ in calc):
            continue
        if len({len(cells) for _, cells, _ in calc}) > 1:
            continue  # Türme mit verschieden vielen Zellen je Modul: keine Zeile
        per = per or len(calc[0][1]) // n_mod
        stamp = (datetime.fromtimestamp(t, TZ) if TZ else datetime.fromtimestamp(t)).strftime("%Y-%m-%d %H:%M:%S")
        for i, ((v, ms), (mv, cells, avg)) in enumerate(zip(rows, calc)):
            VT = TW[i][1]
            lo, hi = v["lo"] / 1000, v["hi"] / 1000
            # Uc_av: Mittel aus den ganzen Millivolt, kaufmännisch gerundet. Die Summe der Volt-Werte hinge in der letzten
            # Stelle von der Python-Version ab (sum() rechnet ab 3.12 genauer) – Skript und Integration schrieben dann bei
            # genau „halben“ Millivolt verschiedene Werte.
            f = [stamp, _logs_f(v["soc"], 1), _logs_f(v["p"], 1), _logs_f(v["u"], 1), _logs_f(v["i"], 2), _logs_f(v["tmin"], 1),
                 _logs_f(v["tmax"], 1), _logs_f(hi - lo, 3), _logs_f(lo, 3), _logs_f(hi, 3), _logs_f(int(sum(mv) / len(mv) + 0.5) / 1000, 3)]
            f += [_logs_f(x, 3) for x in avg] + [_logs_f(c, 3) for c in cells]
            bms[i].append("\t".join(f) + "\t")
            sec[i].append("\t".join([stamp, _logs_f(v["ulink"], 1), _logs_f(v["ech"], 3), _logs_f(v["edis"], 3)]
                                    + [str(w) for w in logs_bal_words(_logs_at(VT["bal"], t) if "bal" in VT else None)]))
            if extra:
                temps = [x for m in ms for x in (m.get("cell_temperatures") if isinstance(m.get("cell_temperatures"), list) else [])]
                if not ha[i]:
                    n_temp[i] = len(temps)
                raw = [_logs_at(VT[k], t) if k in VT else None for k, _, _ in LOGS_HA]
                ha[i].append("\t".join([stamp] + [s.strip() if isinstance(s, str) and num(s) is not None else "" for s in raw]
                                       + ["%g" % float(x) if num(x) is not None else "" for x in (temps + [None] * n_temp[i])[:n_temp[i]]]))
    res.update(n=len(bms[0]), per=per, miss=[(i + 1, k) for i in range(nt) for k in need if k not in seen[i]])
    if not bms[0]:
        return res
    VT1 = TW[0][1]
    end = lambda k: _logs_at(VT1[k], b) if k in VT1 else None  # noqa: E731 – Stand am Tagesende
    if battery is None:
        s = re.sub(r"[^A-Za-z0-9-]", "x", str(end("serial") or ""))
        battery = "Battery  : " + s + "x" * max(0, 24 - len(s))  # wie der BYD-Logger: auf 24 Zeichen mit x aufgefüllt
    fw = lambda k: re.sub(r"[^0-9A-Za-z.]", "", str(end(k) or "").lstrip("Vv").split("-")[0])  # noqa: E731 – „V3.27-B“ → 3.27
    head = ["created  : " + bms[0][0][:19], battery, "B-Typ    : 2"]
    h1 = (["date", "SOC", "P", "U", "I", "tmin", "tmax", "Uc_delta", "Uc_min", "Uc_max", "Uc_av"]
          + [f"Um_Av{i + 1}" for i in range(n_mod)] + [f"Ucell{i + 1}" for i in range(n_mod * per)])
    h2 = ["date", "Ulink", "E_charged", "E_discharged"] + [f"BAL{i}" for i in range(10)]
    out = {}
    for i in range(nt):
        out[f"{key}_BYD_BMS{i + 1}.log"] = head + ["\t".join(h1) + "\t"] + bms[i]
        out[f"{key}_BYD_BMS{i + 1}_SEC.log"] = head + ["\t".join(h2)] + sec[i]
        if extra:
            h3 = ["date"] + [name for _, _, name in LOGS_HA] + [f"Tcell{j + 1}" for j in range(n_temp[i])]
            out[f"{key}_BYD_BMS{i + 1}_HA.log"] = head + ["\t".join(h3)] + ha[i]
    # HA kennt nur den aktiven Firmware-Stand des Steuergeräts: FWA und FWB sind gleich
    slots = [x for j in range(1, LOGS_MAX_TOWERS + 1) for x in (
        (f"BMSLOG{j}={key}_BYD_BMS{j}.log", f"BMSEXTRALOG{j}={key}_BYD_BMS{j}_SEC.log") if j <= nt else (f"BMSLOG{j}=", f"BMSEXTRALOG{j}="))]
    out[f"{key}_BATT.log"] = ["[BATTERY]", f"NUMBMS={nt}", "BTYPE=btHVS", f"NMODULES={n_mod}", "FWA=" + fw("fwbmu"), "FWB=" + fw("fwbmu"),
                              "FWBMS=" + fw("fwbms")] + slots
    res["files"] = {name: "\n".join(lines) + "\n" for name, lines in out.items()}
    res["first"], res["last"] = bms[0][0][:19], bms[0][-1][:19]
    return res


def logs_load(con, prefix, t, eids, a, b, live=None, carry=None, multi=False):
    """Reihen eines Tages aus der HA-Datenbank für logger_day / logger_towers: (mods, vals) des Turms t (multi: Anlage
    mit mehreren Türmen, Zuordnung aus logs_entities).
    HA löscht nach der Aufbewahrungszeit (meist 10 Tage) auch den letzten Stand eines Sensors, der sich seither nicht
    geändert hat (Akku im Winter in Ruhe: Leistung 0, Temperatur gleich). Dann fehlt der Startwert des Tages; er kommt
      live:  {entity_id: (Zustand jetzt, seit wann unverändert in Unix-s)} – gilt für alle Zeiten danach (Integration);
             den Leistungssensor in W (leistung_w), Temperaturen in °C (temperatur_c), siehe UNIT_FN
      carry: {"t": Tagesbeginn, "v": {Schlüssel: Wert}} – Stand am Ende des Vortags aus dem vorigen Lauf (Merkliste),
             für diesen Turm (siehe _logs_carry)."""
    ok = lambda s: None if s in LOGS_BAD else s  # noqa: E731
    mods = []
    for eid in eids:
        ser = []
        for ts, s, js in rows(con, eid, a, b, attrs=True):
            at = None
            if s not in LOGS_BAD:
                try:
                    at = json.loads(js) if js else None
                except ValueError:
                    at = None
                cv = at.get("cell_voltages") if isinstance(at, dict) else None
                if isinstance(cv, list) and len(cv) >= 8:
                    try:
                        cv = array("H", cv)  # ein Tag sind ~21.000 Modul-Zustände: als Zahlenfeld ein Zehntel des Speichers
                    except (TypeError, ValueError, OverflowError):
                        pass
                    at = {"cell_voltages": cv, "avg_voltage": at.get("avg_voltage"), "cell_temperatures": at.get("cell_temperatures")}
                else:
                    at = None
            ser.append((ts, at))
        mods.append(ser)
    ids, tick = logs_entities(prefix, t, multi)
    vals = {}
    for k, eid in list(ids.items()) + [(e, e) for e in tick]:
        ser = [(ts, ok(s)) for ts, s, _ in value_rows(con, k, eid, a, b)]
        if k in ids:
            lv = (live or {}).get(eid)
            if not ser and lv and lv[1] < b:
                ser = [(lv[1], ok(lv[0]))]
            if carry and abs(carry.get("t", 0) - a) < 1 and k in (carry.get("v") or {}) and (not ser or ser[0][0] >= a):
                ser.insert(0, (a - 0.001, carry["v"][k]))
        vals[k] = ser
    return mods, vals


def _logs_ledger(out):
    """Merkliste lesen: {"v": 1, "dirs": {Zielordner: {Tag: {"n", "ok", "t", "f": {Datei: Größe}, "p": im Gange,
    "r": Stand der Dateien (LOGS_REV; fehlt = 1)}}},
    "mnt": {Zielordner: Einhängepunkt beim letzten Schreiben}, "static": zuletzt bekannte Seriennummer/Firmware/Typ,
    "carry": Stand am Ende des letzten vollständigen Tags}.
    Nicht lesbar = leer: Dann gilt jede vorhandene Datei als fremd und bleibt, wie sie ist."""
    try:
        with open(os.path.join(out, LOGS_LEDGER), encoding="utf-8") as fh:
            led = json.load(fh)
        if not isinstance(led, dict) or not isinstance(led.get("dirs"), dict):
            raise ValueError
    except (OSError, ValueError):
        led = {"v": 1, "dirs": {}}
    return led


def _logs_save(out, led):
    tmp = os.path.join(out, LOGS_LEDGER + ".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(led, fh, separators=(",", ":"))
    os.replace(tmp, os.path.join(out, LOGS_LEDGER))


def _logs_mount(p):
    """Nächster Einhängepunkt über dem Ordner: /share/nas für /share/nas/akku auf einem Netzwerkspeicher, sonst der
    Ordner, in dem er lokal liegt (/share, /config, /)."""
    p = os.path.realpath(p)
    while not os.path.ismount(p):
        up = os.path.dirname(p)
        if up == p:
            break
        p = up
    return p


def logs_target(logs, out, db):
    """Zielordner prüfen: (Pfad, None) oder (None, Grund). Der Ordner wird nie von selbst angelegt (eine nicht verbundene
    Freigabe soll auffallen, statt dass still auf die Platte von HA geschrieben wird) – außer im eigenen Datenordner
    neben dem Archiv. Nichts unter /config/www: Das wäre ohne Anmeldung abrufbar.
    Lag der Ordner beim letzten Schreiben auf einem eingehängten Speicher und der ist jetzt nicht eingehängt, wird nichts
    geschrieben: HA kann dann einen leeren lokalen Ordner gleichen Namens zurücklassen, und Dateien darin würden das
    spätere Einhängen der Freigabe verhindern (der Supervisor verlangt einen leeren Ordner). Der Schutz greift erst,
    nachdem einmal dorthin geschrieben wurde (dann steht der Einhängepunkt in der Merkliste)."""
    p = os.path.abspath(os.path.expanduser(str(logs)))
    real = os.path.realpath(p)
    www = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(db)), "www"))
    if real == www or real.startswith(www + os.sep):
        return None, f"Zielordner {p} liegt unter www – dort wäre alles ohne Anmeldung abrufbar"
    was = (_logs_ledger(out).get("mnt") or {}).get(p)
    if was and not os.path.ismount(was):
        return None, (f"Zielordner {p} lag bisher auf dem eingebundenen Speicher {was}, der jetzt nicht da ist "
                      f"(Freigabe nicht verbunden?) – nichts geschrieben")
    own = os.path.realpath(os.path.dirname(os.path.abspath(out)))
    try:
        if not os.path.isdir(p):
            if not real.startswith(own + os.sep):
                return None, f"Zielordner {p} fehlt (Freigabe nicht verbunden?) – er wird nicht von selbst angelegt"
            os.makedirs(p, exist_ok=True)
        probe = os.path.join(p, f".ha_tageslogs_{os.getpid()}.tmp")
        with open(probe, "w") as fh:
            fh.write("x")
        os.remove(probe)
    except OSError as err:
        return None, f"Zielordner {p} ist nicht beschreibbar ({type(err).__name__})"
    return p, None


def _logs_have(dirp, names, e):
    """Zustand der Dateien eines Tages im Zielordner: "neu" (keine da), "fertig", "eigen" (von diesem Skript, aber
    unvollständig) oder "fremd" (mindestens eine hat jemand anders geschrieben, z. B. der BYD-Logger – nie überschreiben).
    Eigene Dateien erkennt die Merkliste an der Größe."""
    e = e or {}
    known = (e.get("f") or {}, e.get("p") or {})
    have, full = 0, True
    for n in names:
        try:
            size = os.path.getsize(os.path.join(dirp, n))
        except OSError:
            full = False
            continue
        have += 1
        if not any(k.get(n) == size for k in known):
            return "fremd"
        full = full and known[0].get(n) == size
    if not have:
        return "neu"
    return "fertig" if full and e.get("ok") and int(e.get("r") or 1) >= LOGS_REV else "eigen"


def _logs_carry(c, t, n):
    """Stand am Ende des Vortags (Merkliste "carry") für Turm t bei n Türmen: {"t", "v"} oder None.
    Ein Turm: {"t", "v"} wie bis Paket 1.34.0. Mehrere: dazu "n" (Zahl der Türme) und "vt": {"2": {…}, "3": {…}}.
    Ein Eintrag aus einer anderen Turmzahl gilt nur für Turm 1 und ohne die Spalten, die dann anders zugeordnet sind
    (LOGS_TOWER: bei einem Turm Werte der Anlage, bei mehreren die des Turms)."""
    if not isinstance(c, dict):
        return None
    m = int(c.get("n") or 1)
    if m == n:
        v = c.get("v") if t == 1 else (c.get("vt") or {}).get(str(t))
    elif t == 1:
        v = {k: x for k, x in (c.get("v") or {}).items() if k not in LOGS_TOWER}
    else:
        v = None
    return {"t": c.get("t", 0), "v": v} if isinstance(v, dict) else None


def _logs_geht(con, prefix, lay, live=None):
    """Passen diese Türme und Module ins Format des BYD-Loggers, und gibt es alle Sensoren dafür?
    Ergebnis: (Warnung oder None, {Turm: Sensoren aus logs_entities})."""
    tw = sorted(lay)
    if len(tw) > LOGS_MAX_TOWERS:
        return f"Tageslogs: im Format des BYD-Loggers höchstens {LOGS_MAX_TOWERS} Türme (hier {len(tw)})", {}
    if tw != list(range(1, len(tw) + 1)):
        return "Tageslogs: Türme nicht lückenlos ab 1 (" + ", ".join(map(str, tw)) + ")", {}
    if len({len(lay[x]) for x in tw}) > 1:
        return ("Tageslogs: Türme mit verschieden vielen Modulen (" + ", ".join(str(len(lay[x])) for x in tw)
                + ") – dafür gibt es im Format des BYD-Loggers keinen Platz"), {}
    IDS = {x: logs_entities(prefix, x, len(tw) > 1)[0] for x in tw}
    gone = list(dict.fromkeys(e for x in tw for k, _ in LOGS_NEED for e in [IDS[x][k]] if e not in (live or {})
                              and not con.execute("SELECT 1 FROM states_meta WHERE entity_id = ?", (echt(con, e),)).fetchone()))
    return ("Tageslogs: Sensoren fehlen (in byd_hvs deaktiviert?): " + ", ".join(gone) if gone else None), IDS


def _logs_run(out, db, con, logs, layout, prefix, days, today, live=None, budget=None, extra=True):
    """Tageslogs für `days` (älteste zuerst) in den Ordner `logs` schreiben, soweit sie dort fehlen oder von diesem Skript
    stammen und unvollständig sind (heute „bis jetzt“). Ergebnis: (geschrieben [Text], Hinweise [Text], Warnung oder None).
    Eine Warnung heißt: Es geht grundsätzlich nicht (Ordner, Sensoren, Akku-Typ) – der Aufrufer meldet sie."""
    dirp, why = logs_target(logs, out, db)
    if why:
        return [], [], "Tageslogs: " + why
    lays = {d: layout_tag(con, layout, *day_bounds(d)) for d in days}  # Module je Tag (Ausbau, Einbau)
    geht = {d: _logs_geht(con, prefix, lay, live) for d, lay in lays.items()}
    if geht and all(w for w, _ in geht.values()):
        return [], [], geht[max(geht)][0]
    led = _logs_ledger(out)
    ld, static = led["dirs"].setdefault(dirp, {}), led.setdefault("static", {})
    start, done, notes, warn, dirty = time.time(), [], [], None, False
    for d in sorted(days):
        key, lay, (geht_nicht, IDS) = d.strftime("%Y%m%d"), lays[d], geht[d]
        if geht_nicht:
            notes.append(f"{d.isoformat()}: {geht_nicht[len('Tageslogs: '):]}")
            continue
        tw, multi, ids = sorted(lay), len(lay) > 1, IDS[1]
        names = [n for x in tw for n in [f"{key}_BYD_BMS{x}.log", f"{key}_BYD_BMS{x}_SEC.log"]
                 + ([f"{key}_BYD_BMS{x}_HA.log"] if extra else [])] + [f"{key}_BATT.log"]
        e_old = ld.get(d.isoformat()) or {}
        st = _logs_have(dirp, names, e_old)
        if st == "fertig":
            continue
        # fertiger Tag mit älterem Stand der Dateien (Ausgleichs-Worte gespiegelt): neu schreiben, wenn HA ihn noch ganz hat
        redo = st == "eigen" and bool(e_old.get("ok")) and int(e_old.get("r") or 1) < LOGS_REV
        if st == "fremd":
            notes.append(f"{d.isoformat()}: vorhandene Dateien stammen nicht von hier – nicht überschrieben")
            continue
        if budget is not None and done and time.time() - start > budget:
            notes.append("weitere Tage beim nächsten Lauf")
            break
        a, b = day_bounds(d)
        TV = [logs_load(con, prefix, x, lay[x], a, b, live, _logs_carry(led.get("carry"), x, len(tw)), multi) for x in tw]
        vals = TV[0][1]
        for k, _ in LOGS_STATIC_SENSORS:  # ändern sich fast nie – HA hat dann nach 10 Tagen keinen Wert mehr
            last = next((v for _, v in reversed(vals.get(k) or []) if v is not None), None)
            if last is not None:
                static[k] = last
            elif static.get(k) is not None:
                vals[k] = [(a - 1, static[k])]
        r = logger_towers(d, TV, a, b, extra=extra)
        dirty = True
        if redo and r["n"] < int(e_old.get("n") or 0):
            # HA hat den Tag nicht mehr ganz: Die vorhandenen Dateien sind vollständiger und bleiben
            e_old["r"] = LOGS_REV
            notes.append(f"{d.isoformat()}: Ausgleichs-Worte nicht korrigiert – HA hat den Verlauf dieses Tages nicht mehr ganz")
            continue
        if d < today:
            led["carry"] = {"t": b, "v": {k: vals[k][-1][1] for k in ids if vals.get(k)}}
            if multi:
                led["carry"].update(n=len(tw), vt={str(x): {k: v[k][-1][1] for k in IDS[x] if v.get(k)} for x, (_, v) in zip(tw[1:], TV[1:])})
        typ = str(static.get("typ") or "").upper()
        if r["n"] and (typ != "HVS" if typ else r["per"] != 32):
            warn = f"Tageslogs: im Format des BYD-Loggers bisher nur für HVS (hier {typ or str(r['per']) + ' Zellen je Modul'})"
            break
        if not r["n"]:
            if r["miss"] and r["polls"]:
                notes.append(f"{d.isoformat()}: keine Werte von " + ", ".join(dict.fromkeys(IDS[x][k] for x, k in r["miss"])))
            continue
        sizes = {}
        for name, text in r["files"].items():
            data = text.encode("ascii", "replace")
            with open(os.path.join(dirp, name + ".tmp"), "wb") as fh:
                fh.write(data)
            sizes[name] = len(data)
        ld.setdefault(d.isoformat(), {})["p"] = sizes  # „im Gange“: Bricht es beim Umbenennen ab, bleiben es eigene Dateien
        _logs_save(out, led)
        for name in r["files"]:
            os.replace(os.path.join(dirp, name + ".tmp"), os.path.join(dirp, name))
        ld[d.isoformat()] = {"n": r["n"], "ok": d < today, "t": int(time.time()), "f": sizes, "r": LOGS_REV}
        led.setdefault("mnt", {})[dirp] = _logs_mount(dirp)
        _logs_save(out, led)
        done.append(f"{d.isoformat()} ({r['n']} Zeilen{'' if d < today else ', bis jetzt'})")
    if dirty:
        for k in sorted(ld)[:-LOGS_KEEP]:
            del ld[k]
        _logs_save(out, led)
    return done, notes, warn


def _logs_part(out, db, logs, prefix, days, today, live=None, budget=None):
    """Tageslogs schreiben und nie mit einer Ausnahme zurückkommen – das Tagesarchiv darf daran nicht scheitern.
    Ergebnis: (geschrieben, Text für die Ausgabe oder None, Warnung oder None)."""
    try:
        con = connect(db)
        try:
            layout = discover(con, prefix)
            done, notes, warn = _logs_run(out, db, con, logs, layout, prefix, days, today, live, budget) if layout else (
                [], [], f"Tageslogs: keine Modul-Sensoren sensor.{prefix}_tower_<t>_module_<m> in der Datenbank")
        finally:
            con.close()
    except (OSError, *DB_ERRORS, ValueError, KeyError, TypeError, IndexError) as err:
        done, notes, warn = [], [], f"Tageslogs: Fehler ({type(err).__name__}: {err})"
    if warn and not done and not notes:
        return done, None, warn  # ging gar nicht: Die Warnung sagt alles
    return done, "Tageslogs: " + "; ".join([", ".join(done) if done else "nichts Neues"] + notes), warn


def logs_today(out=DEFAULT_OUT, db=DEFAULT_DB, logs=None, prefix="byd", tzname=None, live=None):
    """Den laufenden Tag „bis jetzt“ als Dateien im Format des BYD-Loggers schreiben (der Nachtlauf ersetzt sie später
    durch den ganzen Tag). Ergebnis wie run: {"done", "skipped", "text"} und "warn", wenn es nicht geht."""
    if not logs:
        sys.exit("Kein Zielordner für die Tageslogs angegeben (--logs ORDNER).")
    _set_tz(tzname, db)
    os.makedirs(out, exist_ok=True)
    lock = take_lock(out)
    if not lock:
        return {"done": [], "skipped": True, "text": "übersprungen – das Archiv wird gerade geschrieben"}
    try:
        today = datetime.now(TZ).date() if TZ else date.today()
        done, text, warn = _logs_part(out, db, logs, prefix, [today], today, live)
    finally:
        try:
            os.remove(lock)
        except OSError:
            pass
    res = {"done": done, "skipped": False, "text": "; ".join(x for x in (text, warn) if x)}
    if warn:
        res["warn"] = warn
    return res


def _pid_alive(pid):
    try:
        os.kill(pid, 0)
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def take_lock(out_dir):
    """Sperrdatei im Archivordner anlegen (enthält die PID). None, wenn gerade ein anderer Lauf schreibt.
    Eine Sperrdatei des eigenen Prozesses (die Integration läuft in HA, ein Lauf zur Zeit), eines beendeten Prozesses
    oder älter als LOCK_MAX_S ist ein Rest und wird ersetzt."""
    path = os.path.join(out_dir, LOCK)
    for _ in range(3):
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
        except FileExistsError:
            try:
                with open(path) as fh:
                    pid = int(fh.read().strip() or 0)
                age = time.time() - os.path.getmtime(path)
            except (OSError, ValueError):
                pid, age = 0, 0
            if pid and pid != os.getpid() and _pid_alive(pid) and age < LOCK_MAX_S:
                return None
            try:
                os.remove(path)
            except OSError:
                pass
            continue
        with os.fdopen(fd, "w") as fh:
            fh.write(str(os.getpid()))
        return path
    raise SystemExit(f"Sperrdatei {path} lässt sich nicht anlegen")


def _set_tz(tzname, db):
    global TZ
    TZ = None
    tzname = tzname or ha_timezone(db)
    if tzname and ZoneInfo:
        try:
            TZ = ZoneInfo(tzname)
        except Exception:
            TZ = None


def _energy(energy):
    """(geladen, entladen) prüfen; None/leer = ohne Zähler."""
    if not energy or not any(energy):
        return None
    if len(energy) != 2 or not all(isinstance(x, str) and x.startswith("sensor.") for x in energy):
        sys.exit("Akku-Zähler: zwei Sensoren angeben (geladen und entladen).")
    if energy[0] == energy[1]:
        sys.exit("Akku-Zähler: geladen und entladen müssen verschiedene Sensoren sein.")
    return tuple(energy)


def run(out=DEFAULT_OUT, db=DEFAULT_DB, prefix="byd", tzname=None, day=None, catchup=9, allow_today=False, energy=None,
        logs=None, logs_live=None, logs_budget=None, stand=None):
    """Ein Lauf: die letzten `catchup` vollständigen Tage ohne HA-Daten nachholen (oder genau `day`), Kennzahlen
    älterer Tage nachrechnen, index.json schreiben. allow_today: den laufenden Tag zulassen (nur für Testordner).
    energy: (geladen, entladen) – Akku-Energiezähler des Wechselrichters für die Energie-Kennzahlen (ab 1.5.0).
    logs: Ordner für die Tageslogs im Format des BYD-Loggers (ab 1.6.0) – dieselben Tage zusätzlich als Dateien mit
    jeder Abfrage; logs_live: Zustände aus HA als Startwerte (siehe logs_load), logs_budget: Sekunden (Skript).
    stand: Zustände aus HA, um fehlende Sensoren von ruhenden zu unterscheiden (siehe ohne_werte, ab 1.10.0).
    Ergebnis: {"done": ["JJJJ-MM-TT (n Schritte, src)", …], "filled": n, "skipped": bool, "text": "archiviert: …"},
    mit logs zusätzlich "logs": ["JJJJ-MM-TT (n Zeilen)", …]; "warn", wenn etwas nicht ging, das Archiv aber steht.
    Fehler (Datenbank nicht lesbar, keine Modul-Sensoren …) als SystemExit mit dem Grund."""
    energy = _energy(energy)
    _set_tz(tzname, db)
    os.makedirs(out, exist_ok=True)
    lock = take_lock(out)
    if not lock:
        return {"done": [], "filled": 0, "skipped": True, "text": "übersprungen – das Archiv wird gerade geschrieben"}
    try:
        return _run(out, db, prefix, day, catchup, allow_today, energy, logs, logs_live, logs_budget, stand)
    finally:
        try:
            os.remove(lock)
        except OSError:
            pass


def _index(out, ab=None):
    """index.json als {Tag: Eintrag}. Nur ein neues Archiv beginnt ohne Index. Ist die Datei da, aber nicht lesbar, oder fehlt sie,
    obwohl es Tagesdateien von vor dem Tag `ab` gibt, bricht der Lauf ab (ab 1.10.0): Vorher begann er mit einem leeren Index und
    schrieb ihn über den alten. „Tag abspielen“ und „Verlauf & Bericht“ kannten danach nur noch die letzten Tage."""
    hilfe = (f"Nichts wurde überschrieben, die Tagesdateien in {out} sind noch da. Bitte index.json aus einer Sicherung zurückholen "
             "(neu anfangen: den ganzen Inhalt des Ordners wegräumen)")
    try:
        with open(os.path.join(out, "index.json")) as fh:
            return {e["day"]: e for e in json.load(fh)}
    except FileNotFoundError:
        alt = [f for f in os.listdir(out) if re.fullmatch(r"\d{8}\.json", f) and f[:8] < ab.strftime("%Y%m%d")] if ab else []
        if alt:
            raise SystemExit(f"Im Tagesarchiv fehlt index.json, aber {len(alt)} ältere Tagesdateien sind da. {hilfe}") from None
        return {}
    except (OSError, ValueError, KeyError, TypeError) as err:
        raise SystemExit(f"index.json im Tagesarchiv ist nicht lesbar ({type(err).__name__}). {hilfe}") from err


def _run(out, db, prefix, day, catchup, allow_today, energy=None, logs=None, logs_live=None, logs_budget=None, stand=None):
    idx_path = os.path.join(out, "index.json")
    today = datetime.now(TZ).date() if TZ else date.today()
    idx = _index(out, today - timedelta(days=max(catchup, 9)))
    if day:
        days = [date.fromisoformat(day)]
        if days[0] >= today and not allow_today:
            sys.exit("Heute ist noch nicht vollständig – nur mit --out in einen Testordner")
    else:
        days = [today - timedelta(days=i) for i in range(catchup, 0, -1)]
        # fertige Tage nicht noch einmal – außer es fehlte etwas, und jetzt ist es da (Sensor wieder aktiviert oder gefunden)
        days = [d for d in days if "ha" not in str((e := idx.get(d.isoformat(), {})).get("src", "")) or _luecke(e)]
    ch = ek = warn = None
    if energy:  # Zählerwerte für alle Tage im Archiv und die neuen (eine Abfrage je Zähler)
        con = connect(db)
        first = min([date.fromisoformat(x) for x in idx] + days + [today])
        try:
            ch = load_counters(con, energy, int(day_bounds(first)[0]), int(day_bounds(today)[0]))
            ek = "|".join(energy)
        except (SystemExit, *DB_ERRORS) as err:
            # Zähler nicht lesbar (umbenannt, entfernt, Einheit …): den Tag trotzdem mit BMS-Energie schreiben – die
            # Zellwerte hält HA nur ~10 Tage. Ältere Tage bleiben, wie sie sind (nicht aufs BMS zurückrechnen); die neuen
            # tragen kein ek und werden nachgerechnet, sobald die Zähler wieder gehen.
            ch, warn = None, f"Akku-Zähler nicht lesbar ({err}) – Energie dieses Laufs vom BMS"
        filled = backfill(out, idx, ch=ch, ek=ek) if ek else 0
    else:
        filled = backfill(out, idx)  # unabhängig von der Datenbank
        con = connect(db)
    try:
        layout = discover(con, prefix)
        if not layout:
            sys.exit(f"Keine Modul-Sensoren sensor.{prefix}_tower_<t>_module_<m> in der Datenbank – byd_hvs mit „Zelldaten pro Modul aggregieren“ einrichten.")
        done, gemerkt, weg = [], False, []
        for d in days:
            a, b = day_bounds(d)
            e, key = idx.get(d.isoformat()) or {}, d.isoformat()
            fehlt = ohne_werte(con, prefix, a, b, stand)
            neuester = d == (date.fromisoformat(day) if day else today - timedelta(days=1))
            if not day and "ha" in str(e.get("src", "")) and not any(_lesbar(con, f"sensor.{prefix}_{n}", a, b) for n in _luecke(e)):
                if fehlt and e.get("fehlt") != fehlt:  # noch immer nichts da; Eintrag einer älteren Fassung berichtigen
                    _merken(e, fehlt)
                    gemerkt = True
                weg = fehlt if neuester else weg
                continue
            r = build(con, d, layout_tag(con, layout, a, b), prefix)
            if not r:
                continue
            n, src = write_day(out, d, *r, idx, ch=ch, ek=ek)
            if fehlt:
                _merken(idx[key], fehlt)
            weg = fehlt if neuester else weg  # gemeldet wird nur der letzte Tag: An älteren lässt sich nichts mehr ändern
            done.append(f"{key} ({n} Schritte, {src}{', ohne ' + ' und '.join(WORT[x] for x in fehlt) if fehlt else ''})")
    finally:
        con.close()
    paired = capacity_pairs(idx)
    if done or filled or paired or gemerkt:
        tmp = idx_path + ".tmp"
        with open(tmp, "w") as fh:
            json.dump(sorted(idx.values(), key=lambda e: e["day"]), fh, separators=(",", ":"))
        os.replace(tmp, idx_path)
    text = "archiviert: " + (", ".join(done) if done else "nichts Neues") + (f"; Kennzahlen für {filled} ältere Tage nachgerechnet" if filled else "")
    if energy:
        wr = [e for e in idx.values() if e.get("es") == "wr"]
        text += f"; Energie vom Zähler an {len(wr)} von {len(idx)} Tagen"
    if weg:
        text_weg = (f"{' und '.join(WORT[x] for x in weg)} {'fehlen' if len(weg) > 1 else 'fehlt'} im Tagesarchiv: keine Werte von "
                    f"{' und '.join(f'sensor.{prefix}_{x}' for x in weg)} (in byd_hvs deaktiviert oder umbenannt?)")
        warn = "; ".join(x for x in (warn, text_weg) if x)
    res = {"done": done, "filled": filled, "skipped": False, "text": text}
    if logs:  # erst jetzt: Das Archiv ist geschrieben und hängt nicht an den Tageslogs
        ldays = [date.fromisoformat(day)] if day else [today - timedelta(days=i) for i in range(catchup, 0, -1)]
        res["logs"], ltext, lwarn = _logs_part(out, db, logs, prefix, ldays, today, logs_live, logs_budget)
        text = res["text"] = text + ("; " + ltext if ltext else "")
        warn = "; ".join(x for x in (warn, lwarn) if x) or None
    if warn:
        res["warn"] = warn
        res["text"] = text + "; " + warn
    return res


def energy_check(out=DEFAULT_OUT, db=DEFAULT_DB, energy=None, tzname=None, days=30):
    """Zähler gegen BMS über die letzten `days` Archivtage ohne BMS-Lücken – zum Prüfen der Einstellung, bevor neu
    gerechnet wird (gleiche Rechnung wie der Lauf, aus den Tagesdateien). Ergebnis {"in": Zähler/BMS, "out": …,
    "falsch": [Anteil geladen in Entlade-Stunden, Anteil entladen in Lade-Stunden], "tage": n, "ok": bool}; Werte None
    bei zu wenig Energie (< 5 kWh bzw. < 500 Wh). Fehler (keine Statistik, Einheit, Datenbank) als SystemExit."""
    energy = _energy(energy)
    if not energy:
        sys.exit("Akku-Zähler: zwei Sensoren angeben (geladen und entladen).")
    _set_tz(tzname, db)
    idx = _index(out)
    sel = [d for d in sorted(idx) if os.path.exists(os.path.join(out, d.replace("-", "") + ".json"))][-days:]
    res = {"in": None, "out": None, "falsch": [None, None], "tage": 0, "ok": True}
    if not sel:
        return res
    con = connect(db)
    try:
        ch = load_counters(con, energy, int(day_bounds(date.fromisoformat(sel[0]))[0]),
                           int(day_bounds(date.fromisoformat(sel[-1]) + timedelta(days=1))[0]))
    finally:
        con.close()
    S, Z, n = [0.0, 0.0, 0.0, 0.0], [0.0, 0.0, 0.0, 0.0], 0
    for d in sel:
        try:
            o = json.load(open(os.path.join(out, d.replace("-", "") + ".json")))
            m, w = day_metrics(o), day_metrics(o, ch)
        except (OSError, ValueError, KeyError, IndexError, TypeError, ZeroDivisionError):
            continue
        Z = [a + b for a, b in zip(Z, w.get("zw") or [0, 0, 0, 0])]
        if w.get("zq", 0) < 90 or m.get("ecv", 0) < 90 or m.get("gs", 0) > 2:
            continue  # Menge nur an Tagen, an denen beide Seiten vollständig sind
        n += 1
        S = [S[0] + w["ein"], S[1] + m["ein"], S[2] + w["eout"], S[3] + m["eout"]]
    res.update({"in": round(S[0] / S[1], 3) if S[1] >= 5000 else None, "out": round(S[2] / S[3], 3) if S[3] >= 5000 else None,
                "falsch": [None if x is None else round(x, 3) for x in _wrong(Z)], "tage": n})
    res["ok"] = (all(x is None or EN_CHECK[0] <= x <= EN_CHECK[1] for x in (res["in"], res["out"]))
                 and all(x is None or x <= EN_WRONG for x in res["falsch"]))
    return res


def main():
    ap = argparse.ArgumentParser(description="Akku-Tagesarchiv aus der HA-Datenbank (nur lesend) für „Tag abspielen“.")
    ap.add_argument("--day"); ap.add_argument("--catchup", type=int, default=9)
    ap.add_argument("--out", default=DEFAULT_OUT); ap.add_argument("--db", default=DEFAULT_DB)
    ap.add_argument("--prefix", default="byd"); ap.add_argument("--tz")
    ap.add_argument("--energy-in"); ap.add_argument("--energy-out"); ap.add_argument("--energy-check", action="store_true")
    ap.add_argument("--logs"); ap.add_argument("--logs-today", action="store_true")
    ap.add_argument("--version", action="version", version=VERSION)
    x = ap.parse_args()
    energy = (x.energy_in, x.energy_out) if (x.energy_in or x.energy_out) else None
    if x.energy_check:
        c = energy_check(x.out, x.db, energy, x.tz)
        _say(f"Zähler/BMS über {c['tage']} Tage: geladen {c['in']}, entladen {c['out']} (erwartet ≈ 1,0–1,1); "
              f"in der Gegenrichtung gezählt: {c['falsch']} (höchstens {EN_WRONG}) – {'passt' if c['ok'] else 'passt NICHT'}")
        if not c["ok"]:
            sys.exit(1)
        return
    if x.logs_today:
        r = logs_today(x.out, x.db, x.logs, x.prefix, x.tz)
        _say(r["text"])
        if r.get("warn"):
            sys.exit(1)
        return
    r = run(x.out, x.db, x.prefix, x.tz, x.day, x.catchup, allow_today=os.path.abspath(x.out) != os.path.abspath(DEFAULT_OUT),
            energy=energy, logs=x.logs, logs_budget=LOGS_BUDGET)
    _say(r["text"])
    if r.get("warn"):
        sys.exit(r["warn"])  # Exit ≠ 0 → Meldung der Automation des Paketteils


if __name__ == "__main__":
    main()
