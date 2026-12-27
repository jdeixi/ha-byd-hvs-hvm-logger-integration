"""Diagnose zum Herunterladen (ab 0.8.0): Einstellungen → Geräte & Dienste → BYD HVS/HVM Logger → ⋮ →
„Diagnosedaten herunterladen“.

Die Datei ist dafür gedacht, sie in einem Forum oder einem GitHub-Issue anzuhängen. Deshalb steht nichts Persönliches
drin: keine Seriennummer, keine Adresse des Akkus (ab 0.9.0 eine eigene Einstellung – hier steht nur, ob sie gesetzt
ist), kein Ordner, keine Namen von Automationen, kein Inhalt von Text-Helfern. Meldungen in freiem Text werden vorher
bereinigt (``_sauber``); Entitäts-IDs, etwa von den gewählten Energiezählern, stehen ohne Seriennummern, Gerätekennungen
und lange Ziffernfolgen drin (``_kennung``). Zum Schluss geht beides über jeden Text der Datei (ab 1.5.3 bzw. 1.5.4): Die
Prüfung nennt abgeschaltete Sensoren von byd_hvs mit ihrer Entitäts-ID, und die kann die Seriennummer enthalten (B-225),
ein Fehlertext kann eine ID mitten im Satz nennen (B-231). Ab 1.5.5 auch ohne Rechner- und Benutzernamen einer Datenbank im
Netz und ohne Ordner in Fehlern des Paket-Skripts (B-235).
"""

from __future__ import annotations

import os
import re
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import __version__ as HA_VERSION
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from homeassistant.loader import async_get_integration

from . import adresse, pruefung
from .const import (ARCHIV_SERVICE, BMS_DB_OLD, BMS_DEFAULT, BMS_SERVICE, BYD_DOMAIN, CONF_ARCHIV_SOURCE, CONF_BMS,
                    CONF_BMS_SOURCE, CONF_ENERGY_IN, CONF_ENERGY_OUT, CONF_HOST, CONF_LOGS_DIR, CONF_MODUL_TAUSCH,
                    CONF_POLL, CONF_PORT, DOMAIN)

# zweites Netz, falls so ein Schlüssel doch einmal in die Daten gerät
_SCHWAERZEN = {CONF_LOGS_DIR, CONF_HOST, CONF_PORT, "host", "ip_address", "port", "serial", "serial_number", "seriennummer",
               "title", "unique_id"}

_IP = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?\b")
# Seriennummern: allein im Text (groß) oder als Teil einer Entitäts-ID (dort klein: „sensor.byd_<Nummer>_modules“, B-225).
# Dieses und die folgenden Muster gibt es auch in 2.0 (byd_hvs_manager/diagnostics.py): Änderungen immer dorthin weitergeben.
_SERIE = re.compile(r"(?<![A-Za-z0-9])[A-Z0-9]{14,}(?![A-Za-z0-9])"
                    r"|(?<=[._])(?=(?:[a-z]*\d){6})[a-z0-9]{14,}(?![A-Za-z0-9])")
# Volle MAC-Adresse in einer Entitäts-ID, wie bei vielen Steckdosen und Stromzählern (B-231): 12 Hex-Zeichen am Stück mit
# mindestens einer Ziffer, oder 6 bis 8 Paare mit Unterstrichen, darunter ein Buchstabe (sonst wäre es eher Datum und Uhrzeit)
_MAC = re.compile(r"(?<=[._])(?:(?=[a-f]*\d)[0-9a-f]{12}|(?=[a-f_]*\d)(?=(?:\d\d_){0,7}(?:[a-f][0-9a-f]|\d[a-f])(?![A-Za-z0-9]))"
                  r"(?:[0-9a-f]{2}_){5,7}[0-9a-f]{2})(?![A-Za-z0-9])")
# Andere Kennung eines Geräts: ein ganzer Wortteil mit 10 bis 13 Zeichen, darunter mindestens vier Ziffern, und auf eine Ziffer
# folgt irgendwo ein Buchstabe. „gen24“, „stecker1plus1pm“, „ladeenergie“ und „speicher2026“ sind keine; ausgenommen sind Jahreszahl
# mit Wort („2026winter“) und Typnamen von Shelly („shelly3em63g3“). Kürzere oder solche mit weniger Ziffern bleiben: Sie sind von
# gewöhnlichen Namen kaum zu unterscheiden
_GERAET = re.compile(r"(?<=[._])(?!(?:19|20)\d\d[a-z]+(?![a-z0-9])|shelly)(?=[a-z0-9]*\d[a-z])(?=(?:[a-z]*\d){4})"
                     r"[a-z0-9]{10,13}(?![A-Za-z0-9])")
