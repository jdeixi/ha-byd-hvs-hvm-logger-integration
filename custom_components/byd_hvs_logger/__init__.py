"""BYD HVS/HVM Logger – Begleit-Integration zu den Karten des Pakets „HA BYD HVS/HVM Logger“.

Sie macht sechs Dinge, die eine Karte allein nicht sauber kann:

1. **Abfrageintervall:** Stößt die Integration byd_hvs in einem einstellbaren Abstand an (Aktion
   ``homeassistant.update_entity`` auf eine ihrer Entitäten – byd_hvs aktualisiert dann alle Werte). Die Einstellungen
   von byd_hvs bleiben dabei unverändert. 0 = aus, dann gilt das Intervall von byd_hvs.
2. **Tagesarchiv** für „Tag abspielen“: liefert ``/config/byd_hvs_logger/archiv/*.json`` aus – nur mit Anmeldung
   (``/api/byd_hvs_logger/archiv/<datei>``) – und schreibt es ab 0.4.0 jede Nacht ab 00:20 **selbst** aus der
   HA-Datenbank (Logik aus dem Paket-Skript, siehe archiv_core.py) oder überlässt es wie bisher der Automation des
   Paketteils archiv (Einstellung „Tagesarchiv schreiben durch“). Knopf „Tagesarchiv jetzt schreiben“, Sensor
   „Tagesarchiv“ (neuester Tag, Attribut ``archiv_quelle`` – daran erkennt die Automation des Paketteils, dass sie
   nichts tun muss). Ab 0.5.0 auf Wunsch mit der Akku-Energie aus den Energiezählern des Wechselrichters (Optionen
   „Akku geladen/entladen – Energiezähler“): Das BMS kann bei kleiner Last zu wenig Strom melden. Ab 0.6.0 nimmt sie Tage
   aus alten Logger-Dateien an, die die Karte „Daten-Import“ schickt (nur Administratoren, siehe archiv_import.py).
   Ab 0.7.0 auf Wunsch zusätzlich **Tageslogs im Format des BYD-Loggers** (Option „Tageslogs – Ordner“): derselbe
   Nachtlauf schreibt den Vortag mit jeder Abfrage als JJJJMMTT_BATT.log, …_BYD_BMS1.log, …_BYD_BMS1_SEC.log und
   …_BYD_BMS1_HA.log in einen Ordner (z. B. eine eingebundene Freigabe), Knopf „Tageslogs von heute schreiben“.
3. **BMS-Ereignislog** für das Fenster „BMS-Log“: liefert ``/config/byd_hvs_logger/bmslog/ereignisse.json`` aus – nur mit
   Anmeldung (``/api/byd_hvs_logger/bmslog``) – und liest im gewählten Abstand (Standard alle 3 h) **selbst** aus dem
   Akku (ab 0.2.0; Lese-Logik aus dem Paket-Skript, siehe bmslog_core.py; die Adresse des Akkus steht ab 0.9.0 in
   den eigenen Einstellungen, byd_hvs liefert nur noch den Vorschlag dafür – siehe adresse.py) oder stößt wie bisher
   die Aktion ``shell_command.byd_bmslog_lesen`` des Paketteils bmslog an (Einstellung „BMS-Log lesen durch“).
   Knopf „BMS-Log jetzt lesen“, Sensoren „nächster Lesevorgang“ und „letzte Kalibrierung“ (wie der Sensor des Pakets).
4. **Frühwarnung** (ab 0.3.0): Sensoren „Schwächstes Modul“ und „Nutzbare Kapazität“ aus dem Tagesarchiv (index.json,
   siehe health.py) und „SOC-Sprung unten“ aus dem BMS-Log – für den Blueprint byd_akku_fruehwarnung.yaml des Pakets.
   Ab 1.2.0 dazu „Ausgleich aufgeholt“: je Modul, wie viel der Ausgleich es gegenüber dem Median seines Turms
   verschoben hat (Ausgleichsminuten im Tagesarchiv × Ausgleichsstrom, 7/30/90 Tage) – für die Karte Akku-Zellen.
   Ab 1.6.0 zählt nach einem Modul-Tausch nur, was danach kam (Option „Modul getauscht am“), auch bei „Schwächstes
   Modul“ und „Rückstand je Modul“.

5. **Sagen, was fehlt** (ab 0.8.0): Hinweise unter Einstellungen → Reparaturen (hinweise.py), dieselbe Prüfung im
   Einrichtungsdialog und in „Konfigurieren“ (pruefung.py) und eine Diagnose zum Herunterladen ohne persönliche
   Daten (diagnostics.py). Nur lesen, nichts ändern.
6. **Kennzahl-Sensoren** (ab 0.9.0): Zellen-Spreizung, Abweichung der schwächsten Zelle, tiefste und höchste
   Zellspannung über alle Zellen – unter den festen Entitäts-IDs des Pakets (``sensor.akku_zellen_spreizung`` …), aber
   nur, wo die ID frei ist: Ein YAML-Paket oder Template-Helfer mit diesen IDs bleibt unangetastet (kennzahlen.py).

Die Dateien schreibt die Integration selbst oder wie bisher die Skripte des Kartenpakets (``archiv/akku_archiv.py``,
``bmslog/byd_bmslog.py``). Unter ``/config/www`` liegt nichts mehr – dort wäre alles ohne Anmeldung abrufbar.
"""

from __future__ import annotations

import asyncio
import copy
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from functools import partial
import logging
import os
from pathlib import Path
import re
import threading
import time

from aiohttp import web

from homeassistant.components.http import HomeAssistantView
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import EVENT_HOMEASSISTANT_STOP, Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, Unauthorized
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_call_later, async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import (adresse, archiv_core, archiv_import, archiv_reader, bmslog_reader, byd_namen, health, modul_soc, pruefung,
               recorder_lesen)
from .const import (ARCHIV_AT, ARCHIV_CATCHUP, ARCHIV_DIR, ARCHIV_NOTIFY_ID, ARCHIV_SERVICE, ARCHIV_SOURCES,
                    BMS_DB_NEW, BMS_DB_OLD, BMS_DEFAULT, BMS_PAGES, BMS_RETRY_MIN, BMS_SERVICE, BMSLOG_FILE,
                    BYD_DOMAIN, CONF_ARCHIV_SOURCE, CONF_BMS, BYD_PREFIX, CONF_BMS_SOURCE, CONF_ENERGY_IN,
                    CONF_ENERGY_OUT, CONF_HOST, CONF_LOGS_DIR, CONF_MODUL_TAUSCH, CONF_POLL, CONF_PORT, DATA_DIR, DOMAIN,
                    POLL_MAX, POLL_MIN)
from .hinweise import Hinweise, alle_entfernen
from .kennzahlen import Kennzahlen

