"""Die vier Kennzahl-Sensoren über alle Zellen (ab 0.9.0).

Bisher kamen sie aus dem Kartenpaket: als YAML-Paket ``helfer/byd_akku_zellen.yaml`` oder als vier Template-Helfer
(``helfer/UI-Helfer.md``). Karten, Blueprints und der Importer des Pakets erwarten feste Entitäts-IDs – deshalb legt
die Integration ihre Sensoren genau unter diesen an, gleich in welcher Sprache Home Assistant läuft:

    sensor.akku_zellen_spreizung             höchste − tiefste Zelle, mV
    sensor.akku_schwachste_zelle_abweichung  tiefste Zelle − Median aller Zellen, mV (negativ = Zelle liegt darunter)
    sensor.akku_tiefste_zellspannung         tiefste Zellspannung, V
    sensor.akku_hochste_zellspannung         höchste Zellspannung, V

**Nichts doppelt.** Gibt es eine dieser IDs schon und sie gehört nicht dieser Integration (YAML-Paket, Template-Helfer),
legt die Integration diesen einen Sensor nicht an – und fasst den fremden nie an. Wird der fremde gelöscht, übernimmt
sie ohne Neustart. Verlauf und Langzeitstatistik hängen an der Entitäts-ID und laufen dann weiter. Steht ein fremder
nur noch im Register (YAML entfernt, Eintrag verwaist), erinnert ein Hinweis unter „Reparaturen“ (pruefung.py).

Gegen ein falsches „…_2“: Beim allerersten Mal wird erst entschieden, wenn Home Assistant fertig gestartet ist – dann
sind auch Template-Sensoren ohne ``unique_id`` da (die stehen nicht im Register). Hat die Integration ihren Sensor
schon einmal angelegt (eigener Eintrag im Register), legt sie ihn sofort wieder an.

**Die Rechnung** ist wörtlich die der Vorlagen des Pakets (``rechnen`` unten, ohne Home Assistant prüfbar): dieselben
Einheiten, dieselbe Verfügbarkeit (mindestens 90 % der erwarteten Zellen), dasselbe Runden. Die Werte steuern
Entlade-Bremse, Lade-Bremse und Wächter des Pakets – hier wird nichts „verbessert“, solange die Kopf-Sensoren von
byd_hvs (Towers, Modules, Module Cell Count) aktiv sind.

**Ohne Kopf-Sensoren (ab 1.0.1, B-055):** Lebt „Towers“ oder „Modules“ nicht (deaktiviert, fehlt), zählt die
Integration Türme und Module je Turm an den Modul-Sensoren ab: die höchste Nummer im Register, auch deaktivierte –
ein deaktiviertes letztes Modul fehlt dann bei den Zellen, und die 90-%-Prüfung schlägt an wie bei der Vorlage. Fehlt
dabei auch „Module Cell Count“, gilt das größte Modul als Maß (sonst wäre die 90-%-Prüfung aus). Die Vorlagen kämen
hier auf 0 Module und wären nicht verfügbar. Ein lebender Kopf-Sensor ohne Zahl (``unavailable``) bleibt wie in der
Vorlage: nicht verfügbar.

Die Quellen (Türme, Module je Turm, Zellen je Modul, Modul-Sensoren mit ``cell_voltages``) werden wie in pruefung.py
über Plattform und ``unique_id`` von byd_hvs gefunden, nicht über den Namen der Entität. Gerechnet wird einmal je
Abfrage von byd_hvs, nicht einmal je Modul.

**Gerät (ab 0.10.1):** Die vier Sensoren hängen am Gerät des Akkus von byd_hvs, dort, wo auch die Zellen stehen. So
hießen sie schon als Template-Helfer („BYD Akku Zellen-Spreizung“). Gibt es kein Gerät von byd_hvs, hängen sie am Gerät
der Integration. Ein eigener Name im Register hilft dabei nicht, weil Home Assistant den Namen des Geräts davorsetzt.
Wie man an ein fremdes Gerät hängt, hat Home Assistant geändert (im Quelltext nachgesehen):
- ab 2025.8 nimmt die Plattform ``entity.device_entry``, wenn ``device_info`` fehlt – so hängt die Integration an.
  Ab 2026.8 *muss* es so sein: Ein Verweis über die Kennungen (``DeviceInfo``) legt dort ein zweites Gerät mit
  derselben Kennung an (im Wegwerf-HA 2026.12 gesehen).
- vor 2025.8 überschreibt die Plattform ``device_entry``; dort geht nur der Verweis über die Kennungen.
"""