_ENTITAET = re.compile(r"[a-z_]+\.[a-z0-9_]+")  # ein Text, der nur aus einer Entitäts-ID besteht
# Entitäts-ID mitten in einem Satz. Nur diese Arten: Sonst träfe es auch Rechnernamen und Abkürzungen
_ID_IM_SATZ = re.compile(r"\b(?:automation|binary_sensor|button|input_[a-z]+|number|script|select|sensor|switch|timer)"
                         r"\.[a-z0-9_]+")
_ZAHL = re.compile(r"-?\d+\.\d+")  # „3.4499999999999997“ (Rundungsrest eines Helfers) ist keine Nummer
_PFAD = re.compile(r"(?<![\w.])/(?:[\w.@-]+/)+[\w.@-]*")  # mindestens zwei Ebenen: /share/x, /config/y.db
# Ordner der Tageslogs in den Meldungen von archiv_core (B-234). An der Meldung erkannt, nicht nur an der Einstellung (_ordner): Die
# letzte Meldung nennt den früheren Ordner noch, wenn das Feld geleert oder geändert ist, und schreibt das Paket-Skript, kennt die
# Integration ihn gar nicht. _SPEICHER: Einhängepunkt darüber, auch hinter einem Link. _DATEI: Schreibfehler, dort steht der Pfad in
# Anführungszeichen und mit Sonderzeichen in Python-Schreibweise („\xa0“). Bis zum letzten Ende der Meldung, nicht bis zum ersten:
# Der Ordner kann selbst „ fehlt (“ heißen oder mit einem Datum wie eine Datei beginnen (B-235). Deshalb erst _SPEICHER, dann _ZIEL
_ZIEL = re.compile(r"(?<=Zielordner )/(?:.*(?= (?:liegt unter www|lag bisher auf dem|fehlt \(|ist nicht beschreibbar))|.*)", re.S)
_SPEICHER = re.compile(r"(?<=eingebundenen Speicher )/(?:.*(?=, der jetzt nicht da ist)|.*)", re.S)
_DATEI = re.compile(r"(?<=(['\"]))/(?:(?:\\.|(?!\1)[^\\\n])*?/)??(?=\d{8}_(?:BATT|BYD_BMS\d\w*)\.log(?:\.tmp)?\1)")
# Jeder andere Pfad in Anführungszeichen, auch mit Leerzeichen und Sonderzeichen (_PFAD endet dort). Nur Orte im
# Konfigurationsordner in der Form, wie Paket, Integration und Home Assistant sie benutzen (_EIGEN, ohne den Ordner davor), bleiben
# lesbar: „…byd_hvs_logger/archiv/index.json“ hilft bei der Fehlersuche
_ZITAT = re.compile(r"(['\"])(/(?:\\.|(?!\1)[^\\\n])*)\1")
_EIGEN = re.compile(r"(?:byd_hvs_logger(?:/(?:archiv|bmslog))?|scripts)(?:/\.?\w+\.(?:json|db|lock|py)(?:\.(?:lock|tmp))?)?"
                    r"|custom_components(?:/byd_hvs(?:_logger)?(?:/[\w.]+)*)?|\.storage(?:/(?:byd_hvs_logger[\w.]*|core\.config))?"
                    r"|(?:home-assistant_v2|byd_bmslog)\.db(?:[.-]\w+)*|akku_archiv\.py|configuration\.yaml")
