"""Tagesarchiv schreiben – AUTOMATISCH ERZEUGT aus archiv/akku_archiv.py des Kartenpakets „HA BYD HVS/HVM Logger“
(tools/bmslog_vendor.py). Nicht von Hand ändern: Änderungen im Paket-Skript machen und neu erzeugen.

In Home Assistant: Ausgaben gehen ins Protokoll (_say), Wartezeiten enden sofort, wenn STOP gesetzt ist (_sleep).
"""
# ruff: noqa
import argparse
import json
import os
import re
import sqlite3
import sys
import time
from datetime import date, datetime, timedelta

try:
    from zoneinfo import ZoneInfo
except ImportError:  # sehr altes Python
    ZoneInfo = None


import logging as _logging
import threading as _threading

_LOGGER = _logging.getLogger(__name__)
STOP = _threading.Event()  # gesetzt → laufendes Lesen bricht bei der nächsten Wartezeit ab


def _say(*args, **kwargs):
    """print-Ersatz: eine Zeile ins Protokoll (Debug), Fehler-Ausgaben als Warnung."""
    text = " ".join(str(a) for a in args)
    if kwargs.get("file") is not None:
        _LOGGER.warning(text)
    elif text:
        _LOGGER.debug(text)


def _sleep(seconds):
    """time.sleep-Ersatz, der beim Stopp sofort abbricht."""
    if STOP.wait(seconds):
        raise SystemExit("abgebrochen (Integration entladen oder Home Assistant fährt herunter)")

VERSION = "1.4.0"
DEFAULT_OUT, DEFAULT_DB = "/config/byd_hvs_logger/archiv", "/config/home-assistant_v2.db"
LOCK = ".akku_archiv.lock"      # Sperrdatei im Archivordner (Skript und Begleit-Integration)
LOCK_MAX_S = 3600               # ältere Sperrdatei gilt als Rest eines abgebrochenen Laufs
B64 ="ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
STEP = 120
IX = 4                          # Stand der Tageskennzahlen im Index (älter → nachrechnen)
FULL_MV, EMPTY_MV = 3640, 2865  # das BMS setzt 100 % bei höchster Zelle ≈ 3,65 V, 1 % bei tiefster Zelle ≈ 2,85 V
PAIR_DAYS, PAIR_OTHER = 7, 0.15  # Kapazitäts-Messung: höchstens 7 Tage, Gegenrichtung höchstens 15 %
GAP, BRIDGE = 600, 1800         # Lücken zwischen zwei Abfragen: bis GAP normal, bis BRIDGE nur bei gleicher Leistung (s)
TZ = None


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
    """Ausgleich als Hex wie byd_hvs (Zeichen 0 = Zellen 1–4, höchstes Bit = niedrigste Zelle) → 0/1 je Zelle."""
    out = []
    for ch in h:
        v = int(ch, 16)
        out += [(v >> 3) & 1, (v >> 2) & 1, (v >> 1) & 1, v & 1]
    return out