_LOGGER = logging.getLogger(__name__)
PLATFORMS = [Platform.BUTTON, Platform.NUMBER, Platform.SELECT, Platform.SENSOR]
_ARCHIV_NAME = re.compile(r"(index|\d{8})\.json")
_VIEWS = f"{DOMAIN}_views"


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Umstieg auf 0.9.0 (Eintrag 1.1 → 1.2): die Adresse des Akkus einmal in die eigenen Einstellungen übernehmen.

    Bis 0.8.0 kam sie bei jedem Lauf aus dem Eintrag von byd_hvs. Damit das BMS-Log nach dem Update ohne Zutun
    weiterläuft, wird sie hier ein einziges Mal übernommen. Ist byd_hvs (noch) nicht eingerichtet, bleibt das Feld
    leer – dann erinnert ein Hinweis unter „Reparaturen“, sobald die Adresse gebraucht wird.
    """
    if entry.version > 1:
        return False  # Eintrag einer neueren Hauptversion – kennt diese Fassung nicht
    if entry.minor_version < 2:
        options = dict(entry.options)
        if not adresse.sauber(options.get(CONF_HOST)):
            host, port = adresse.vorschlag(hass)
            if host:
                options[CONF_HOST], options[CONF_PORT] = host, port
                _LOGGER.info("Adresse des Akkus aus byd_hvs in die eigenen Einstellungen übernommen (einmalig, ab 0.9.0)")
        hass.config_entries.async_update_entry(entry, options=options, minor_version=2)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Datenordner anlegen, Ansichten registrieren, Abfrage starten."""
    data_dir = Path(hass.config.path(DATA_DIR))
    await hass.async_add_executor_job(_make_dirs, data_dir)
    if not hass.data.get(_VIEWS):  # Ansichten lassen sich nicht wieder abmelden – nur einmal registrieren
        hass.http.register_view(ArchivView(hass, data_dir))
        hass.http.register_view(ArchivImportView(hass, data_dir))
        hass.http.register_view(BmsLogView(hass, data_dir))
        hass.data[_VIEWS] = True
    poller = Poller(hass, entry)
    bms = BmsScheduler(hass, entry, data_dir)
    await bms.async_load()
    hl = Health(hass, entry, data_dir)
    await hl.async_load()
    archiv = ArchivScheduler(hass, entry, data_dir, hl)
    await archiv.async_load()
    hinweise = Hinweise(hass, entry)
    kennzahlen = Kennzahlen(hass, entry)
    ms = ModulSoc(hass, entry)
    await ms.async_load()
    entry.async_on_unload(hass.bus.async_listen(EVENT_HOMEASSISTANT_STOP, ms.bei_stop))
    entry.runtime_data = Runtime(poller, bms, hl, archiv, hinweise, kennzahlen, ms)
    poller.apply(entry.options.get(CONF_POLL, 0))
    entry.async_on_unload(poller.add_listener(ms.takt_geaendert))  # erst nach dem ersten apply: nur echte Änderungen
    bms.apply(entry.options.get(CONF_BMS, BMS_DEFAULT))
    entry.async_on_unload(entry.add_update_listener(_options_updated))
    # Home Assistant fährt herunter: laufendes Lesen sofort beenden (Wartezeiten bis 150 s; Archiv: Warten auf die Datenbank)
    entry.async_on_unload(hass.bus.async_listen(EVENT_HOMEASSISTANT_STOP, bms.bei_stop))
    entry.async_on_unload(hass.bus.async_listen(EVENT_HOMEASSISTANT_STOP, archiv.bei_stop))
    kennzahlen.async_start()  # Kennzahl-Sensoren (ab 0.9.0): Quellen von byd_hvs verfolgen, vor den Plattformen
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    hinweise.async_start()  # Hinweise unter „Reparaturen“ (ab 0.8.0): prüft erst nach dem Start von HA
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Abfrage und Zeitplan beenden."""
    entry.runtime_data.poller.stop()
    entry.runtime_data.bms.shutdown()
    entry.runtime_data.health.stop()
    entry.runtime_data.archiv.shutdown()
    if entry.runtime_data.modul_soc is not None:
        entry.runtime_data.modul_soc.stop()
    if entry.runtime_data.hinweise is not None:
        entry.runtime_data.hinweise.async_stop(entfernen=bool(entry.disabled_by))  # nur neu geladen: Hinweise bleiben
    if entry.runtime_data.kennzahlen is not None:
        entry.runtime_data.kennzahlen.async_stop()
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Die Integration wird gelöscht: ihre Hinweise unter „Reparaturen“ auch."""
    alle_entfernen(hass)