# Tagesarchiv durch das Paket-Skript (B-235). _BEFEHL: Bricht shell_command ab, nennt HA den Befehl, wie er in der YAML-Datei steht,
# samt „--logs <Ordner>“. _ARGUMENTE: Mit fehlenden Anführungszeichen oder einem Tippfehler nennt das Skript den Ordner oder den Rest
# davon. Von beiden bleiben nur die Namen der bekannten Optionen (_OPTION); „--…“ am Anfang steht für eine, die es so nicht gibt.
# _VORLAGE, _SHELL: Mit falschen Anführungszeichen oder „&“ im Ordner nennt schon Jinja oder die Shell ein Stück davon. _SPERRE:
# neben den Meldungen oben der einzige Pfad des Skripts ohne Anführungszeichen
_BEFEHL = re.compile(r"(?<=command: `).*(?=`)", re.S)
_ARGUMENTE = re.compile(r"(?<=ambiguous option: )[^\n]+(?= could match )"
                        r"|(?:(?<=unrecognized arguments: )|(?<=invalid int value: )|(?<=ignored explicit argument ))[^\n]+")
_OPTION = re.compile(r"(?<![\w-])--(?:…|(?:energy-(?:in|out|check)|logs(?:-today)?|catchup|day|out|db|prefix|tz|version)(?![\w-]))")
_VORLAGE = re.compile(r"\b(Template\w*Error|UndefinedError): ([^\n]+)")
_SHELL = re.compile(r"((?:^|Fehler: )(?:/[\w.-]+)*/\w*sh: )(?!(?:(?:line )?\d+: )?python[\d.]*: )([^\n]+)", re.M)
_SPERRE = re.compile(r"(?<=Sperrdatei )(?!…).*(?= lässt sich nicht anlegen)", re.S)
# Fehler einer Datenbank im Netz (MariaDB, PostgreSQL) nennen Rechner und Benutzer (B-235): Nur Art und Nummer bleiben, bei PostgreSQL
# (keine Nummer) der Grund, und was hinter dem Hinweis von SQLAlchemy steht. Schon bereinigte Texte lassen _DB und _SPERRE stehen
# (_sauber läuft zweimal)
_DB = re.compile(r"(\((?:MySQLdb|pymysql|aiomysql|mariadb|mysql\.connector|cymysql|asyncmy|psycopg2?|asyncpg|pg8000|pyodbc)[\w.]*\))"
                 r"(?! (?:\(\d+, )?…)( \(\d+,)?(.*?)(?:\(Background on this error at: \S*?\)|\Z)", re.S)
# Fester Wortlaut, der bei _DB, _SHELL und _VORLAGE hinter „…“ stehen bleibt, nie freier Text. Der Container von Home Assistant hat
# eigene Texte (musl, busybox: „Host is unreachable“, „syntax error: …“), am 26.12.2026 dort abgelesen
_GRUND = re.compile(r"Connection (?:refused|timed out|reset by peer)|Operation timed out|No route to host|Host is unreachable"
                    r"|Network (?:is )?unreachable|timeout expired|password authentication failed|no pg_hba\.conf entry"
                    r"|could not translate host name|Name or service not known|Name does not resolve|too many clients already"
                    r"|remaining connection slots are reserved|SSL SYSCALL error: EOF detected"
                    r"|(?:server closed the connection|SSL connection has been closed) unexpectedly|the connection is closed"
                    r"|the database system is (?:starting up|shutting down|in recovery mode)|terminating connection"
                    r"|statement timeout|does not exist|No such file or directory|no such file|not found|Permission denied"
                    r"|[Ss]yntax error(?:: [Uu]nterminated quoted string)?|No filter named|[Uu]nexpected end of template"
                    r"|expected token|unexpected char|is undefined")
_HELFER = re.compile(r"^(input_select|input_boolean|input_number|input_datetime|input_text|timer)\.akku_\w+$")
_PAKET_AUTO = re.compile(r"^automation\.(akku|byd)_\w+$")
_PAKET_BP = re.compile(r"(^|/)((fronius_|byd_)?akku_\w+)\.yaml$")
# Sensoren von byd_hvs, deren Wert bei der Fehlersuche hilft und nichts über die Anlage verrät
_BYD_WERTE = ("towers", "modules", "battery_type_string", "bmu_firmware", "bms_firmware", "inverter_type", "param_t")