def day_metrics(o):
    """Energie, Kapazitäts-Anker und Ausgleich eines Tages (aus der Tagesdatei), für „Verlauf & Bericht“.

    ein/eout   geladen/entladen (Wh); ecv = Anteil des Tages mit Leistungswerten (%), gs = Änderung des Ladestands
               in Lücken ohne Leistungswerte (Punkte) – dann fehlt dort Energie
    kd/ks      Entladeenergie (Wh) und SOC-Punkte dabei, nur im mittleren Bereich 30–95 % ohne Sprünge – daraus die
               kWh je 100 %, mit denen das BMS rechnet
    an         Anker [[t, "v"|"l", ein bis dahin, eout bis dahin, soc]]: v = voll (höchste Zelle ≥ FULL_MV oder
               SOC ≥ 99,5 %), l = leer (tiefste Zelle ≤ EMPTY_MV bei SOC < 30 % oder SOC ≤ 2 %). Dort setzt das BMS
               seinen Ladestand auf 100 % bzw. 1 % – die Energie zwischen zwei Ankern ist die tatsächlich nutzbare.
    bm/bn      je Turm und Modul: Ausgleich in Minuten je Zelle (Ø) und Zahl der Zellen, die ausgeglichen wurden
    """
    dts, soc, p, lo, cv, bal = o["dt"], o["soc"], o["p"], o["lo"], o["cv"], o.get("bal") or []
    n = len(dts)
    per0 = int(o.get("per") or 0)
    towers = o.get("towers") or [{"t": 1, "modules": int(o.get("cells") or 0) // per0 if per0 else 0, "per": per0}]
    ein = eout = kd = ks = gs = 0.0
    cov = 0
    an = []
    arm_v = arm_l = True
    prev_v = prev_l = None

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

    for i in range(n):
        if i:
            g, pp, pn = dts[i] - dts[i - 1], p[i - 1], p[i]
            s0, s1 = soc[i - 1], soc[i]
            e = None
            if 0 < g <= GAP and pp is not None:
                e = pp * g / 3600.0
            elif GAP < g <= BRIDGE and pp is not None and pn is not None and abs(pn - pp) <= max(300, 0.35 * abs(pp)):
                e = (pp + pn) / 2 * g / 3600.0  # Lücke bei gleichmäßiger Leistung überbrücken (z. B. Neustart)
            if e is not None:
                cov += g
                if e > 0:
                    eout += e
                else:
                    ein -= e
                if (g <= 300 and pp > 100 and pn is not None and pn > 100 and s0 is not None and s1 is not None
                        and s1 >= 30 and s0 <= 95 and 0 <= s0 - s1 <= 3):
                    kd += e
                    ks += s0 - s1
            elif s0 is not None and s1 is not None:
                gs += abs(s1 - s0)  # Ladestand hat sich in einer nicht überbrückten Lücke geändert
        s = soc[i]
        if s is not None:
            if s < 70:
                arm_v = True
            if s > 30:
                arm_l = True
        f, m = is_full(i), is_empty(i)
        # nur am Übergang (nicht am Tagesbeginn mitten in einem vollen bzw. leeren Abschnitt)
        if f and prev_v is False and arm_v:
            an.append([int(o["t0"] + dts[i]), "v", int(round(ein)), int(round(eout)), s])
            arm_v = False
        if m and prev_l is False and arm_l:
            an.append([int(o["t0"] + dts[i]), "l", int(round(ein)), int(round(eout)), s])
            arm_l = False
        prev_v, prev_l = f, m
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
    return {"ix": IX, "ein": int(round(ein)), "eout": int(round(eout)), "ecv": int(round(100 * cov / 86400)), "gs": round(gs, 1),
            "kd": int(round(kd)), "ks": round(ks, 1), "an": an, "bm": bm, "bn": bn}


def _metrics(o):
    try:
        return day_metrics(o)
    except (KeyError, IndexError, TypeError, ValueError, ZeroDivisionError):
        return {"ix": IX}


def capacity_pairs(idx):
    """Messungen der nutzbaren Kapazität aus den Ankern: Energie von leer bis voll (geladen) bzw. von voll bis leer
    (entnommen), über höchstens PAIR_DAYS Tage, alle Tage dazwischen vollständig (ecv ≥ 90 %, gs ≤ 2) und kaum
    Energie in der Gegenrichtung (≤ PAIR_OTHER). Ergebnis am Tag des zweiten Ankers:
    km = [{a, b (Unix-s), k ("l" = leer→voll, "v" = voll→leer), e (netto Wh), x (Gegenrichtung Wh), sa, sb (SOC)}].
    Gibt True zurück, wenn sich etwas geändert hat."""
    days = sorted(d for d, e in idx.items() if e.get("ix") == IX and "ein" in e)
    cin = cout = 0.0
    anchors, ok_days = [], set()
    for day in days:
        e = idx[day]
        for a in e.get("an") or []:
            anchors.append((a[0], a[1], cin + a[2], cout + a[3], day, a[4]))
        cin += e["ein"]
        cout += e["eout"]
        if e.get("ecv", 0) >= 90 and e.get("gs", 0) <= 2:
            ok_days.add(day)
    res = {}
    for x, y in zip(anchors, anchors[1:]):
        if x[1] == y[1]:
            continue
        d0, d1 = date.fromisoformat(x[4]), date.fromisoformat(y[4])
        if (d1 - d0).days > PAIR_DAYS or not all((d0 + timedelta(days=k)).isoformat() in ok_days for k in range((d1 - d0).days + 1)):
            continue
        ein, eout = y[2] - x[2], y[3] - x[3]
        main, other = (ein, eout) if x[1] == "l" else (eout, ein)
        if main <= 0 or other > PAIR_OTHER * main:
            continue
        res.setdefault(y[4], []).append({"a": x[0], "b": y[0], "k": x[1], "e": int(round(main - other)),
                                         "x": int(round(other)), "sa": x[5], "sb": y[5]})
    changed = False
    for day in days:
        new = res.get(day)
        if idx[day].get("km") != new:
            if new:
                idx[day]["km"] = new
            else:
                idx[day].pop("km", None)
            changed = True
    return changed


def backfill(out_dir, idx, budget=25.0):
    """Ältere Tage ohne aktuelle Kennzahlen (Modul-Abstand, Energie, Ausgleich) aus den Tagesdateien nachrechnen,
    höchstens budget Sekunden je Lauf."""
    start, n = time.time(), 0
    for day in sorted(idx, reverse=True):  # neueste zuerst – die braucht die Karte zuerst
        e = idx[day]
        if e.get("ix") == IX:
            continue
        if time.time() - start > budget:
            break
        path = os.path.join(out_dir, day.replace("-", "") + ".json")
        try:
            o = json.load(open(path))
        except (OSError, ValueError):
            o = None
        summ = met = None
        if o:
            try:
                summ = module_summary(o)
            except (KeyError, IndexError, TypeError, ValueError):
                summ = None
            met = _metrics(o)
        if summ or "md" not in e:
            e.update(summ or {"md": None})  # None = nicht möglich, nicht jedes Mal neu versuchen
        e.update(met or {"ix": IX})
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
    for i in range(5):
        try:
            c = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=20)
            c.execute("PRAGMA query_only = 1")
            return c
        except sqlite3.OperationalError:
            _sleep(2 + i * 2)
    raise SystemExit("Datenbank nicht lesbar (nur SQLite wird unterstützt)")


def discover(con, prefix):
    """Türme/Module aus states_meta: {t: [entity_id Modul 1, 2, …]}"""
    rx = re.compile(rf"^sensor\.{re.escape(prefix)}_tower_(\d+)_module_(\d+)$")
    found = {}
    for (eid,) in con.execute("SELECT entity_id FROM states_meta WHERE entity_id LIKE ?", (f"sensor.{prefix}_tower_%_module_%",)):
        m = rx.match(eid)
        if m:
            found.setdefault(int(m.group(1)), {})[int(m.group(2))] = eid
    return {t: [mods[k] for k in sorted(mods)] for t, mods in sorted(found.items())}


def rows(con, eid, a, b, attrs=False):
    """Zeilen eines Sensors im Zeitraum [a, b) plus die letzte davor (für Treppenwerte am Tagesbeginn)."""
    m = con.execute("SELECT metadata_id FROM states_meta WHERE entity_id = ?", (eid,)).fetchone()
    if not m:
        return []
    sel = ("SELECT s.last_updated_ts, s.state, a.shared_attrs FROM states s LEFT JOIN state_attributes a "
           "ON s.attributes_id = a.attributes_id" if attrs else "SELECT s.last_updated_ts, s.state, NULL FROM states s")
    before = con.execute(sel + " WHERE s.metadata_id = ? AND s.last_updated_ts < ? ORDER BY s.last_updated_ts DESC LIMIT 1", (m[0], a)).fetchall()
    within = con.execute(sel + " WHERE s.metadata_id = ? AND s.last_updated_ts >= ? AND s.last_updated_ts < ? ORDER BY s.last_updated_ts", (m[0], a, b)).fetchall()
    return [tuple(r) for r in before] + [tuple(r) for r in within]


def num(s):
    try:
        return float(s)
    except (TypeError, ValueError):
        return None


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
    oth = {k: [(ts, num(s)) for ts, s, _ in rows(con, f"sensor.{prefix}_{name}", a, b)]
           for k, name in (("soc", "state_of_charge"), ("p", "power"), ("u", "battery_voltage"), ("tmin", "min_temperature"), ("tmax", "max_temperature"))}
    bals = [[(ts, s) for ts, s, _ in rows(con, f"sensor.{prefix}_tower_{m['t']}_balancing_status", a, b)] for m in meta]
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
    out = []
    for k in sorted(W):
        t, cells, lo = W[k]
        g = {key: step_at(oth[key], t + 30, optr[key]) for key in oth}
        bl = []
        for i, ser in enumerate(bals):
            v = step_at(ser, t + 30, bptr[i])
            bl.append(v.lower() if hexok(v) else "")
        out.append({"t": t, "cells": cells, "lo": lo, **g, "bal": bl})
    socs = [x["soc"] for x in out if x["soc"] is not None]
    return out, stats, socs, meta


def write_day(out_dir, d, samples, stats, socs, meta, idx):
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
    # Logger-Werte vor dem ersten HA-Wert behalten – nur bei gleichem Aufbau (Zellzahl, Format)
    if old and old.get("dt") and old.get("cells") == ncells and old.get("v", 1) == o["v"]:
        for i, dt in enumerate(old["dt"]):
            t = old["t0"] + dt
            if t < first - STEP:
                x = {k: old[k][i] for k in ("soc", "p", "u", "tmin", "tmax", "lo", "cv", "bal")}
                x["t"] = t
                keep.append(x)
        if keep:
            src = ["logger", "ha"]
    t0 = int(keep[0]["t"] if keep else first)
    o["t0"] = t0
    for x in keep:
        o["dt"].append(int(x["t"]) - t0)
        for k in ("soc", "p", "u", "tmin", "tmax", "lo", "cv", "bal"):
            o[k].append(x[k])
    for x in samples:
        o["dt"].append(int(x["t"]) - t0)
        o["soc"].append(round(x["soc"], 1) if x["soc"] is not None else None)
        o["p"].append(int(round(x["p"])) if x["p"] is not None else None)
        o["u"].append(int(round(x["u"] * 10)) if x["u"] is not None else None)
        o["tmin"].append(x["tmin"]); o["tmax"].append(x["tmax"])
        o["lo"].append(int(round(x["lo"]))); o["cv"].append(enc(x["cells"]))
        o["bal"].append("|".join(x["bal"]) if multi else x["bal"][0])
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
                          "src": "+".join(src), "complete": True, **(summ or {"md": None}), **_metrics(o)}
    return len(o["dt"]), "+".join(src)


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


