"""Prüfung „gefunden / fehlt“ (ab 0.8.0) – eine Funktion für Einrichtungsdialog, Reparatur-Hinweise und Diagnose.

Nur lesen: Liste der Konfigurationseinträge, Entitäts-Register, Zustände. Die Einstellungen von byd_hvs werden dafür
nicht gelesen – die Antwort steht im Register: Welche Sensoren hat byd_hvs angelegt, welche sind deaktiviert, welche
leben. Erkannt wird über Plattform und ``unique_id`` (``byd_<Seriennummer>_tower1_module1``,
``byd_<Seriennummer>_balancing_status_1``), nicht über den Namen der Entität: der lässt sich umbenennen.

„Lebt“ heißt: byd_hvs hat die Entität in diesem Lauf wirklich angelegt. Ein Eintrag, den es nur noch im Register gibt
(Zustand mit ``restored``), zählt nicht – so bleibt nach dem Ausschalten von „Module zusammenfassen“ kein falsches
„gefunden“ stehen. Lebt noch gar kein Sensor von byd_hvs (Start, Akku nicht erreichbar), wird nichts beurteilt.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import os
import re

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er

from .const import BYD_DOMAIN, LINK_BYD, LINKS

_MODUL = re.compile(r"_tower\d+_module\d+$")
_BALANCING = re.compile(r"_balancing_status_\d+$")

# Kennungen der Hinweise unter „Reparaturen“ (Texte: strings.json → issues)
BYD_FEHLT = "byd_fehlt"
MODULE_FEHLEN = "module_fehlen"
BALANCING_AUS = "balancing_aus"
HINWEISE = (BYD_FEHLT, MODULE_FEHLEN, BALANCING_AUS)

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
    sqlite: bool  # Tagesarchiv möglich: der Recorder schreibt in eine SQLite-Datei
    sqlite_grund: str | None

    def as_dict(self) -> dict:
        return {**asdict(self), "balancing_aus": list(self.balancing_aus)}


def db_path(hass: HomeAssistant) -> tuple[str | None, str | None]:
    """Datei der HA-Datenbank (aus dem Recorder) – oder der Grund, warum es nicht geht (nur SQLite)."""
    url = None
    if "recorder" in hass.config.components:
        try:
            from homeassistant.components.recorder import get_instance  # noqa: PLC0415 – nur wenn der Recorder läuft

            url = getattr(get_instance(hass), "db_url", None)
        except Exception:  # noqa: BLE001 – dann die Standard-Datei
            url = None
    if not url:
        return hass.config.path("home-assistant_v2.db"), None
    if url.startswith("sqlite:///"):
        path = url[len("sqlite:///"):].split("?", 1)[0]
        if path and path != ":memory:":
            return (path if os.path.isabs(path) else hass.config.path(path)), None
    # nur das Schema nennen – die Adresse kann Zugangsdaten enthalten
    return None, f"nur mit der Standard-Datenbank SQLite möglich (der Recorder nutzt {url.split(':', 1)[0]})"


@callback
def pruefen(hass: HomeAssistant) -> Befund:
    """Der Stand jetzt. Ändert nichts."""
    eintraege = [e for e in hass.config_entries.async_entries(BYD_DOMAIN) if not e.disabled_by]
    grund = db_path(hass)[1]
    if not eintraege:
        return Befund(False, False, 0, 0, None, None, (), grund is None, grund)
    sensoren = lebend = module = balancing = 0
    aus: list[str] = []
    for e in er.async_get(hass).entities.values():
        if e.platform != BYD_DOMAIN or e.domain != "sensor":
            continue
        uid = str(e.unique_id or "")
        if _BALANCING.search(uid):
            if e.disabled_by:
                aus.append(e.entity_id)
            else:
                balancing += 1
        if e.disabled_by:
            continue
        sensoren += 1
        st = hass.states.get(e.entity_id)
        if st is None or st.attributes.get("restored"):
            continue
        lebend += 1
        if _MODUL.search(uid):
            module += 1
    return Befund(True, any(e.state is ConfigEntryState.LOADED for e in eintraege), sensoren, lebend,
                  module if lebend else None, balancing, tuple(sorted(aus)), grund is None, grund)


def hinweise(b: Befund) -> set[str]:
    """Welche Hinweise unter „Reparaturen“ zu diesem Befund gehören – nur was sicher ist."""
    if not b.byd:
        return {BYD_FEHLT}
    out: set[str] = set()
    if b.module == 0:  # byd_hvs liefert Werte, aber keine Modul-Sensoren
        out.add(MODULE_FEHLEN)
    if b.balancing_aus:
        out.add(BALANCING_AUS)
    return out


def zeichen(b: Befund) -> dict[str, str]:
    """Für die Dialoge: ✓ gefunden, ✗ fehlt, – noch nicht prüfbar. Die Beschriftung steht in den Übersetzungen."""
    return {
        "p_byd": JA if b.byd else NEIN,
        "p_werte": OFFEN if not b.lebend else JA,
        "p_module": OFFEN if b.module is None else (JA if b.module else NEIN),
        "p_balancing": NEIN if b.balancing_aus else (JA if b.balancing else OFFEN),
        "p_sqlite": JA if b.sqlite else NEIN,
    }


def links(hass: HomeAssistant) -> dict[str, str]:
    """Links für die Texte (Platzhalter l_…): Seite von byd_hvs und die Anleitung in der Sprache von Home Assistant."""
    sprache = "de" if str(hass.config.language or "").lower().startswith("de") else "en"
    return {"l_byd": LINK_BYD, **LINKS[sprache]}
