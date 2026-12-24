"""Prüfung „gefunden / fehlt“ (ab 0.8.0) – eine Funktion für Einrichtungsdialog, Reparatur-Hinweise und Diagnose.

Nur lesen: Liste der Konfigurationseinträge, Entitäts-Register, Zustände. Die Einstellungen von byd_hvs werden dafür
nicht gelesen – die Antwort steht im Register: Welche Sensoren hat byd_hvs angelegt, welche sind deaktiviert, welche
leben. Erkannt wird über Plattform und ``unique_id`` (``byd_<Seriennummer>_tower1_module1``,
``byd_<Seriennummer>_balancing_status_1``), nicht über den Namen der Entität: der lässt sich umbenennen.

„Lebt“ heißt: byd_hvs hat die Entität in diesem Lauf wirklich angelegt. Ein Eintrag, den es nur noch im Register gibt
(Zustand mit ``restored``), zählt nicht – so bleibt nach dem Ausschalten von „Zelldaten pro Modul aggregieren“ kein falsches
„gefunden“ stehen. Lebt noch gar kein Sensor von byd_hvs (Start, Akku nicht erreichbar), wird nichts beurteilt.

Ab 0.9.0 dazu aus den **eigenen** Einstellungen: Fehlt die Adresse des Akkus, obwohl die Integration das BMS-Log selbst
lesen soll? (Liest das Skript des Pakets oder ist das Lesen aus, wird die Adresse nicht gebraucht und nicht beurteilt.)
Und: Gehört eine der vier festen IDs der Kennzahl-Sensoren einem Sensor, den es nur noch im Register gibt (verwaist)?

Ab 1.0.1 (B-055): Sind Kopf-Sensoren von byd_hvs deaktiviert („Modules“, „Module Cell Count“, bei mehreren Türmen auch
„Towers“) und lebt keiner mit derselben Kennung? Die Kennzahl-Sensoren der Integration rechnen dann trotzdem
(kennzahlen.py zählt an den Modul-Sensoren ab), aber Zell-Warnung, Akku-Steuerung (Nennkapazität) und die Vorlagen des
Pakets lesen diese Sensoren.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import re

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er

from . import adresse as akku_adresse
from .recorder_lesen import dialekt
from .const import (BMS_DEFAULT, BMS_SERVICE, BYD_DOMAIN, CONF_BMS, CONF_BMS_SOURCE, DOMAIN, KENNZAHL_IDS, LINK_BYD,
                    LINK_EIGEN, LINKS)

_MODUL = re.compile(r"_tower(\d+)_module\d+$")
_KOPF = re.compile(r"_(towers|modules|module_cell_count)$")
_BALANCING = re.compile(r"_balancing_status_\d+$")

# Kennungen der Hinweise unter „Reparaturen“ (Texte: strings.json → issues)
BYD_FEHLT = "byd_fehlt"
MODULE_FEHLEN = "module_fehlen"
BALANCING_AUS = "balancing_aus"
ADRESSE_FEHLT = "adresse_fehlt"  # ab 0.9.0
KENNZAHL_VERWAIST = "kennzahl_verwaist"  # ab 0.9.0
KOPF_AUS = "kopf_aus"  # ab 1.0.1
HINWEISE = (BYD_FEHLT, MODULE_FEHLEN, BALANCING_AUS, ADRESSE_FEHLT, KENNZAHL_VERWAIST, KOPF_AUS)

JA, NEIN, OFFEN = "✓", "✗", "–"


@dataclass(frozen=True)
class Befund:
    """Was gefunden wurde. Zahlen statt Namen – bis auf die deaktivierten Balancing-Sensoren (für den Hinweistext)."""

    byd: bool  # byd_hvs ist eingerichtet (Konfigurationseintrag vorhanden und nicht deaktiviert)
    geladen: bool  # … und geladen
    sensoren: int  # aktivierte Sensoren von byd_hvs im Register
    lebend: int  # davon in diesem Lauf von byd_hvs angelegt
    module: int | None  # lebende Modul-Sensoren; None = noch nicht prüfbar
    balancing: int | None  # aktivierte Balancing-Sensoren; None = byd_hvs fehlt
    balancing_aus: tuple[str, ...]  # deaktivierte Balancing-Sensoren (Entitäts-IDs)
    recorder: bool  # Tagesarchiv möglich: der Recorder von HA läuft (ab 1.0.0 mit jeder Datenbank, vorher nur SQLite)
    recorder_grund: str | None
    # Adresse des Akkus in den eigenen Einstellungen: True/False nur, wenn sie gebraucht wird (die Integration liest
    # das BMS-Log selbst und das Lesen ist an); sonst None. Auch None, solange die Integration nicht eingerichtet ist.
    adresse: bool | None = None
    # Kennzahl-Sensoren (ab 0.9.0), deren feste ID einem fremden Sensor gehört, den es nur noch im Register gibt
    kennzahlen_verwaist: tuple[str, ...] = ()
    # Art der Recorder-Datenbank (ab 1.0.0): sqlite, mysql, postgresql – nur die Art, nie die Adresse
    datenbank: str | None = None
    # deaktivierte Kopf-Sensoren von byd_hvs (ab 1.0.1): Entitäts-IDs; „Towers“ nur bei mehreren Türmen
    kopf_aus: tuple[str, ...] = ()

    def as_dict(self) -> dict:
        return {**asdict(self), "balancing_aus": list(self.balancing_aus), "kennzahlen_verwaist": list(self.kennzahlen_verwaist),
                "kopf_aus": list(self.kopf_aus)}


def db_path(hass: HomeAssistant) -> tuple[str | None, str | None]:
    """Ort für das Tagesarchiv – oder der Grund, warum es nicht geht.

    Ab 1.0.0 liest die Integration nur über den Recorder von HA (recorder_lesen), mit SQLite, MariaDB/MySQL oder
    PostgreSQL. Der Pfad ist nur noch ein Ort im Konfigurationsordner (archiv_core prüft daran, dass Tageslogs nicht
    unter /config/www landen); geöffnet wird er nie. Grund nur, wenn der Recorder nicht läuft."""
    if "recorder" not in hass.config.components:
        return None, "Der Recorder von Home Assistant läuft nicht – ohne ihn gibt es keine Daten für das Tagesarchiv."
    return hass.config.path("home-assistant_v2.db"), None


@callback
def adresse_da(hass: HomeAssistant) -> bool | None:
    """Steht die Adresse des Akkus in den eigenen Einstellungen? None = wird nicht gebraucht (oder nicht eingerichtet)."""
    eigen = next((e for e in hass.config_entries.async_entries(DOMAIN) if not e.disabled_by), None)
    if eigen is None:
        return None
    o = eigen.options
    try:
        stunden = int(o.get(CONF_BMS, BMS_DEFAULT) or 0)
    except (TypeError, ValueError):
        stunden = 0
    quelle = o.get(CONF_BMS_SOURCE)
    if quelle not in ("intern", "skript"):  # wie BmsScheduler.source: ohne Einstellung liest das Skript, wenn es da ist
        quelle = "skript" if hass.services.has_service(*BMS_SERVICE) else "intern"
    if quelle != "intern" or stunden <= 0:
        return None
    return akku_adresse.aus_optionen(o)[0] is not None


@callback
def kennzahlen_verwaist(hass: HomeAssistant) -> tuple[str, ...]:
    """Feste IDs der Kennzahl-Sensoren, die einem fremden Sensor gehören, den es nur noch im Register gibt.

    So sieht es aus, wenn das YAML-Paket ``byd_akku_zellen.yaml`` entfernt wurde: Die Einträge (mit ``unique_id``)
    bleiben stehen, niemand liefert Werte, und die Integration belegt die ID nicht (kennzahlen.py). Ein deaktivierter
    Sensor zählt nicht – das war eine Entscheidung des Nutzers.
    """
    register = er.async_get(hass)
    out = []
    for eid in KENNZAHL_IDS.values():
        e = register.async_get(eid)
        if e is None or e.platform == DOMAIN or e.disabled_by:
            continue
        st = hass.states.get(eid)
        if st is not None and st.attributes.get("restored"):
            out.append(eid)
    return tuple(out)


@callback
def pruefen(hass: HomeAssistant) -> Befund:
    """Der Stand jetzt. Ändert nichts."""
    eintraege = [e for e in hass.config_entries.async_entries(BYD_DOMAIN) if not e.disabled_by]
    grund = db_path(hass)[1]
    adr = adresse_da(hass)
    verwaist = kennzahlen_verwaist(hass)
    if not eintraege:
        return Befund(False, False, 0, 0, None, None, (), grund is None, grund, adr, verwaist, dialekt(hass))
    sensoren = lebend = module = balancing = tuerme = 0
    aus: list[str] = []
    kopf_aus: dict[str, list[str]] = {}  # Kennung → deaktivierte Entitäten
    kopf_lebt: set[str] = set()
    for e in er.async_get(hass).entities.values():
        if e.platform != BYD_DOMAIN or e.domain != "sensor":
            continue
        uid = str(e.unique_id or "")
        m = _MODUL.search(uid)
        if m:  # Türme zählen auch an deaktivierten Modul-Sensoren
            tuerme = max(tuerme, int(m.group(1)))
        kopf = _KOPF.search(uid)
        if _BALANCING.search(uid):
            if e.disabled_by:
                aus.append(e.entity_id)
            else:
                balancing += 1
        if e.disabled_by:
            if kopf:
                kopf_aus.setdefault(kopf.group(1), []).append(e.entity_id)
            continue
        sensoren += 1
        st = hass.states.get(e.entity_id)
        if st is None or st.attributes.get("restored"):
            continue
        lebend += 1
        if m:
            module += 1
        if kopf:
            kopf_lebt.add(kopf.group(1))
    # nur beurteilen, wenn byd_hvs lebt; eine Kennung, die noch lebt (z. B. zweiter Eintrag), zählt nicht als aus;
    # „Towers“ fehlt bei einem Turm nicht (Vorgabe 1 überall)
    kopf_ids = tuple(sorted(eid for k, ids in kopf_aus.items() if k not in kopf_lebt and (k != "towers" or tuerme > 1)
                        for eid in ids)) if lebend else ()
    return Befund(True, any(e.state is ConfigEntryState.LOADED for e in eintraege), sensoren, lebend,
                  module if lebend else None, balancing, tuple(sorted(aus)), grund is None, grund, adr, verwaist, dialekt(hass),
                  kopf_ids)


def hinweise(b: Befund) -> set[str]:
    """Welche Hinweise unter „Reparaturen“ zu diesem Befund gehören – nur was sicher ist."""
    if not b.byd:
        return {BYD_FEHLT}
    out: set[str] = set()
    if b.module == 0:  # byd_hvs liefert Werte, aber keine Modul-Sensoren
        out.add(MODULE_FEHLEN)
    if b.balancing_aus:
        out.add(BALANCING_AUS)
    if b.adresse is False:  # erst, wenn byd_hvs da ist: vorher zählt nur „byd_hvs fehlt“ (und der Dialog schlägt sie dann vor)
        out.add(ADRESSE_FEHLT)
    if b.kennzahlen_verwaist:
        out.add(KENNZAHL_VERWAIST)
    if b.kopf_aus and b.module != 0:  # fehlen die Modul-Sensoren ganz, zählt erst „Modul-Sensoren fehlen“
        out.add(KOPF_AUS)
    return out


def zeichen(b: Befund) -> dict[str, str]:
    """Für die Dialoge: ✓ gefunden, ✗ fehlt, – noch nicht prüfbar. Die Beschriftung steht in den Übersetzungen."""
    return {
        "p_byd": JA if b.byd else NEIN,
        "p_werte": OFFEN if not b.lebend else JA,
        "p_module": OFFEN if b.module is None else (JA if b.module else NEIN),
        "p_balancing": NEIN if b.balancing_aus else (JA if b.balancing else OFFEN),
        "p_db": JA if b.recorder else NEIN,
    }


def links(hass: HomeAssistant) -> dict[str, str]:
    """Links für die Texte (Platzhalter l_…): Seite von byd_hvs, die eigene Seite und die Anleitung in der Sprache
    von Home Assistant."""
    sprache = "de" if str(hass.config.language or "").lower().startswith("de") else "en"
    return {"l_byd": LINK_BYD, "l_eigen": LINK_EIGEN, **LINKS[sprache]}