from __future__ import annotations

from dataclasses import dataclass
import logging
import re
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import MAJOR_VERSION, MINOR_VERSION, UnitOfElectricPotential
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_call_later, async_track_state_change_event
from homeassistant.helpers.start import async_at_started

from .const import BYD_DOMAIN, DOMAIN, KENNZAHL_IDS
from .entity import device_info

_LOGGER = logging.getLogger(__name__)

ENTPRELLEN_S = 5  # nach einer Änderung im Entitäts-Register


@dataclass(frozen=True)
class Kennzahl:
    entity_id: str  # fest (const.KENNZAHL_IDS): so erwarten es Karten, Blueprints und Importer des Pakets
    einheit: str
    stellen: int
    icon: str


_MV, _V = UnitOfElectricPotential.MILLIVOLT, UnitOfElectricPotential.VOLT
KENNZAHLEN: dict[str, Kennzahl] = {
    key: Kennzahl(KENNZAHL_IDS[key], einheit, stellen, icon) for key, einheit, stellen, icon in (
        ("zellen_spreizung", _MV, 0, "mdi:arrow-expand-vertical"),
        ("schwaechste_zelle_abweichung", _MV, 0, "mdi:battery-alert-variant-outline"),
        ("tiefste_zellspannung", _V, 3, "mdi:battery-arrow-down-outline"),
        ("hoechste_zellspannung", _V, 3, "mdi:battery-arrow-up-outline"),
    )
}
_IDS = frozenset(KENNZAHL_IDS.values())

# Kennungen von byd_hvs: byd_<Seriennummer>_tower1_module1, …_towers, …_modules, …_module_cell_count
_MODUL = re.compile(r"_tower(\d+)_module(\d+)$")
# abgeleitete Zahlen (Diagnose ``quelle.abgeleitet``)
TUERME, MODULE_JE_TURM, ZELLEN_JE_MODUL = "tuerme", "module_je_turm", "zellen_je_modul"
_KOPF = re.compile(r"_(towers|modules|module_cell_count)$")

# Stand je Sensor (für die Diagnose)
EIGEN, FREMD, WARTET = "integration", "fremd", "wartet auf den Start"
# Gerät der vier Sensoren (für die Diagnose)
AM_AKKU, AM_LOGGER = "akku (byd_hvs)", "integration"
# Neuer Weg an ein fremdes Gerät (ab HA 2025.8): die Plattform nimmt ``entity.device_entry``, wenn ``device_info`` fehlt
GERAET_DIREKT = (MAJOR_VERSION, MINOR_VERSION) >= (2025, 8)


# ---------------------------------------------------------------------------------------------------------------------
# Rechnung – ohne Home Assistant


def ganzzahl(wert: Any, sonst: int | None = None) -> int | None:
    """Wie der Filter ``int`` in den Vorlagen: Zahl oder Zahl als Text, eine Kommazahl wird abgeschnitten."""
    try:
        return int(wert, 10) if isinstance(wert, str) else int(wert)
    except (TypeError, ValueError):
        try:
            return int(float(wert))
        except (TypeError, ValueError, OverflowError):
            return sonst


def rechnen(module: list[list], tuerme: int, module_je_turm: int, zellen_je_modul: int) -> dict[str, float | int] | None:
    """Die vier Kennzahlen aus den Zellspannungen (mV) der Module – oder None, wenn nicht verfügbar.

    ``module``: je Modul die Liste ``cell_voltages`` (leer, wenn das Modul gerade nichts liefert), in der Reihenfolge
    Turm 1 Modul 1 … Turm T Modul M. Verfügbar wie in der Vorlage: mindestens eine Zelle und mindestens 90 % von
    Türme × Module × Zellen je Modul (sonst entstehen bei Lesefehlern Ausreißer in der Statistik).
    """
    anzahl = sum(len(m) for m in module)
    if not (anzahl > 0 and anzahl >= tuerme * module_je_turm * zellen_je_modul * 0.9):
        return None
    zellen: list[int] = []
    for m in module:
        for z in m:
            mv = ganzzahl(z)
            if mv is None:  # in der Vorlage bricht das Rendern ab → nicht verfügbar
                return None
            zellen.append(mv)
    s = sorted(zellen)
    n = len(s)
    median = s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2
    return {
        "zellen_spreizung": s[-1] - s[0],
        "schwaechste_zelle_abweichung": int(round(float(s[0] - median), 0)),  # wie „| round(0) | int“
        "tiefste_zellspannung": round(float(s[0] / 1000), 3),
        "hoechste_zellspannung": round(float(s[-1] / 1000), 3),
    }