async def _options_updated(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Optionen geändert (Formular oder Entitäten): neue Abstände ohne Neuladen übernehmen."""
    entry.runtime_data.poller.apply(entry.options.get(CONF_POLL, 0))
    entry.runtime_data.bms.apply(entry.options.get(CONF_BMS, BMS_DEFAULT))
    archiv = entry.runtime_data.archiv
    archiv.changed()  # „Tagesarchiv schreiben durch“ geändert → Attribut archiv_quelle neu
    energy, logs = archiv.energy_changed(), archiv.logs_changed()
    if (energy or logs) and archiv.source == "intern":
        # andere Akku-Zähler: gleich neu rechnen (alle Tage im Archiv), nicht erst nachts. Tageslogs eingeschaltet oder
        # anderer Ordner: die letzten 9 Tage gleich schreiben – HA hält die feinen Werte meist nur 10 Tage.
        entry.async_create_background_task(hass, archiv.async_run(), "byd_hvs_logger Tagesarchiv neu rechnen")
    await entry.runtime_data.health.async_refresh()  # „Modul getauscht am“ geändert: Frühwarnung und Ausgleich gleich neu
    ms = entry.runtime_data.modul_soc
    if ms is not None and ms.tausch_geaendert() and ms.aktiv():
        # wartet auf einen laufenden Lauf (der kennt den neuen Tag noch nicht) und rechnet dann mit dem neuen
        entry.async_create_background_task(hass, ms.async_run(), "byd_hvs_logger Rückstand je Modul nach Modul-Tausch")


def _make_dirs(data_dir: Path) -> None:
    (data_dir / ARCHIV_DIR).mkdir(parents=True, exist_ok=True)
    (data_dir / BMSLOG_FILE).parent.mkdir(parents=True, exist_ok=True)


def _loaded(hass: HomeAssistant) -> bool:
    return any(e.state is ConfigEntryState.LOADED for e in hass.config_entries.async_entries(DOMAIN))


class _Listeners:
    """Entitäten melden sich an, um bei Änderungen ihren Zustand neu zu schreiben."""

    def __init__(self) -> None:
        self._listeners: list = []

    @callback
    def add_listener(self, cb):
        self._listeners.append(cb)
        return lambda: self._listeners.remove(cb)

    @callback
    def _notify(self) -> None:
        for cb in list(self._listeners):
            cb()


class BmsScheduler(_Listeners):
    """Liest das BMS-Ereignislog im gewählten Abstand – selbst („intern“) oder über die Aktion des Paketteils („skript“)."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, data_dir: Path) -> None:
        super().__init__()
        self.hass = hass
        self.entry = entry
        self.hours = 0
        self.last: datetime | None = None
        self.reading = False  # liest gerade (dann pausiert die Abfrage – sonst verbindet sich byd_hvs dazwischen)
        # nach einem Fehlschlag einmal früher erneut (B-051, ab 0.10.2): sonst kam der nächste Versuch erst nach dem
        # vollen Intervall (z. B. 3 h), weil `last` schon beim Start eines Laufs gespeichert wird
        self.retry_at: datetime | None = None
        self.summary: dict | None = None  # Zusammenfassung wie `byd_bmslog.py ha` (Sensor „letzte Kalibrierung“)
        self.result: str | None = None
        self.db_path = ""
        self.json_path = str(data_dir / BMSLOG_FILE)
        self._store: Store = Store(hass, 1, f"{DOMAIN}.bmslog")
        self._unsub = None
        self._unsub_sum = None
        self._run_lock = asyncio.Lock()
        self._stop = threading.Event()  # eigenes Abbruch-Signal je Eintrag, wie in ModulSoc (ab 1.6.4)

    async def async_load(self) -> None:
        data = await self._store.async_load() or {}
        self.last = dt_util.parse_datetime(data["last"]) if data.get("last") else None
        old, new = self.hass.config.path(BMS_DB_OLD), self.hass.config.path(BMS_DB_NEW)
        # bestehende Datenbank des Paket-Skripts weiterverwenden (nicht verschieben)
        self.db_path = old if await self.hass.async_add_executor_job(os.path.exists, old) else new
        # Sperrdatei mit der eigenen PID von einem abgebrochenen Lauf (z. B. Neuladen) – sonst wartet das Skript ewig
        await self.hass.async_add_executor_job(bmslog_reader.clear_own_lock, self.db_path)
        await self.async_refresh_summary()
        self._unsub_sum = async_track_time_interval(self.hass, self.async_refresh_summary, timedelta(hours=1))

    @property
    def source(self) -> str:
        """„intern“ oder „skript“. Ohne Einstellung: Skript, solange es die Aktion des Paketteils gibt."""
        src = self.entry.options.get(CONF_BMS_SOURCE)
        if src in ("intern", "skript"):
            return src
        return "skript" if self.hass.services.has_service(*BMS_SERVICE) else "intern"

    def _bmu(self) -> tuple[str | None, int]:
        """Adresse des Akkus aus den eigenen Einstellungen (ab 0.9.0; bis 0.8.0 aus dem Eintrag von byd_hvs)."""
        return adresse.aus_optionen(self.entry.options)

    def _units(self) -> list[int]:
        st = self.hass.states.get(byd_namen.echte_id(self.hass, "towers"))
        try:
            n = int(float(st.state)) if st else 1
        except ValueError:
            n = 1
        return list(range(1, max(1, min(n, 3)) + 1))

    def cannot_run(self) -> str | None:
        """Grund, warum jetzt nicht gelesen werden kann (für den Knopf), sonst None."""
        if self.source == "skript":
            return None if self.hass.services.has_service(*BMS_SERVICE) else (
                f"Aktion {BMS_SERVICE[0]}.{BMS_SERVICE[1]} fehlt – Paketteil bmslog einbauen oder „BMS-Log lesen durch“ auf Integration stellen")
        if self.reading or self._run_lock.locked() or bmslog_reader.busy():
            return "Das BMS-Log wird gerade gelesen."
        if not self._bmu()[0]:
            return "Adresse des Akkus fehlt – unter „Konfigurieren“ eintragen"
        return None

    @property
    def available(self) -> bool:
        if self.source == "intern":
            return self._bmu()[0] is not None
        return self.hass.services.has_service(*BMS_SERVICE)

    @property
    def next_run(self) -> datetime | None:
        if not self.hours:
            return None
        nxt = (self.last + timedelta(hours=self.hours)) if self.last else dt_util.utcnow()
        return min(nxt, self.retry_at) if self.retry_at else nxt

    @callback
    def apply(self, hours: int | float) -> None:
        hours = int(hours or 0)
        if hours == self.hours and (self._unsub or not hours):
            return  # unverändert (z. B. nur das Abfrageintervall geändert) – Takt nicht neu beginnen
        self.stop()
        self.hours = hours
        if self.hours:
            # alle 5 min prüfen, ob es Zeit ist (überdauert Neustarts über den gespeicherten letzten Lauf)
            self._unsub = async_track_time_interval(self.hass, self._check, timedelta(minutes=5))
        self._notify()

    @callback
    def stop(self) -> None:
        if self._unsub:
            self._unsub()
            self._unsub = None

    @callback
    def shutdown(self) -> None:
        """Entladen: Takt beenden und ein laufendes Lesen abbrechen."""
        self.stop()
        if self._unsub_sum:
            self._unsub_sum()
            self._unsub_sum = None
        self._stop.set()

    @callback
    def bei_stop(self, _event) -> None:
        """Home Assistant fährt herunter: ein laufendes Lesen sofort beenden."""
        self._stop.set()

    async def _check(self, _now) -> None:
        nxt = self.next_run
        if nxt and dt_util.utcnow() >= nxt:
            await self.async_run()

    async def async_refresh_summary(self, _now=None) -> None:
        """Zusammenfassung aus der Datenbank neu (ohne den Akku anzufragen)."""
        if self.reading or not self.db_path:
            return
        s = await self.hass.async_add_executor_job(bmslog_reader.summary_only, self.db_path, str(self.hass.config.time_zone))
        if s is not None:
            self.summary = s
            self._notify()

    async def async_run(self) -> bool:
        """Jetzt lesen (auch über den Knopf). False, wenn nicht möglich (Aktion fehlt, Akku-Adresse unbekannt, läuft schon)."""
        if self.source == "skript":
            if not self.hass.services.has_service(*BMS_SERVICE):
                _LOGGER.warning("Aktion %s.%s fehlt – Paketteil bmslog eingebaut? (oder „BMS-Log lesen durch“ auf Integration)", *BMS_SERVICE)
                return False
            await self.hass.services.async_call(*BMS_SERVICE, {}, blocking=False)
            self.last = dt_util.utcnow()
            await self._store.async_save({"last": self.last.isoformat()})
            self._notify()
            return True
        if self._run_lock.locked():
            return False
        host, port = self._bmu()
        if not host:
            _LOGGER.warning("Adresse des Akkus fehlt – unter Geräte & Dienste → BYD HVS/HVM Logger → „Konfigurieren“ eintragen")
            return False
        async with self._run_lock:
            was_retry, self.retry_at = self.retry_at is not None, None
            self.reading = True
            self.last = dt_util.utcnow()
            await self._store.async_save({"last": self.last.isoformat()})
            self._notify()
            try:
                res = await self.hass.async_add_executor_job(partial(
                    bmslog_reader.read, self.db_path, self.json_path, host, port, self._units(),
                    str(self.hass.config.time_zone), stop=self._stop, pages=BMS_PAGES))
            finally:
                self.reading = False
            self.result = res.get("result")
            if res.get("summary") is not None:
                self.summary = res["summary"]
            failed = not (res.get("ok") or res.get("skipped"))
            if failed and not was_retry and self.hours:  # nur einmal – ein Akku, der lange nicht antwortet, wird nicht dauernd gefragt
                self.retry_at = dt_util.utcnow() + timedelta(minutes=BMS_RETRY_MIN)
            (_LOGGER.info if not failed else _LOGGER.warning)("BMS-Log: %s%s", self.result,
                                                               f" – neuer Versuch in {BMS_RETRY_MIN} min" if self.retry_at else "")
            self._notify()
        return True


# Gründe der Tageslog-Prüfung als Text (Protokoll, Tests); im Optionen-Dialog kommen sie übersetzt aus translations/
LOGS_GRUND = {
    "logs_pfad": ("Bitte einen vollständigen Pfad eintippen, der mit / beginnt – z. B. /share/akkulogs (Home Assistant OS), "
                  "/media/akkulogs/byd (Home Assistant Container: Pfad im Container) oder /config/byd_hvs_logger/tage."),
    "logs_nur_hvs": "Das Format des BYD-Loggers gibt es bisher nur für HVS (hier {typ}).",
    "logs_tuerme": "Das Format des BYD-Loggers hat Platz für höchstens {max} Türme (hier {n}).",
}


class ArchivScheduler(_Listeners):
    """Schreibt das Tagesarchiv selbst („intern“, täglich ab 00:20) oder überlässt es der Automation des Paketteils
    archiv („skript“ – dann stößt nur der Knopf deren Aktion an). Prüft alle 5 min, ob ein Lauf fällig ist: Das holt
    nach einem Neustart auch verpasste Nächte nach (wie die Automation „nach dem Start“)."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, data_dir: Path, hl: Health) -> None:
        super().__init__()
        self.hass = hass
        self.entry = entry
        self.health = hl
        self.out_dir = str(data_dir / ARCHIV_DIR)
        self.last: datetime | None = None  # letzter Lauf (selbst oder über den Knopf)
        self.ok: bool | None = None
        self.result: str | None = None
        self.writing = False
        self._published: str | None = None  # zuletzt im Sensor gemeldete Quelle (Attribut archiv_quelle)
        self._energy_seen = self.energy
        self._logs_seen = self.logs_dir
        self.logs_today: str | None = None  # Ergebnis des letzten „Tageslogs von heute schreiben“
        self._store: Store = Store(hass, 1, f"{DOMAIN}.archiv")
        self._unsub = None
        self._run_lock = asyncio.Lock()
        self._stop = threading.Event()  # eigenes Abbruch-Signal je Eintrag, wie in ModulSoc (ab 1.6.4)

    async def async_load(self) -> None:
        data = await self._store.async_load() or {}
        self.last = dt_util.parse_datetime(data["last"]) if data.get("last") else None
        self.ok, self.result = data.get("ok"), data.get("result")
        self._unsub = async_track_time_interval(self.hass, self._check, timedelta(minutes=5))

    @property
    def source(self) -> str:
        """„intern“ oder „skript“. Ohne Einstellung: Skript, solange es die Aktion des Paketteils gibt."""
        src = self.entry.options.get(CONF_ARCHIV_SOURCE)
        if src in ARCHIV_SOURCES:
            return src
        return "skript" if self.hass.services.has_service(*ARCHIV_SERVICE) else "intern"

    @property
    def energy(self) -> tuple[str, str] | None:
        """Akku-Energiezähler (geladen, entladen) aus den Optionen – beide oder keiner."""
        ein, eout = self.entry.options.get(CONF_ENERGY_IN), self.entry.options.get(CONF_ENERGY_OUT)
        return (ein, eout) if ein and eout else None

    @callback
    def energy_changed(self) -> bool:
        """Haben sich die Akku-Zähler seit dem letzten Aufruf (bzw. dem Laden) geändert? Merkt sich den neuen Stand."""
        now = self.energy
        changed, self._energy_seen = now != self._energy_seen, now
        return changed

    @property
    def logs_dir(self) -> str | None:
        """Ordner für die Tageslogs im Format des BYD-Loggers – None = aus."""
        return str(self.entry.options.get(CONF_LOGS_DIR) or "").strip() or None

    @callback
    def logs_changed(self) -> bool:
        """Wurden die Tageslogs seit dem letzten Aufruf eingeschaltet oder der Ordner geändert? Merkt sich den Stand."""
        now = self.logs_dir
        changed, self._logs_seen = bool(now) and now != self._logs_seen, now
        return changed

    @callback
    def _live(self) -> dict[str, tuple[str, float]]:
        """Zustände der Akku-Sensoren jetzt, mit „seit wann unverändert“: Startwerte für die Tageslogs, wenn die
        Datenbank von einem lange unveränderten Sensor keinen Stand mehr hat (HA löscht nach der Aufbewahrungszeit).
        Ab 0.10.0 für alle Türme (1–3) und beide Zuordnungen (ein Turm: U, I … von der Anlage; mehrere: vom Turm) – so
        passt es immer zu dem, was der Lauf in der Datenbank findet; Sensoren, die es nicht gibt, fehlen einfach. Die Schlüssel
        sind die üblichen Namen, auch wenn ein Sensor anders heißt (ab 1.6.4, byd_namen).
        Ab 1.6.0 der Leistungssensor in W, auch wenn er in HA auf kW oder MW steht; ab 1.6.2 Temperaturen in °C, auch wenn
        HA sie in °F oder K zeigt."""
        ids = {eid: k for t in range(1, archiv_core.LOGS_MAX_TOWERS + 1) for multi in (False, True)
               for k, eid in archiv_core.logs_entities(BYD_PREFIX, t, multi)[0].items()}
        namen = byd_namen.zuordnung(self.hass)
        states = {eid: st for eid in sorted(ids) if (st := self.hass.states.get(namen.get(eid, eid))) is not None}
        live = {eid: (st.state, st.last_changed.timestamp()) for eid, st in states.items()}
        for eid, (state, since) in live.items():
            if fn := archiv_core.UNIT_FN.get(ids[eid]):
                live[eid] = (fn(state, states[eid].attributes.get("unit_of_measurement")), since)
        return live

    def logs_cannot(self) -> str | None:
        """Grund, warum „Tageslogs von heute schreiben“ jetzt nicht geht, sonst None."""
        if not self.logs_dir:
            return "Kein Ordner für die Tageslogs eingestellt (Einstellungen der Integration: „Tageslogs – Ordner“)."
        if self.source != "intern":
            return "Tageslogs gibt es nur, wenn die Integration das Tagesarchiv schreibt („Tagesarchiv schreiben durch“)."
        if self.writing or self._run_lock.locked() or archiv_reader.busy():
            return "Das Tagesarchiv wird gerade geschrieben."
        return self._db_path()[1]

    @callback
    def changed(self) -> None:
        self._notify()

    def _db_path(self) -> tuple[str | None, str | None]:
        """Ort im Konfigurationsordner (für die Prüfung der Tageslogs) – oder der Grund, warum es nicht geht (kein Recorder).
        Gelesen wird ab 1.0.0 nur über den Recorder von HA (_con), mit jeder Datenbank."""
        return pruefung.db_path(self.hass)

    def _con(self):
        """Lese-Verbindung für archiv_core: jede Abfrage über die Recorder-Sitzung von HA (recorder_lesen)."""
        return recorder_lesen.fuer_recorder(self.hass, self._stop, namen=byd_namen.zuordnung(self.hass))

    def cannot_run(self) -> str | None:
        """Grund, warum jetzt nicht geschrieben werden kann (für den Knopf), sonst None."""
        if self.source == "skript":
            return None if self.hass.services.has_service(*ARCHIV_SERVICE) else (
                f"Aktion {ARCHIV_SERVICE[0]}.{ARCHIV_SERVICE[1]} fehlt – Paketteil archiv einbauen oder „Tagesarchiv schreiben durch“ auf Integration stellen")
        if self.writing or self._run_lock.locked() or archiv_reader.busy():
            return "Das Tagesarchiv wird gerade geschrieben."
        return self._db_path()[1]

    @callback
    def shutdown(self) -> None:
        """Entladen: Takt beenden, Warten auf die Datenbank abbrechen."""
        if self._unsub:
            self._unsub()
            self._unsub = None
        self._stop.set()

    @callback
    def bei_stop(self, _event) -> None:
        """Home Assistant fährt herunter: das Warten auf die Datenbank sofort beenden."""
        self._stop.set()

    async def _check(self, _now) -> None:
        src = self.source
        if src != self._published:
            # Vorgabe hängt davon ab, ob es die Aktion des Paketteils gibt (z. B. erst nach dem Start da oder entfernt):
            # Sensor neu schreiben, sonst richtet sich dessen Automation nach einem veralteten archiv_quelle
            self._published = src
            self._notify()
        if self._run_lock.locked():
            return
        if src == "skript" and self.hass.services.has_service(*ARCHIV_SERVICE):
            return  # die Automation des Paketteils schreibt
        # „skript“ eingestellt, aber die Aktion fehlt: trotzdem „laufen“ – das meldet den Fehler, statt still nichts zu tun
        last = dt_util.as_local(self.last) if self.last else None
        if archiv_reader.due(dt_util.now(), last, self.ok, ARCHIV_AT):
            await self.async_run()

    async def async_run(self) -> bool:
        """Jetzt schreiben (Zeitplan oder Knopf). False, wenn schon ein Lauf läuft."""
        if self._run_lock.locked():
            return False
        async with self._run_lock:
            self.writing = True
            self._notify()
            try:
                ok, result = await (self._run_script() if self.source == "skript" else self._run_intern())
            finally:
                self.writing = False
            if not ok and self._stop.is_set():  # entladen oder HA fährt herunter: kein Fehler – der neue Eintrag holt den Lauf nach
                return False
            self.last, self.ok, self.result = dt_util.utcnow(), ok, result
            await self._store.async_save({"last": self.last.isoformat(), "ok": ok, "result": result})
            (_LOGGER.info if ok else _LOGGER.warning)("Tagesarchiv: %s", result)
            await self._report(ok, result)
            await self.health.async_refresh()  # Frühwarnung gleich mit den neuen Kennzahlen
            self._notify()
        return True

    async def _run_intern(self) -> tuple[bool, str]:
        path, why = self._db_path()
        if why:
            return False, f"Fehler: {why}"
        logs = self.logs_dir
        stand = self._live()
        extra = (logs, stand) if logs else ()  # ohne Tageslogs der Aufruf wie bisher
        res = await self.hass.async_add_executor_job(
            partial(archiv_reader.run, path, self.out_dir, str(self.hass.config.time_zone), ARCHIV_CATCHUP, self.energy, *extra,
                    con=self._con(), stand=stand))
        return res["ok"], res["result"]

    async def async_logs_today(self) -> tuple[bool, str]:
        """Den laufenden Tag „bis jetzt“ als Tageslogs schreiben (Knopf). Zählt nicht als Nachtlauf: `last` bleibt."""
        why = self.logs_cannot()
        if why:
            return False, why
        async with self._run_lock:
            self.writing = True
            self._notify()
            try:
                res = await self.hass.async_add_executor_job(
                    partial(archiv_reader.logs_today, self._db_path()[0], self.out_dir, str(self.hass.config.time_zone), self.logs_dir,
                            self._live(), con=self._con()))
            finally:
                self.writing = False
            self.logs_today = f"{dt_util.now().strftime('%Y-%m-%d %H:%M')}: {res['result']}"
            (_LOGGER.info if res["ok"] else _LOGGER.warning)("Tageslogs von heute: %s", res["result"])
            self._notify()
        return res["ok"], res["result"]

    async def async_logs_grund(self, folder: str) -> tuple[str, dict[str, str]] | None:
        """Ordner und Akku für die Tageslogs prüfen (Optionen-Dialog): None = in Ordnung, sonst (Fehler-Schlüssel des
        Dialogs, Platzhalter). Die drei festen Gründe stehen ab 0.11.0 übersetzt in translations/ (logs_pfad,
        logs_nur_hvs, logs_tuerme); alles Weitere kommt als Text in logs_bad."""
        if not os.path.isabs(folder):
            return "logs_pfad", {}
        typ, towers = (self.hass.states.get(byd_namen.echte_id(self.hass, x)) for x in ("battery_type", "towers"))
        if typ is not None and typ.state not in ("unknown", "unavailable", "") and typ.state.upper() != "HVS":
            return "logs_nur_hvs", {"typ": typ.state}
        if towers is not None and towers.state.isdigit() and int(towers.state) > archiv_core.LOGS_MAX_TOWERS:
            return "logs_tuerme", {"max": str(archiv_core.LOGS_MAX_TOWERS), "n": towers.state}
        path, why = self._db_path()
        if not why:
            why = await self.hass.async_add_executor_job(archiv_reader.logs_check, path, self.out_dir, folder)
        return ("logs_bad", {"fehler": why}) if why else None

    async def async_check_logs(self, folder: str) -> str | None:
        """Wie async_logs_grund, als deutscher Text (Protokoll, Tests): None = in Ordnung, sonst der Grund."""
        g = await self.async_logs_grund(folder)
        if g is None:
            return None
        key, ph = g
        return ph["fehler"] if key == "logs_bad" else LOGS_GRUND[key].format(**ph)

    async def async_check_energy(self, energy: tuple[str, str]) -> dict:
        """Akku-Zähler gegen das BMS prüfen (Optionen-Dialog)."""
        path, why = self._db_path()
        if why:
            return {"fehler": why}
        return await self.hass.async_add_executor_job(
            partial(archiv_reader.check, path, self.out_dir, energy, str(self.hass.config.time_zone), con=self._con()))

    async def _run_script(self) -> tuple[bool, str]:
        if not self.hass.services.has_service(*ARCHIV_SERVICE):
            return False, (f"Fehler: Aktion {ARCHIV_SERVICE[0]}.{ARCHIV_SERVICE[1]} fehlt – Paketteil archiv einbauen oder "
                           "„Tagesarchiv schreiben durch“ auf Integration stellen")
        try:
            resp = await self.hass.services.async_call(*ARCHIV_SERVICE, {}, blocking=True, return_response=True)
        except HomeAssistantError as err:  # z. B. Zeitüberschreitung (shell_command: 60 s)
            return False, f"Fehler: {err}"
        except Exception as err:  # noqa: BLE001 – der Knopf läuft im Hintergrund, nie mit einer Ausnahme heraus
            _LOGGER.exception("Tagesarchiv über %s.%s", *ARCHIV_SERVICE)
            return False, f"Fehler: {type(err).__name__}: {err}"
        resp = resp or {}
        rc, out, err = resp.get("returncode"), str(resp.get("stdout") or "").strip(), str(resp.get("stderr") or "").strip()
        return (True, out or "ok") if rc == 0 else (False, f"Fehler: {err or out or f'Rückgabewert {rc}'}")

    async def _report(self, ok: bool, result: str) -> None:
        """Fehler als Meldung in der Seitenleiste (wie die Automation des Paketteils), bei Erfolg wieder weg."""
        de = str(self.hass.config.language or "").startswith("de")
        try:
            if ok:
                await self.hass.services.async_call("persistent_notification", "dismiss", {"notification_id": ARCHIV_NOTIFY_ID})
            else:
                await self.hass.services.async_call("persistent_notification", "create", {
                    "notification_id": ARCHIV_NOTIFY_ID, "message": result[:400],
                    "title": "Akku-Tagesarchiv fehlgeschlagen" if de else "Battery daily archive failed"})
        except Exception:  # noqa: BLE001 – die Meldung ist eine Zugabe
            _LOGGER.debug("Meldung zum Tagesarchiv nicht möglich", exc_info=True)


@dataclass
class Runtime:
    poller: Poller
    bms: BmsScheduler
    health: Health
    archiv: ArchivScheduler
    hinweise: Hinweise | None = None
    kennzahlen: Kennzahlen | None = None
    modul_soc: ModulSoc | None = None


class Poller:
    """Stößt byd_hvs im eingestellten Abstand an – über eine ihrer Entitäten, ohne ihre Optionen zu ändern."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.seconds = 0
        self._unsub = None
        self._listeners: list = []

    @callback
    def add_listener(self, cb):
        """Benachrichtigung bei geändertem Intervall (Zahl-Entität); gibt die Abmeldung zurück."""
        self._listeners.append(cb)
        return lambda: self._listeners.remove(cb)

    @callback
    def apply(self, seconds: int | float) -> None:
        seconds = int(seconds or 0)
        if seconds and not POLL_MIN <= seconds <= POLL_MAX:
            seconds = min(max(seconds, POLL_MIN), POLL_MAX)
        if seconds == self.seconds and (self._unsub or not seconds):
            return  # unverändert – Takt nicht neu beginnen
        self.stop()
        self.seconds = seconds
        if seconds:
            self._unsub = async_track_time_interval(self.hass, self._tick, timedelta(seconds=seconds))
        _LOGGER.debug("Abfrageintervall: %s", f"{seconds} s" if seconds else "aus (Intervall von byd_hvs)")
        for cb in list(self._listeners):
            cb()

    @callback
    def stop(self) -> None:
        if self._unsub:
            self._unsub()
            self._unsub = None

    def _target(self) -> str | None:
        """Eine aktivierte Entität von byd_hvs – alle hängen an derselben Abfrage."""
        reg = er.async_get(self.hass)
        ids = sorted(e.entity_id for e in reg.entities.values()
                     if e.platform == BYD_DOMAIN and e.domain == "sensor" and not e.disabled_by)  # nur Sensoren (nicht update.…)
        return next((i for i in ids if self.hass.states.get(i) is not None), None)

    async def _tick(self, _now) -> None:
        rt = getattr(self.entry, "runtime_data", None)
        if (rt is not None and rt.bms.reading) or bmslog_reader.busy():
            return  # BMS-Log wird gerade gelesen (auch noch vom alten Eintrag): byd_hvs nicht dazwischen verbinden lassen
        target = self._target()
        if not target:
            _LOGGER.debug("byd_hvs nicht gefunden – nichts anzustoßen")
            return
        await self.hass.services.async_call("homeassistant", "update_entity", {"entity_id": target}, blocking=False)


class Health(_Listeners):
    """Frühwarnung aus dem Tagesarchiv: schwächstes Modul und nutzbare Kapazität (index.json, Archiv ab 1.2.0), dazu
    der Stand des Archivs. Liest die Datei nur neu, wenn sie sich geändert hat (sie wird nachts geschrieben) oder die
    Option „Modul getauscht am“ (ab 1.6.0): Was Module vergleicht, zählt nur die Tage nach dem Tausch."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, data_dir: Path) -> None:
        super().__init__()
        self.hass = hass
        self.entry = entry
        self.path = str(data_dir / ARCHIV_DIR / "index.json")
        self.weakest: dict | None = None
        self.capacity: dict | None = None
        self.balancing: dict | None = None  # ab 1.2.0: Ausgleich aufgeholt je Modul (health.balancing_gain)
        self.info: dict | None = None  # Stand des Archivs: tage, neuester_tag, geaendert (Sensor „Tagesarchiv“)
        self._mtime: float | None = None
        self._tausch: date | None = None  # „Modul getauscht am“, mit dem zuletzt gerechnet wurde
        self._unsub = None

    async def async_load(self) -> None:
        try:
            await self.async_refresh()
        except Exception:  # noqa: BLE001 – Frühwarnung ist eine Zugabe; Archiv und BMS-Log laufen auch ohne
            _LOGGER.warning("Frühwarnung: Tagesarchiv nicht lesbar", exc_info=True)
        self._unsub = async_track_time_interval(self.hass, self.async_refresh, timedelta(minutes=30))

    def _read(self, tausch: date | None = None):
        try:
            mtime = os.path.getmtime(self.path)
        except OSError:
            return "fehlt"
        if (mtime, tausch) == (self._mtime, self._tausch):
            return None
        days = health.load_index(self.path)
        if days is None:
            return None
        info = {"tage": len(days), "neuester_tag": days[-1]["day"] if days else None, "geaendert": mtime,
                "tage_zaehler": sum(1 for e in days if e.get("es") == "wr")}
        neu = health.nach_tausch(days, tausch)  # was Module miteinander oder mit früher vergleicht, ohne das alte Modul
        try:
            weakest, cap = health.weakest_module(neu), health.capacity(days)
        except Exception:  # noqa: BLE001 – ein unerwarteter Index darf die Integration nicht stören
            _LOGGER.warning("Tagesarchiv %s: Kennzahlen für die Frühwarnung nicht auswertbar", self.path, exc_info=True)
            weakest, cap = None, None
        try:
            bal = health.balancing_gain(neu)
        except Exception:  # noqa: BLE001 – wie oben, getrennt: die Frühwarnung bleibt, auch wenn das hier scheitert
            _LOGGER.warning("Tagesarchiv %s: Ausgleich je Modul nicht auswertbar", self.path, exc_info=True)
            bal = None
        return mtime, weakest, cap, bal, info

    async def async_refresh(self, _now=None) -> None:
        tausch = health.tausch_tag(self.entry.options.get(CONF_MODUL_TAUSCH))
        r = await self.hass.async_add_executor_job(self._read, tausch)
        if r is None:
            return
        self._tausch = tausch
        if r == "fehlt":
            if self._mtime is None and self.weakest is None and self.capacity is None and self.balancing is None and self.info is None:
                return
            self._mtime, self.weakest, self.capacity, self.balancing, self.info = None, None, None, None, None
        else:
            self._mtime, self.weakest, self.capacity, self.balancing, self.info = r
        self._notify()

    @callback
    def stop(self) -> None:
        if self._unsub:
            self._unsub()
            self._unsub = None


MODUL_SOC_TAKT = timedelta(hours=1)
MODUL_SOC_START_S = 120  # erster Lauf so lange nach dem Laden (HA soll erst fertig starten)


class ModulSoc(_Listeners):
    """Rückstand je Modul an der Ladestufe (ab 1.3.0, experimentell, modul_soc): lernt den Widerstand je Zelle aus dem
    Recorder und misst beim Laden – stündlich, aber nur, solange der Sensor „Rückstand je Modul“ aktiviert ist (ab Werk
    aus). Beim ersten Lauf liest er so weit zurück, wie der Recorder Daten hält (höchstens 10 Tage). Der Zustand (Summen,
    Stand je Modul, Lese-Positionen) liegt im Speicher von HA (.storage), nirgends sonst."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__()
        self.hass = hass
        self.entry = entry
        self._store: Store = Store(hass, 1, f"{DOMAIN}.modul_soc")
        self.zustand: dict | None = None
        self.data: dict | None = None  # modul_soc.ergebnis
        self.letzter_lauf: datetime | None = None
        self.fehler: str | None = None
        self.takt_seit: float | None = None  # ab 1.4.1: letzte Änderung des Abfrageintervalls (modul_soc.abstand)
        self.rechnet = False  # ab 1.3.1: ein Lauf liest gerade (die Karte zeigt „rechnet …“ statt nichts)
        self.info: dict = {}  # ab 1.3.1: modul_soc.lauf(info=…) des letzten erfolgreichen Laufs, nur im Speicher
        self._lock = asyncio.Lock()
        self._unsub = None
        self._unsub_start = None
        self._tausch_seen = self.tausch
        # eigenes Abbruch-Signal je Eintrag: Ein Neuladen (z. B. nach dem Aktivieren des Sensors) setzt es beim alten
        # Eintrag, und der neue kann es nicht versehentlich zurücksetzen, solange ein alter Lauf noch liest
        self._stop = threading.Event()

    @property
    def unique_id(self) -> str:
        return f"{self.entry.entry_id}_modul_rueckstand"

    @property
    def tausch(self) -> tuple[str, float] | None:
        """Option „Modul getauscht am“ (ab 1.6.0): der Tag und Mitternacht danach, Ortszeit von HA. None = nie."""
        tag = health.tausch_tag(self.entry.options.get(CONF_MODUL_TAUSCH))
        return (tag.isoformat(), dt_util.start_of_local_day(tag + timedelta(days=1)).timestamp()) if tag else None

    @callback
    def tausch_geaendert(self) -> bool:
        """Hat sich „Modul getauscht am“ seit dem letzten Aufruf (bzw. dem Laden) geändert? Merkt sich den neuen Stand."""
        now = self.tausch
        changed, self._tausch_seen = now != self._tausch_seen, now
        return changed

    @callback
    def aktiv(self) -> bool:
        reg = er.async_get(self.hass)
        eid = reg.async_get_entity_id("sensor", DOMAIN, self.unique_id)
        ent = reg.async_get(eid) if eid else None
        return ent is not None and ent.disabled_by is None

    async def async_load(self) -> None:
        stored = await self._store.async_load()
        if isinstance(stored, dict):
            self.zustand = stored.get("zustand")
            try:
                self.letzter_lauf = datetime.fromisoformat(stored["letzter_lauf"]) if stored.get("letzter_lauf") else None
            except ValueError:
                self.letzter_lauf = None
            seit = stored.get("takt_seit")
            self.takt_seit = float(seit) if isinstance(seit, (int, float)) else None
        if self.zustand is not None and not modul_soc.gueltig(self.zustand):
            _LOGGER.warning("Rückstand je Modul: gespeicherter Stand passt nicht zu dieser Fassung – fängt neu an")
            self.zustand = None
        self.data = modul_soc.ergebnis(self.zustand, time.time(), self.takt_seit)
        self._unsub = async_track_time_interval(self.hass, self._tick, MODUL_SOC_TAKT)
        self._unsub_start = async_call_later(self.hass, MODUL_SOC_START_S, self._tick)

    async def _speichern(self) -> None:
        await self._store.async_save({"zustand": self.zustand, "takt_seit": self.takt_seit,
                                      "letzter_lauf": self.letzter_lauf.isoformat() if self.letzter_lauf else None})

    @callback
    def takt_geaendert(self) -> None:
        """Abfrageintervall geändert (ab 1.4.1): Die bisherigen Abstände gelten nicht mehr – sonst stünde in der Karte
        bis zum nächsten Lauf weiter „Abfrage zu selten“, obwohl das gerade behoben wurde. Auch bei ausgeschaltetem Sensor
        merken: Der erste Lauf liest bis zu 10 Tage zurück und sähe sonst nur den alten Abstand."""
        self.takt_seit = time.time()
        self.data = modul_soc.ergebnis(self.zustand, time.time(), self.takt_seit)
        self._notify()
        self.entry.async_create_task(self.hass, self._speichern(), "byd_hvs_logger Rückstand je Modul speichern")

    async def _tick(self, _now=None) -> None:
        if self._lock.locked() or not self.aktiv():
            return
        await self.async_run()

    async def async_run(self) -> None:
        async with self._lock:
            info: dict = {}
            self.rechnet = True
            self._notify()
            try:
                con = recorder_lesen.fuer_recorder(self.hass, self._stop, namen=byd_namen.zuordnung(self.hass))(None)
                try:
                    z = await self.hass.async_add_executor_job(
                        modul_soc.lauf, con, BYD_PREFIX, copy.deepcopy(self.zustand), time.time(), self._stop, info,
                        self.tausch)
                except recorder_lesen.LeseFehler as err:
                    if self._stop.is_set():  # entladen oder HA fährt herunter: nichts speichern – der neue Eintrag rechnet selbst
                        return
                    self.fehler = str(err)
                    _LOGGER.warning("Rückstand je Modul: Recorder nicht lesbar (%s)", err)
                except Exception as err:  # noqa: BLE001 – experimentell: darf Archiv, BMS-Log und Sensoren nie stören
                    self.fehler = f"{type(err).__name__}: {err}"
                    _LOGGER.warning("Rückstand je Modul: Rechnung fehlgeschlagen", exc_info=True)
                else:
                    if self._stop.is_set():  # mitten im Lauf abgebrochen: Teilstand verwerfen
                        return
                    self.zustand, self.fehler, self.info = z, None, info
                self.letzter_lauf = dt_util.utcnow()
                await self._speichern()
                self.data = modul_soc.ergebnis(self.zustand, time.time(), self.takt_seit)
            finally:
                self.rechnet = False
            self._notify()

    def diagnose(self) -> dict:
        """Für die Diagnose: nur Status und Anzahlen, keine Messwerte."""
        d = self.data or {}
        return {"sensor_aktiv": self.aktiv(), "letzter_lauf": self.letzter_lauf.isoformat() if self.letzter_lauf else None,
                "fehler": self.fehler, "rechnet": self.rechnet, "tuerme_gefunden": self.info.get("tuerme"),
                "ohne_ergebnis": self.info.get("ohne"),
                "tuerme": [{"module": len(t["module"]), "status": [m["status"] for m in t["module"]],
                            "spruenge": t["spruenge"], "r_bereit": t["r_bereit"], "abfrage_abstand_s": t["abstand"], "grund": t["grund"], "skip": t["skip"],
                            "verlust_status": [m["verlust_status"] for m in t["module"]],
                            "verlust_messungen": t["verlust_messungen"], "verlust_tage": t["verlust_tage"],
                            "messungen": len((self.zustand or {}).get("towers", {}).get(str(t["turm"]), {}).get("messungen", []))}
                           for t in d.get("tuerme", [])]}

    @callback
    def bei_stop(self, _event) -> None:
        self.stop()

    @callback
    def stop(self) -> None:
        self._stop.set()
        for u in (self._unsub, self._unsub_start):
            if u:
                u()
        self._unsub = self._unsub_start = None


class _FileView(HomeAssistantView):
    requires_auth = True  # nur mit Anmeldung – darum geht es

    def __init__(self, hass: HomeAssistant, data_dir: Path) -> None:
        self.hass = hass
        self.data_dir = data_dir

    async def _send(self, path: Path) -> web.StreamResponse:
        if not _loaded(self.hass) or not await self.hass.async_add_executor_job(path.is_file):
            raise web.HTTPNotFound
        return web.FileResponse(path, headers={"Cache-Control": "no-cache"})


class ArchivView(_FileView):
    """Tagesarchiv: index.json und JJJJMMTT.json."""

    url = "/api/byd_hvs_logger/archiv/{name}"
    name = "api:byd_hvs_logger:archiv"

    async def get(self, request: web.Request, name: str) -> web.StreamResponse:
        if not _ARCHIV_NAME.fullmatch(name):  # nur diese Dateinamen – kein Weg aus dem Ordner heraus
            raise web.HTTPNotFound
        return await self._send(self.data_dir / ARCHIV_DIR / name)


class ArchivImportView(_FileView):
    """Tage aus alten Logger-Dateien annehmen: GET = vorhandene Tage, POST {"days": […]} = aufnehmen, {"delete": […]} =
    wieder entfernen. Ein Paket darf höchstens 16 MB haben (Grenze von Home Assistant)."""

    url = "/api/byd_hvs_logger/archiv_import"
    name = "api:byd_hvs_logger:archiv_import"

    async def get(self, request: web.Request) -> web.Response:
        return await self._run(request, archiv_import.days, tw=True)

    async def post(self, request: web.Request) -> web.Response:
        try:
            data = await request.json()
            func, arg = (archiv_import.remove, data["delete"]) if "delete" in data else (archiv_import.add, data["days"])
        except (ValueError, KeyError, TypeError):
            return self._error("format")
        return await self._run(request, func, arg)

    async def _run(self, request: web.Request, func, *args, tw: bool = False) -> web.Response:
        if not request["hass_user"].is_admin:
            raise Unauthorized
        entry = next((e for e in self.hass.config_entries.async_entries(DOMAIN) if e.state is ConfigEntryState.LOADED), None)
        if entry is None:
            raise web.HTTPNotFound
        try:
            days = await self.hass.async_add_executor_job(func, str(self.data_dir / ARCHIV_DIR), *args)
        except archiv_import.ImportFehler as err:
            return self._error(str(err))
        except (OSError, SystemExit) as err:
            _LOGGER.warning("Tagesarchiv-Import: %s", err)
            return self.json_message(str(err), 500)
        if args and days:
            await entry.runtime_data.health.async_refresh()
        # „tw“: Ladestand und Link-Spannung je Turm werden angenommen (ab 1.1.0) – ältere Fassungen lehnten den Tag ab
        return self.json({"days": days, "tw": archiv_import.TW} if tw else {"days": days})

    def _error(self, key: str) -> web.Response:
        de = str(self.hass.config.language or "").startswith("de")
        text, code = {
            "belegt": (("Das Tagesarchiv wird gerade geschrieben. Bitte gleich noch einmal versuchen.", "The daily archive is being written right now. Please try again in a moment."), 409),
            "index": (("Die Datei index.json im Tagesarchiv ist nicht lesbar.", "The file index.json in the daily archive cannot be read."), 500),
            "format": (("Die Daten haben nicht das erwartete Format.", "The data does not have the expected format."), 400),
        }[key]
        return self.json_message(text[0 if de else 1], code, key)


class BmsLogView(_FileView):
    """Ereignisliste des BMS."""

    url = "/api/byd_hvs_logger/bmslog"
    name = "api:byd_hvs_logger:bmslog"

    async def get(self, request: web.Request) -> web.StreamResponse:
        return await self._send(self.data_dir / BMSLOG_FILE)
