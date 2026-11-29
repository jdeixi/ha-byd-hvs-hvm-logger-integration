"""BYD HVS/HVM Logger – Begleit-Integration zu den Karten des Pakets „HA BYD HVS/HVM Logger“.

Sie macht vier Dinge, die eine Karte allein nicht sauber kann:

1. **Abfrageintervall:** Stößt die Integration byd_hvs in einem einstellbaren Abstand an (Aktion
   ``homeassistant.update_entity`` auf eine ihrer Entitäten – byd_hvs aktualisiert dann alle Werte). Die Einstellungen
   von byd_hvs bleiben dabei unverändert. 0 = aus, dann gilt das Intervall von byd_hvs.
2. **Tagesarchiv** für „Tag abspielen“: liefert ``/config/byd_hvs_logger/archiv/*.json`` aus – nur mit Anmeldung
   (``/api/byd_hvs_logger/archiv/<datei>``).
3. **BMS-Ereignislog** für das Fenster „BMS-Log“: liefert ``/config/byd_hvs_logger/bmslog/ereignisse.json`` aus – nur mit
   Anmeldung (``/api/byd_hvs_logger/bmslog``) – und liest im gewählten Abstand (Standard alle 3 h) **selbst** aus dem
   Akku (ab 0.2.0; Adresse aus byd_hvs, Lese-Logik aus dem Paket-Skript, siehe bmslog_core.py) oder stößt wie bisher
   die Aktion ``shell_command.byd_bmslog_lesen`` des Paketteils bmslog an (Einstellung „BMS-Log lesen durch“).
   Knopf „BMS-Log jetzt lesen“, Sensoren „nächster Lesevorgang“ und „letzte Kalibrierung“ (wie der Sensor des Pakets).
4. **Frühwarnung** (ab 0.3.0): Sensoren „Schwächstes Modul“ und „Nutzbare Kapazität“ aus dem Tagesarchiv (index.json,
   siehe health.py) und „SOC-Sprung unten“ aus dem BMS-Log – für den Blueprint byd_akku_fruehwarnung.yaml des Pakets.

Die Dateien schreiben die Skripte des Kartenpakets (``archiv/akku_archiv.py``, ``bmslog/byd_bmslog.py``). Unter
``/config/www`` liegt nichts mehr – dort wäre alles ohne Anmeldung abrufbar.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import partial
import logging
import os
from pathlib import Path
import re

from aiohttp import web

from homeassistant.components.http import HomeAssistantView
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import EVENT_HOMEASSISTANT_STOP, Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import bmslog_core, bmslog_reader, health
from .const import (ARCHIV_DIR, BMS_DB_NEW, BMS_DB_OLD, BMS_DEFAULT, BMS_PAGES, BMS_SERVICE, BMSLOG_FILE, BYD_DOMAIN, CONF_BMS,
                    CONF_BMS_SOURCE, CONF_POLL, DATA_DIR, DOMAIN, POLL_MAX, POLL_MIN)

_LOGGER = logging.getLogger(__name__)
PLATFORMS = [Platform.BUTTON, Platform.NUMBER, Platform.SELECT, Platform.SENSOR]
_ARCHIV_NAME = re.compile(r"(index|\d{8})\.json")
_VIEWS = f"{DOMAIN}_views"


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Datenordner anlegen, Ansichten registrieren, Abfrage starten."""
    data_dir = Path(hass.config.path(DATA_DIR))
    await hass.async_add_executor_job(_make_dirs, data_dir)
    if not hass.data.get(_VIEWS):  # Ansichten lassen sich nicht wieder abmelden – nur einmal registrieren
        hass.http.register_view(ArchivView(hass, data_dir))
        hass.http.register_view(BmsLogView(hass, data_dir))
        hass.data[_VIEWS] = True
    poller = Poller(hass, entry)
    bmslog_core.STOP.clear()
    bms = BmsScheduler(hass, entry, data_dir)
    await bms.async_load()
    hl = Health(hass, data_dir)
    await hl.async_load()
    entry.runtime_data = Runtime(poller, bms, hl)
    poller.apply(entry.options.get(CONF_POLL, 0))
    bms.apply(entry.options.get(CONF_BMS, BMS_DEFAULT))
    entry.async_on_unload(entry.add_update_listener(_options_updated))
    # Home Assistant fährt herunter: laufendes Lesen sofort beenden (Wartezeiten bis 150 s)
    entry.async_on_unload(hass.bus.async_listen(EVENT_HOMEASSISTANT_STOP, _stop_reading))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Abfrage und Zeitplan beenden."""
    entry.runtime_data.poller.stop()
    entry.runtime_data.bms.shutdown()
    entry.runtime_data.health.stop()
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _options_updated(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Optionen geändert (Formular oder Entitäten): neue Abstände ohne Neuladen übernehmen."""
    entry.runtime_data.poller.apply(entry.options.get(CONF_POLL, 0))
    entry.runtime_data.bms.apply(entry.options.get(CONF_BMS, BMS_DEFAULT))


