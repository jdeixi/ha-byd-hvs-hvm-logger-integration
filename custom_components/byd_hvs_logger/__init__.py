"""BYD HVS/HVM Logger – Begleit-Integration zu den Karten des Pakets „HA BYD HVS/HVM Logger“.

Sie macht drei Dinge, die eine Karte allein nicht sauber kann:

1. **Abfrageintervall:** Stößt die Integration byd_hvs in einem einstellbaren Abstand an (Aktion
   ``homeassistant.update_entity`` auf eine ihrer Entitäten – byd_hvs aktualisiert dann alle Werte). Die Einstellungen
   von byd_hvs bleiben dabei unverändert. 0 = aus, dann gilt das Intervall von byd_hvs.
2. **Tagesarchiv** für „Tag abspielen“: liefert ``/config/byd_hvs_logger/archiv/*.json`` aus – nur mit Anmeldung
   (``/api/byd_hvs_logger/archiv/<datei>``).
3. **BMS-Ereignislog** für das Fenster „BMS-Log“: liefert ``/config/byd_hvs_logger/bmslog/ereignisse.json`` aus – nur mit
   Anmeldung (``/api/byd_hvs_logger/bmslog``) – und stößt das Lesen im gewählten Abstand an (Standard alle 3 h; Aktion
   ``shell_command.byd_bmslog_lesen`` aus dem Paketteil bmslog). Knopf „BMS-Log jetzt lesen“, Sensor „nächster
   Lesevorgang“.

Die Dateien schreiben die Skripte des Kartenpakets (``archiv/akku_archiv.py``, ``bmslog/byd_bmslog.py``). Unter
``/config/www`` liegt nichts mehr – dort wäre alles ohne Anmeldung abrufbar.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
import logging
from pathlib import Path
import re

from aiohttp import web

from homeassistant.components.http import HomeAssistantView
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (ARCHIV_DIR, BMS_DEFAULT, BMS_SERVICE, BMSLOG_FILE, BYD_DOMAIN, CONF_BMS, CONF_POLL, DATA_DIR, DOMAIN,
                    POLL_MAX, POLL_MIN)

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
    bms = BmsScheduler(hass, entry)
    await bms.async_load()
    entry.runtime_data = Runtime(poller, bms)
    poller.apply(entry.options.get(CONF_POLL, 0))
    bms.apply(entry.options.get(CONF_BMS, BMS_DEFAULT))
    entry.async_on_unload(entry.add_update_listener(_options_updated))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Abfrage und Zeitplan beenden."""
    entry.runtime_data.poller.stop()
    entry.runtime_data.bms.stop()
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _options_updated(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Optionen geändert (Formular oder Entitäten): neue Abstände ohne Neuladen übernehmen."""
    entry.runtime_data.poller.apply(entry.options.get(CONF_POLL, 0))
    entry.runtime_data.bms.apply(entry.options.get(CONF_BMS, BMS_DEFAULT))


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
    """Stößt das Lesen des BMS-Ereignislogs im gewählten Abstand an (Aktion aus dem Paketteil bmslog)."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__()
        self.hass = hass
        self.entry = entry
        self.hours = 0
        self.last: datetime | None = None
        self._store: Store = Store(hass, 1, f"{DOMAIN}.bmslog")
        self._unsub = None

    async def async_load(self) -> None:
        data = await self._store.async_load() or {}
        self.last = dt_util.parse_datetime(data["last"]) if data.get("last") else None

    @property
    def available(self) -> bool:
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

    async def _check(self, _now) -> None:
        nxt = self.next_run
        if nxt and dt_util.utcnow() >= nxt:
            await self.async_run()

    async def async_run(self) -> bool:
        """Jetzt lesen (auch über den Knopf). False, wenn die Aktion des Paketteils bmslog fehlt."""
        if not self.available:
            _LOGGER.warning("Aktion %s.%s fehlt – Paketteil bmslog eingebaut?", *BMS_SERVICE)
            return False
        await self.hass.services.async_call(*BMS_SERVICE, {}, blocking=False)
        self.last = dt_util.utcnow()
        await self._store.async_save({"last": self.last.isoformat()})
        self._notify()
        return True


@dataclass
class Runtime:
    poller: Poller
    bms: BmsScheduler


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
        target = self._target()
        if not target:
            _LOGGER.debug("byd_hvs nicht gefunden – nichts anzustoßen")
            return
        await self.hass.services.async_call("homeassistant", "update_entity", {"entity_id": target}, blocking=False)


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