def run(out=DEFAULT_OUT, db=DEFAULT_DB, prefix="byd", tzname=None, day=None, catchup=9, allow_today=False):
    """Ein Lauf: die letzten `catchup` vollständigen Tage ohne HA-Daten nachholen (oder genau `day`), Kennzahlen
    älterer Tage nachrechnen, index.json schreiben. allow_today: den laufenden Tag zulassen (nur für Testordner).
    Ergebnis: {"done": ["JJJJ-MM-TT (n Schritte, src)", …], "filled": n, "skipped": bool, "text": "archiviert: …"}.
    Fehler (Datenbank nicht lesbar, keine Modul-Sensoren …) als SystemExit mit dem Grund."""
    global TZ
    TZ = None
    tzname = tzname or ha_timezone(db)
    if tzname and ZoneInfo:
        try:
            TZ = ZoneInfo(tzname)
        except Exception:
            TZ = None
    os.makedirs(out, exist_ok=True)
    lock = take_lock(out)
    if not lock:
        return {"done": [], "filled": 0, "skipped": True, "text": "übersprungen – das Archiv wird gerade geschrieben"}
    try:
        return _run(out, db, prefix, day, catchup, allow_today)
    finally:
        try:
            os.remove(lock)
        except OSError:
            pass


def _run(out, db, prefix, day, catchup, allow_today):
    idx_path = os.path.join(out, "index.json")
    try:
        idx = {e["day"]: e for e in json.load(open(idx_path))}
    except (OSError, ValueError):
        idx = {}
    today = datetime.now(TZ).date() if TZ else date.today()
    if day:
        days = [date.fromisoformat(day)]
        if days[0] >= today and not allow_today:
            sys.exit("Heute ist noch nicht vollständig – nur mit --out in einen Testordner")
    else:
        days = [today - timedelta(days=i) for i in range(catchup, 0, -1)]
        days = [d for d in days if "ha" not in str(idx.get(d.isoformat(), {}).get("src", ""))]
    filled = backfill(out, idx)  # unabhängig von der Datenbank
    con = connect(db)
    try:
        layout = discover(con, prefix)
        if not layout:
            sys.exit(f"Keine Modul-Sensoren sensor.{prefix}_tower_<t>_module_<m> in der Datenbank – byd_hvs mit „Module zusammenfassen“ einrichten.")
        done = []
        for d in days:
            r = build(con, d, layout, prefix)
            if not r:
                continue
            n, src = write_day(out, d, *r, idx)
            done.append(f"{d.isoformat()} ({n} Schritte, {src})")
    finally:
        con.close()
    paired = capacity_pairs(idx)
    if done or filled or paired:
        tmp = idx_path + ".tmp"
        with open(tmp, "w") as fh:
            json.dump(sorted(idx.values(), key=lambda e: e["day"]), fh, separators=(",", ":"))
        os.replace(tmp, idx_path)
    text = "archiviert: " + (", ".join(done) if done else "nichts Neues") + (f"; Kennzahlen für {filled} ältere Tage nachgerechnet" if filled else "")
    return {"done": done, "filled": filled, "skipped": False, "text": text}


def main():
    ap = argparse.ArgumentParser(description="Akku-Tagesarchiv aus der HA-Datenbank (nur lesend) für „Tag abspielen“.")
    ap.add_argument("--day"); ap.add_argument("--catchup", type=int, default=9)
    ap.add_argument("--out", default=DEFAULT_OUT); ap.add_argument("--db", default=DEFAULT_DB)
    ap.add_argument("--prefix", default="byd"); ap.add_argument("--tz")
    ap.add_argument("--version", action="version", version=VERSION)
    x = ap.parse_args()
    r = run(x.out, x.db, x.prefix, x.tz, x.day, x.catchup, allow_today=os.path.abspath(x.out) != os.path.abspath(DEFAULT_OUT))
    _say(r["text"])


if __name__ == "__main__":
    main()