def _sauber(text: Any, weg: tuple[str, ...] = (), namen: tuple[str, ...] = ()) -> Any:
    """Freien Text bereinigen: Datenbank im Netz, Befehle des Paket-Skripts, Ordner in den Meldungen des Tagesarchivs, Pfade in
    Anführungszeichen, bekannte Ordner (``weg``), der Name des Akkus im Netz (``namen``), IP-Adressen, Pfade, Kennungen in
    Entitäts-IDs, Seriennummern. In dieser Reihenfolge: „<Kennung>“ mitten in einem Ordner oder Rechnernamen
    ließe den Rest davon stehen, mitten in einer Entitäts-ID den Rest der ID."""
    if not isinstance(text, str):
        return text

    def eigen(p: str) -> bool:  # bekannter Ort direkt in einem Ordner aus weg (Konfigurationsordner)
        return p == "/" or any(w.endswith("/") and p.startswith(w) and _EIGEN.fullmatch(p[len(w):]) for w in weg if w)

    def grund(t: str) -> str:
        return " ".join(["…", *_GRUND.findall(t)[:1]])

    def optionen(m: re.Match) -> str:
        fremd = m[0].startswith(("-", "–")) and not _OPTION.match(m[0])
        return " ".join(["…", *(["--…"] if fremd else []), *_OPTION.findall(m[0])])

    text = _DB.sub(lambda m: f"{m[1]}{m[2]} …)" if m[2] else f"{m[1]} {grund(m[3])}", text)
    text = _ARGUMENTE.sub(optionen, _BEFEHL.sub(optionen, text))
    text = _VORLAGE.sub(lambda m: f"{m[1]}: {grund(m[2])}", text)
    text = _SHELL.sub(lambda m: m[1] + grund(m[2]), text)
    text = _SPERRE.sub(lambda m: m[0] if eigen(m[0]) else "…", text)
    text = _DATEI.sub("…/", _ZIEL.sub("…", _SPEICHER.sub("…", text)))
    text = _ZITAT.sub(lambda m: m[0] if eigen(m[2]) else f"{m[1]}<Pfad>{m[1]}", text)
    for w in sorted((w for w in weg if w), key=len, reverse=True):
        text = text.replace(w, "…")
    text = _IP.sub("<Adresse>", text)  # samt Port
    for n in sorted((n for n in namen if n), key=len, reverse=True):
        # als ganzes Wort und ohne Rücksicht auf Groß/Klein: ein Akku namens „byd“ soll „byd_hvs“ nicht zerlegen
        text = re.sub(r"(?<![\w.-])" + re.escape(n) + r"(?::\d+)?(?![\w-])", "<Adresse>", text, flags=re.IGNORECASE)
    text = _PFAD.sub("<Pfad>", text)
    return _SERIE.sub("<Kennung>", _kennungen(text))


def _ordner(einstellung: Any) -> tuple[str, ...]:
    """Der Ordner für die Tageslogs, wie er gespeichert ist und wie ihn die Meldungen nennen (``archiv_core.logs_target``:
    ohne „/“ am Ende). Sonst bliebe bei einem Ordner mit Leerzeichen ein Teil des Namens stehen (B-234)."""
    p = str(einstellung or "").strip()
    formen = dict.fromkeys((p, os.path.abspath(os.path.expanduser(p)))) if p else ()
    return tuple(x for x in formen if x.strip("/"))  # nie „/“ allein, auch nicht aus „/share/..“


def _tief(o: Any, f: Any) -> Any:
    """``f`` auf jeden Text in ``o`` anwenden (Wörterbücher, Listen); Schlüssel und reine Kommazahlen bleiben."""
    if isinstance(o, dict):
        return {k: _tief(v, f) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_tief(v, f) for v in o]
    return f(o) if isinstance(o, str) and not _ZAHL.fullmatch(o) else o


def _kennung(entity_id: Any) -> Any:
    """Entitäts-ID ohne Seriennummer, Gerätekennung und lange Ziffernfolgen (eine geteilte Nummer: „…_abc123_2103260012_…“)."""
    if not isinstance(entity_id, str):
        return entity_id
    return re.sub(r"\d{6,}", "<Nr>", _GERAET.sub("<Kennung>", _MAC.sub("<Kennung>", _SERIE.sub("<Kennung>", entity_id))))


def _kennungen(text: str) -> str:
    """``_kennung`` auf einen Text, der eine Entitäts-ID ist, sonst auf jede, die darin vorkommt."""
    return _kennung(text) if _ENTITAET.fullmatch(text) else _ID_IM_SATZ.sub(lambda m: _kennung(m[0]), text)


def _zeit(dt) -> str | None:
    return dt.isoformat(timespec="seconds") if dt else None