@callback
def _stop_reading(_event) -> None:
    bmslog_core.STOP.set()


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
        self.summary: dict | None = None  # Zusammenfassung wie `byd_bmslog.py ha` (Sensor „letzte Kalibrierung“)
        self.result: str | None = None
        self.db_path = ""
        self.json_path = str(data_dir / BMSLOG_FILE)
        self._store: Store = Store(hass, 1, f"{DOMAIN}.bmslog")
        self._unsub = None
        self._unsub_sum = None
        self._run_lock = asyncio.Lock()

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
        """Adresse des Akkus aus der Integration byd_hvs (dieselbe, die sie selbst abfragt)."""
        for e in self.hass.config_entries.async_entries(BYD_DOMAIN):
            host = e.data.get("ip_address") or e.data.get("host")
            if host:
                return str(host), int(e.data.get("port") or 8080)
        return None, 8080

    def _units(self) -> list[int]:
        st = self.hass.states.get("sensor.byd_towers")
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
            return "Adresse des Akkus unbekannt – ist die Integration byd_hvs eingerichtet?"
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
        return (self.last + timedelta(hours=self.hours)) if self.last else dt_util.utcnow()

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
        bmslog_core.STOP.set()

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
            _LOGGER.warning("Adresse des Akkus unbekannt – ist die Integration byd_hvs eingerichtet?")
            return False
        async with self._run_lock:
            self.reading = True
            self.last = dt_util.utcnow()
            await self._store.async_save({"last": self.last.isoformat()})
            self._notify()
            try:
                res = await self.hass.async_add_executor_job(partial(
                    bmslog_reader.read, self.db_path, self.json_path, host, port, self._units(),
                    str(self.hass.config.time_zone), pages=BMS_PAGES))
            finally:
                self.reading = False
            self.result = res.get("result")
            if res.get("summary") is not None:
                self.summary = res["summary"]
            (_LOGGER.info if res.get("ok") or res.get("skipped") else _LOGGER.warning)("BMS-Log: %s", self.result)
            self._notify()
        return True


@dataclass
class Runtime:
    poller: Poller
    bms: BmsScheduler
    health: Health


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
        if rt is not None and rt.bms.reading:
            return  # BMS-Log wird gerade gelesen: byd_hvs nicht dazwischen verbinden lassen
        target = self._target()
        if not target:
            _LOGGER.debug("byd_hvs nicht gefunden – nichts anzustoßen")
            return
        await self.hass.services.async_call("homeassistant", "update_entity", {"entity_id": target}, blocking=False)


class Health(_Listeners):
    """Frühwarnung aus dem Tagesarchiv: schwächstes Modul und nutzbare Kapazität (index.json, Archiv-Skript ab 1.2.0).
    Liest die Datei nur neu, wenn sie sich geändert hat (das Skript schreibt sie nachts)."""

    def __init__(self, hass: HomeAssistant, data_dir: Path) -> None:
        super().__init__()
        self.hass = hass
        self.path = str(data_dir / ARCHIV_DIR / "index.json")
        self.weakest: dict | None = None
        self.capacity: dict | None = None
        self._mtime: float | None = None
        self._unsub = None

    async def async_load(self) -> None:
        try:
            await self.async_refresh()
        except Exception:  # noqa: BLE001 – Frühwarnung ist eine Zugabe; Archiv und BMS-Log laufen auch ohne
            _LOGGER.warning("Frühwarnung: Tagesarchiv nicht lesbar", exc_info=True)
        self._unsub = async_track_time_interval(self.hass, self.async_refresh, timedelta(minutes=30))

    def _read(self):
        try:
            mtime = os.path.getmtime(self.path)
        except OSError:
            return "fehlt"
        if mtime == self._mtime:
            return None
        days = health.load_index(self.path)
        if days is None:
            return None
        try:
            return mtime, health.weakest_module(days), health.capacity(days)
        except Exception:  # noqa: BLE001 – ein unerwarteter Index darf die Integration nicht stören
            _LOGGER.warning("Tagesarchiv %s: Kennzahlen für die Frühwarnung nicht auswertbar", self.path, exc_info=True)
            return mtime, None, None

    async def async_refresh(self, _now=None) -> None:
        r = await self.hass.async_add_executor_job(self._read)
        if r is None:
            return
        if r == "fehlt":
            if self._mtime is None and self.weakest is None and self.capacity is None:
                return
            self._mtime, self.weakest, self.capacity = None, None, None
        else:
            self._mtime, self.weakest, self.capacity = r
        self._notify()

    @callback
    def stop(self) -> None:
        if self._unsub:
            self._unsub()
            self._unsub = None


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


class BmsLogView(_FileView):
    """Ereignisliste des BMS."""

    url = "/api/byd_hvs_logger/bmslog"
    name = "api:byd_hvs_logger:bmslog"

    async def get(self, request: web.Request) -> web.StreamResponse:
        return await self._send(self.data_dir / BMSLOG_FILE)