# ---------------------------------------------------------------------------------------------------------------------
# Home Assistant


class Kennzahlen:
    """Rechnet die Kennzahlen aus den Sensoren von byd_hvs und legt die eigenen Sensoren an, wo die ID frei ist."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.werte: dict[str, float | int] | None = None
        self.stand: dict[str, str] = {k: WARTET for k in KENNZAHLEN}
        self.quelle: dict[str, Any] = {}  # letzter Stand der Quellen (für die Diagnose)
        self._listeners: list = []
        self._unsubs: list[CALLBACK_TYPE] = []
        self._unsub_zustand: CALLBACK_TYPE | None = None
        self._timer: CALLBACK_TYPE | None = None
        self._gleich = None  # anstehende Rechnung (call_soon)
        # je Kennung alle passenden Entitäten: byd_hvs kann neben byd_<Seriennummer>_… verwaiste byd__… im Register haben
        self._kopf: dict[str, list[str]] = {}
        self._module: dict[tuple[int, int], list[str]] = {}
        self._hoechste: tuple[int, int] = (0, 0)  # höchste Turm- und Modulnummer im Register, auch deaktivierte (ab 1.0.1)
        self._verfolgt: frozenset[str] = frozenset()
        self._add: AddEntitiesCallback | None = None
        self._angelegt: set[str] = set()
        self._entscheiden = False  # erst nach dem Start von Home Assistant darf eine freie ID belegt werden
        self.geraet: str | None = None  # AM_AKKU / AM_LOGGER, sobald ein Sensor angelegt wurde

    # --- Anmelden der Entitäten ---

    @callback
    def add_listener(self, cb):
        self._listeners.append(cb)
        return lambda: self._listeners.remove(cb)

    # --- Start / Ende ---

    @callback
    def async_start(self) -> None:
        self._verfolgen()
        self._unsubs.append(self.hass.bus.async_listen(er.EVENT_ENTITY_REGISTRY_UPDATED, self._register_geaendert))

        @callback
        def _gestartet(_hass: HomeAssistant) -> None:
            self._entscheiden = True
            self._anlegen()

        self._unsubs.append(async_at_started(self.hass, _gestartet))

    @callback
    def async_stop(self) -> None:
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        if self._unsub_zustand:
            self._unsub_zustand()
            self._unsub_zustand = None
        if self._timer:
            self._timer()
            self._timer = None
        if self._gleich:
            self._gleich.cancel()
            self._gleich = None
        self._add = None
        self._angelegt.clear()

    # --- Sensoren anlegen ---

    @callback
    def async_setup_sensors(self, add: AddEntitiesCallback) -> None:
        """Von der Sensor-Plattform: jetzt anlegen, was sicher ist; der Rest folgt nach dem Start bzw. bei Übernahme."""
        self._add = add
        self._anlegen()

    @callback
    def _anlegen(self) -> None:
        if self._add is None:
            return
        register = er.async_get(self.hass)
        neu = []
        for key, k in KENNZAHLEN.items():
            if key in self._angelegt:
                continue
            eigen = register.async_get_entity_id("sensor", DOMAIN, f"{self.entry.entry_id}_{key}")
            if eigen is None:
                if not self._entscheiden:
                    self.stand[key] = WARTET
                    continue
                fremd = register.async_get(k.entity_id)
                if fremd is not None:
                    self.stand[key] = f"{FREMD} ({fremd.platform})"
                    continue
                if self.hass.states.get(k.entity_id) is not None:  # z. B. Template-Sensor ohne unique_id
                    self.stand[key] = f"{FREMD} (ohne Eintrag im Register)"
                    continue
                _LOGGER.info("Kennzahl-Sensor %s: die ID ist frei – die Integration legt ihn an", k.entity_id)
            self._angelegt.add(key)
            self.stand[key] = EIGEN
            if not neu:  # einmal je Durchgang: am Gerät des Akkus, sonst am Gerät der Integration
                akku = self.akku_geraet()
                self.geraet = AM_AKKU if akku else AM_LOGGER
            neu.append(KennzahlSensor(self.entry, self, key, akku))
        if neu:
            self._add(neu)

    @callback
    def akku_geraet(self):
        """Das Gerät des Akkus aus byd_hvs (Eintrag im Geräte-Register): das Gerät eines seiner Sensoren, erst
        Türme/Module/Zellen je Modul, dann die Modul-Sensoren. Ohne Gerät von byd_hvs: None."""
        kopf, module, _hoechste = self._quellen()
        register, geraete = er.async_get(self.hass), dr.async_get(self.hass)
        for eid in (eid for gruppe in (*kopf.values(), *module.values()) for eid in gruppe):
            e = register.async_get(eid)
            d = geraete.async_get(e.device_id) if e is not None and getattr(e, "device_id", None) else None
            if d is not None and d.identifiers:
                return d
        return None

    # --- Quellen finden und verfolgen ---

    @callback
    def _quellen(self) -> tuple[dict[str, list[str]], dict[tuple[int, int], list[str]], tuple[int, int]]:
        """Sensoren von byd_hvs nach Kennung: Türme, Module je Turm, Zellen je Modul und die Modul-Sensoren – dazu die
        höchste Turm- und Modulnummer der Modul-Sensoren im Register, auch der deaktivierten (ab 1.0.1)."""
        eintrag = next((e.entry_id for e in self.hass.config_entries.async_entries(BYD_DOMAIN) if not e.disabled_by), None)
        kopf: dict[str, list[str]] = {}
        module: dict[tuple[int, int], list[str]] = {}
        tmax = mmax = 0
        if eintrag is None:
            return kopf, module, (0, 0)
        for e in er.async_get(self.hass).entities.values():
            if e.platform != BYD_DOMAIN or e.domain != "sensor" or e.config_entry_id != eintrag:
                continue
            uid = str(e.unique_id or "")
            m = _MODUL.search(uid)
            if m:
                tmax, mmax = max(tmax, int(m.group(1))), max(mmax, int(m.group(2)))
            if e.disabled_by:
                continue
            if m:
                module.setdefault((int(m.group(1)), int(m.group(2))), []).append(e.entity_id)
            elif m := _KOPF.search(uid):
                kopf.setdefault(m.group(1), []).append(e.entity_id)
        return kopf, module, (tmax, mmax)

    def _zustand(self, ids: list[str] | None):
        """Der Zustand der Entität, die byd_hvs in diesem Lauf wirklich angelegt hat (nicht nur ein Eintrag im Register)."""
        for eid in ids or ():
            st = self.hass.states.get(eid)
            if st is not None and not st.attributes.get("restored"):
                return st
        return None

    @callback
    def _verfolgen(self) -> None:
        self._kopf, self._module, self._hoechste = self._quellen()
        ids = frozenset(eid for gruppe in (*self._kopf.values(), *self._module.values()) for eid in gruppe)
        if ids != self._verfolgt or (ids and self._unsub_zustand is None):
            if self._unsub_zustand:
                self._unsub_zustand()
            self._verfolgt = ids
            self._unsub_zustand = async_track_state_change_event(self.hass, sorted(ids), self._geaendert) if ids else None
        self._rechnen()

    @callback
    def _register_geaendert(self, event) -> None:
        """Ein Sensor von byd_hvs kam, ging oder wurde umbenannt – oder eine der vier IDs wurde frei bzw. belegt."""
        daten = event.data  # Daten des Ereignisses (Register), nicht eines Konfigurationseintrags
        eid, alt = daten.get("entity_id"), daten.get("old_entity_id")
        if eid not in _IDS and alt not in _IDS and eid not in self._verfolgt and alt not in self._verfolgt:
            e = er.async_get(self.hass).async_get(eid) if eid else None
            if e is None or e.platform != BYD_DOMAIN:
                return
        if self._timer:
            self._timer()
        self._timer = async_call_later(self.hass, ENTPRELLEN_S, self._neu_pruefen)

    @callback
    def _neu_pruefen(self, _now=None) -> None:
        self._timer = None
        self._verfolgen()
        for key, k in KENNZAHLEN.items():  # ein fremder Sensor wurde gelöscht: Stand neu bestimmen
            if key not in self._angelegt:
                self.stand[key] = WARTET
        self._anlegen()

    # --- Rechnen ---

    @callback
    def _geaendert(self, _event) -> None:
        # byd_hvs schreibt alle Sensoren einer Abfrage in einem Zug: erst danach rechnen, einmal
        if self._gleich is None:
            self._gleich = self.hass.loop.call_soon(self._rechnen)

    def _zahl(self, key: str, sonst: int) -> int:
        """Wie ``states('sensor.…') | int(sonst)`` in der Vorlage."""
        st = self._zustand(self._kopf.get(key))
        wert = ganzzahl(st.state if st else None, sonst)
        return sonst if wert is None else wert

    def _lebt(self, key: str) -> bool:
        """Hat byd_hvs diesen Kopf-Sensor in diesem Lauf angelegt (aktiv, nicht nur ein Eintrag im Register)?"""
        return self._zustand(self._kopf.get(key)) is not None

    @callback
    def _rechnen(self) -> None:
        self._gleich = None
        abgeleitet: list[str] = []
        t_max, m_max = self._hoechste
        # ab 1.0.1: ohne lebenden Kopf-Sensor an den Modul-Sensoren abzählen (B-055: „Modules“ deaktiviert → sonst 0)
        if not self._lebt("towers") and t_max:
            tuerme = t_max
            abgeleitet.append(TUERME)
        else:
            tuerme = max(self._zahl("towers", 1), 1)
        if not self._lebt("modules") and m_max:
            je_turm = m_max
            abgeleitet.append(MODULE_JE_TURM)
        else:
            je_turm = self._zahl("modules", 0)
        je_modul = self._zahl("module_cell_count", 0)
        module: list[list] = []
        for t in range(1, tuerme + 1):
            for m in range(1, je_turm + 1):
                st = self._zustand(self._module.get((t, m)))
                zellen = st.attributes.get("cell_voltages") if st else None
                module.append(list(zellen) if isinstance(zellen, (list, tuple)) else [])
        if abgeleitet and not self._lebt("module_cell_count"):
            # sonst wäre die 90-%-Prüfung aus (0 Zellen je Modul): das größte Modul ist das Maß
            je_modul = max((len(m) for m in module), default=0)
            abgeleitet.append(ZELLEN_JE_MODUL)
        neu = rechnen(module, tuerme, je_turm, je_modul)
        self.quelle = {"tuerme": tuerme, "module_je_turm": je_turm, "zellen_je_modul": je_modul,
                       "modul_sensoren": len(self._module), "zellen": sum(len(m) for m in module), "werte": neu is not None,
                       "abgeleitet": abgeleitet}
        if neu != self.werte:
            self.werte = neu
            for cb in list(self._listeners):
                cb()

    def diagnose(self) -> dict[str, Any]:
        return {"sensoren": dict(self.stand), "quelle": dict(self.quelle), "geraet": self.geraet}


class KennzahlSensor(SensorEntity):
    """Eine der vier Kennzahlen – unter der festen Entitäts-ID des Pakets."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_device_class = SensorDeviceClass.VOLTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, entry: ConfigEntry, kennzahlen: Kennzahlen, key: str, akku=None) -> None:
        k = KENNZAHLEN[key]
        self._kennzahlen = kennzahlen
        self._key = key
        self.entity_id = k.entity_id  # Vorschlag an das Register – die ID ist geprüft frei (oder schon unsere)
        self._attr_translation_key = key
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_native_unit_of_measurement = k.einheit
        self._attr_suggested_display_precision = k.stellen
        self._attr_icon = k.icon
        if akku is None:  # kein Gerät von byd_hvs: das Gerät der Integration
            self._attr_device_info = device_info(entry)
        elif GERAET_DIREKT:  # neuer Weg: direkt an das Gerät des Akkus, ohne device_info
            self.device_entry = akku
        else:  # alter Weg: Verweis über die Kennungen – Home Assistant fügt die Integration dort als Eintrag hinzu
            self._attr_device_info = DeviceInfo(identifiers=set(akku.identifiers))

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self._kennzahlen.add_listener(self.async_write_ha_state))

    @property
    def available(self) -> bool:
        return self._kennzahlen.werte is not None

    @property
    def native_value(self) -> float | int | None:
        werte = self._kennzahlen.werte
        return werte[self._key] if werte else None