async def _version(hass: HomeAssistant, domain: str) -> str | None:
    try:
        return str((await async_get_integration(hass, domain)).version or "") or None
    except Exception:  # noqa: BLE001 – nicht installiert
        return None


def _byd(hass: HomeAssistant) -> dict[str, Any]:
    """Was byd_hvs an Sensoren hat – Zahlen je Art und ein paar unverfängliche Werte."""
    arten: dict[str, list[int]] = {}
    werte: dict[str, str] = {}
    for e in er.async_get(hass).entities.values():
        if e.platform != BYD_DOMAIN or e.domain != "sensor":
            continue
        uid = re.sub(r"^byd_[^_]*_", "", str(e.unique_id or ""))  # ohne Seriennummer (byd_hvs kennt auch „byd__…“ ohne)
        art = re.sub(r"\d+", "#", uid)
        z = arten.setdefault(art, [0, 0])
        z[0] += 1
        z[1] += 0 if e.disabled_by else 1
        if uid in _BYD_WERTE and (st := hass.states.get(e.entity_id)) is not None:
            werte[uid] = st.state
    return {"arten": {k: f"{v[1]} von {v[0]} aktiv" for k, v in sorted(arten.items())}, "werte": werte}


def _automationen(hass: HomeAssistant) -> list[dict[str, Any]]:
    """Automationen des Pakets: aus einem Blueprint des Pakets oder mit dem üblichen Namen automation.akku_…"""
    try:
        from homeassistant.components.automation import blueprint_in_automation  # noqa: PLC0415
    except Exception:  # noqa: BLE001
        blueprint_in_automation = None  # type: ignore[assignment]
    out = []
    for st in hass.states.async_all("automation"):
        bp = None
        if blueprint_in_automation is not None:
            try:
                bp = blueprint_in_automation(hass, st.entity_id)
            except Exception:  # noqa: BLE001
                bp = None
        m = _PAKET_BP.search(bp or "")
        eigen = bool(_PAKET_AUTO.match(st.entity_id))
        if not m and not eigen:
            continue
        lt = st.attributes.get("last_triggered")
        out.append({"blueprint": f"{m.group(2)}.yaml" if m else None,
                    "entity_id": _kennung(st.entity_id) if eigen else "(eigener Name)", "zustand": st.state,
                    "zuletzt_ausgeloest": lt.isoformat(timespec="seconds") if hasattr(lt, "isoformat") else (str(lt) if lt else None)})
    return sorted(out, key=lambda a: (a["blueprint"] or "", a["entity_id"]))


def _helfer(hass: HomeAssistant) -> dict[str, str]:
    """Helfer des Pakets (…​.akku_…): Zustand; bei Text-Helfern nur, ob etwas drinsteht."""
    out = {}
    for st in hass.states.async_all():
        if not _HELFER.match(st.entity_id):
            continue
        name = k = _kennung(st.entity_id)
        n = 1
        while name in out:  # zwei Helfer, die sich nur in der Kennung unterscheiden
            n += 1
            name = f"{k} ({n})"
        out[name] = (f"Text, {len(st.state)} Zeichen" if st.entity_id.startswith("input_text.") else st.state)
    return dict(sorted(out.items()))


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: ConfigEntry) -> dict[str, Any]:
    """Versionen, Prüfung, Einstellungen (ohne Ordner), Zustand von BMS-Log und Tagesarchiv, Automationen und Helfer."""
    rt = getattr(entry, "runtime_data", None)
    o = entry.options
    b = pruefung.pruefen(hass)
    stehen = {k: ir.async_get(hass).async_get_issue(DOMAIN, k) for k in pruefung.HINWEISE}
    weg: list[str] = [*_ordner(o.get(CONF_LOGS_DIR)), hass.config.path("")]
    # die Adresse des Akkus (eigene Einstellung, auch eine ungültig gespeicherte) aus Meldungen entfernen
    namen = (adresse.sauber(o.get(CONF_HOST)),)
    sauber = lambda t: _sauber(t, tuple(weg), namen)  # noqa: E731
    data: dict[str, Any] = {
        "versionen": {},  # unten: eine Entwicklungsfassung von HA („2027.1.0.dev2026…“) sähe aus wie eine Nummer
        "pruefung": {**b.as_dict(), "balancing_aus": [_kennung(e) for e in b.balancing_aus], "kopf_aus": [_kennung(e) for e in b.kopf_aus]},
        "hinweise": {"gemeldet": sorted(k for k, i in stehen.items() if i is not None and i.active),
                     "ignoriert": sorted(k for k, i in stehen.items() if i is not None and i.active and i.dismissed_version),
                     "nach_pruefung": sorted(pruefung.hinweise(b))},
        "einstellungen": {
            CONF_POLL: o.get(CONF_POLL, 0), CONF_BMS: o.get(CONF_BMS, BMS_DEFAULT),
            CONF_BMS_SOURCE: o.get(CONF_BMS_SOURCE), CONF_ARCHIV_SOURCE: o.get(CONF_ARCHIV_SOURCE),
            CONF_ENERGY_IN: _kennung(o.get(CONF_ENERGY_IN)), CONF_ENERGY_OUT: _kennung(o.get(CONF_ENERGY_OUT)),
            "tageslogs": bool(o.get(CONF_LOGS_DIR)), CONF_MODUL_TAUSCH: o.get(CONF_MODUL_TAUSCH),
            "akku_adresse_gesetzt": adresse.aus_optionen(o)[0] is not None,
        },
        "automationen": _automationen(hass),
        "helfer": _helfer(hass),
        "aktionen_des_pakets": {".".join(BMS_SERVICE): hass.services.has_service(*BMS_SERVICE),
                                ".".join(ARCHIV_SERVICE): hass.services.has_service(*ARCHIV_SERVICE)},
    }
    if rt is not None:
        bms, ar, hl = rt.bms, rt.archiv, rt.health
        if bms is not None:
            s = bms.summary or {}
            data["bmslog"] = {
                "quelle": bms.source, "alle_h": bms.hours, "zuletzt": _zeit(bms.last), "liest_gerade": bms.reading,
                "ergebnis": sauber(bms.result), "kann_nicht": sauber(bms.cannot_run()),
                "datenbank": "vom Paket-Skript" if bms.db_path == hass.config.path(BMS_DB_OLD) else "eigene",
                "zusammenfassung": sorted(s) if isinstance(s, dict) else None,
            }
        if ar is not None:
            data["tagesarchiv"] = {
                "quelle": ar.source, "zuletzt": _zeit(ar.last), "ok": ar.ok, "schreibt_gerade": ar.writing,
                "ergebnis": sauber(ar.result), "kann_nicht": sauber(ar.cannot_run()),
                "zaehler_gesetzt": ar.energy is not None, "tageslogs": ar.logs_dir is not None,
                "tageslogs_kann_nicht": sauber(ar.logs_cannot()) if ar.logs_dir else None,
                "tageslogs_heute": sauber(ar.logs_today),
            }
        if hl is not None:
            data["archiv_stand"] = {k: sauber(v) for k, v in (hl.info or {}).items() if k != "geaendert"} or None
            data["fruehwarnung"] = {"schwaechstes_modul": hl.weakest is not None, "kapazitaet": hl.capacity is not None,
                                    "ausgleich": hl.balancing is not None}
        if getattr(rt, "modul_soc", None) is not None:
            data["modul_rueckstand"] = rt.modul_soc.diagnose()  # nur Status und Anzahlen (ab 1.3.0)
        if getattr(rt, "kennzahlen", None) is not None:
            # je Sensor: „integration“ oder wem die feste ID sonst gehört; dazu nur Zahlen (Türme, Module, Zellen)
            data["kennzahlen"] = rt.kennzahlen.diagnose()
    # über alles, nicht nur über die Meldungen oben (ab 1.5.3): „pruefung“ nennt Sensoren mit ihrer ID, „modul_rueckstand“
    # den Fehlertext des Recorders; ab 1.5.4 auch Entitäts-IDs mitten in einem Satz
    data = _tief(data, sauber)
    data = async_redact_data(data, _SCHWAERZEN)
    data["versionen"] = {"byd_hvs_logger": await _version(hass, DOMAIN), "byd_hvs": await _version(hass, BYD_DOMAIN),
                         "home_assistant": HA_VERSION, "sprache": hass.config.language}
    # erst danach: die Arten heißen wie die Sensoren (auch „serial_number“) und sind nur Zahlen
    data["byd_hvs"] = _byd(hass)
    return data
