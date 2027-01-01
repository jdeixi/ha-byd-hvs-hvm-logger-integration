"""Sensoren „BMS-Log nächster Lesevorgang“, „BMS-Log zuletzt angestoßen“, „letzte Kalibrierung (BMS)“, „Tagesarchiv“
und die Frühwarnung: „Schwächstes Modul“, „Nutzbare Kapazität“ (Tagesarchiv) und „SOC-Sprung unten“ (BMS-Log); ab 1.2.0
„Ausgleich aufgeholt“ (Tagesarchiv), ab 1.3.0 „Rückstand je Modul“ (Recorder, modul_soc).
Ab 0.9.0 dazu die vier Kennzahl-Sensoren über alle Zellen – die legt kennzahlen.py an, und nur wo die ID frei ist."""

from __future__ import annotations

from datetime import date, datetime
import re
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfElectricPotential, UnitOfEnergy
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from . import byd_namen, modul_soc
from .const import CONF_MODUL_TAUSCH
from .entity import device_info


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    async_add_entities([BmsTimeSensor(entry, "bmslog_naechster"), BmsTimeSensor(entry, "bmslog_zuletzt"), BmsCalibrationSensor(entry),
                        WeakestModuleSensor(entry), CapacitySensor(entry), BalancingGainSensor(entry), SocJumpSensor(entry),
                        ArchivSensor(entry), ModuleLagSensor(entry)])
    if entry.runtime_data.kennzahlen is not None:
        entry.runtime_data.kennzahlen.async_setup_sensors(async_add_entities)


def _tausch(entry: ConfigEntry) -> dict[str, str]:
    """Attribut modul_getauscht_am (ab 1.6.0), nur wenn eingestellt: Es erklärt, warum ein Sensor nach dem Tausch keinen Wert
    hat oder weniger Tage zählt."""
    tag = entry.options.get(CONF_MODUL_TAUSCH)
    return {CONF_MODUL_TAUSCH: tag} if tag else {}


class BmsTimeSensor(SensorEntity):
    _attr_has_entity_name = True
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, entry: ConfigEntry, key: str) -> None:
        self._entry = entry
        self._key = key
        self._attr_translation_key = key
        self._attr_icon = "mdi:clock-outline" if key == "bmslog_naechster" else "mdi:clock-check-outline"
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_device_info = device_info(entry)

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self._entry.runtime_data.bms.add_listener(self.async_write_ha_state))

    @property
    def native_value(self) -> datetime | None:
        bms = self._entry.runtime_data.bms
        return bms.next_run if self._key == "bmslog_naechster" else bms.last


# Attribute wie beim command_line-Sensor des Paketteils bmslog (sensor.akku_letzte_kalibrierung_bms) – die Karten lesen sie
_SUMMARY_ATTRS = ("letzte_kalibrierung_soc", "letzte_kalibrierung_umin_mv", "kalibrierungen", "kalibrierungen_30_tage",
                  "ereignisse_24h", "letzter_fehler", "akku_uhr_versatz_s", "letzter_lauf", "anzahl", "von", "bis")


class BmsCalibrationSensor(SensorEntity):
    """Zeitpunkt der letzten SOC-Feinkalibrierung laut BMS-Ereignislog, dazu die Zusammenfassung als Attribute."""

    _attr_has_entity_name = True
    _attr_translation_key = "letzte_kalibrierung"
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_icon = "mdi:battery-sync"

    def __init__(self, entry: ConfigEntry) -> None:
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_letzte_kalibrierung"
        self._attr_device_info = device_info(entry)

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self._entry.runtime_data.bms.add_listener(self.async_write_ha_state))

    @property
    def native_value(self) -> datetime | None:
        s = self._entry.runtime_data.bms.summary or {}
        return dt_util.parse_datetime(s["letzte_kalibrierung_iso"]) if s.get("letzte_kalibrierung_iso") else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        bms = self._entry.runtime_data.bms
        s = bms.summary or {}
        return {**{k: s.get(k) for k in _SUMMARY_ATTRS}, "quelle": bms.source, "liest_gerade": bms.reading}


# Nennkapazität je Modul (kWh) wie in der Akku-Zellen-Karte – für „Anteil der Nennkapazität“
_KWH = {"HVS": 2.56, "HVM": 2.76, "LVS": 4.0}
_MODULE = re.compile(r"sensor\.byd_tower_\d+_module_\d+")


class _HealthSensor(SensorEntity):
    _attr_has_entity_name = True
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, entry: ConfigEntry, key: str) -> None:
        self._entry = entry
        self._attr_translation_key = key
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_device_info = device_info(entry)

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self._entry.runtime_data.health.add_listener(self.async_write_ha_state))


class WeakestModuleSensor(_HealthSensor):
    """Tiefste Zelle des schwächsten Moduls minus Turm-Median beim tiefsten Ladestand (Median der letzten 7 Tage,
    an denen der Ladestand bis 10 % fiel – vergleichbar über die Jahreszeiten). Negativ = tiefer als die anderen."""

    _attr_device_class = SensorDeviceClass.VOLTAGE
    _attr_native_unit_of_measurement = UnitOfElectricPotential.MILLIVOLT
    _attr_suggested_display_precision = 0
    _attr_icon = "mdi:battery-alert-variant-outline"

    def __init__(self, entry: ConfigEntry) -> None:
        super().__init__(entry, "schwaechstes_modul")

    @property
    def native_value(self) -> int | None:
        w = self._entry.runtime_data.health.weakest
        return w["value"] if w else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        w = self._entry.runtime_data.health.weakest or {}
        return {**{k: w.get(k) for k in ("turm", "modul", "tage", "letzter_tag", "letzter_wert_mv", "soc_letzter_tag",
                                          "vergleich_mv", "aenderung_mv", "module_mv", "soc_grenze")}, **_tausch(self._entry)}


class CapacitySensor(_HealthSensor):
    """Nutzbare Kapazität: zuletzt gemessene Energie von voll bis leer (sonst von leer bis voll) laut Tagesarchiv."""

    _attr_device_class = SensorDeviceClass.ENERGY_STORAGE
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_suggested_display_precision = 1
    _attr_icon = "mdi:battery-heart-variant"

    def __init__(self, entry: ConfigEntry) -> None:
        super().__init__(entry, "nutzbare_kapazitaet")

    def _nominal(self) -> float | None:
        typ = self.hass.states.get(byd_namen.echte_id(self.hass, "battery_type"))
        per = _KWH.get(typ.state) if typ else None
        ids = self.hass.states.async_entity_ids("sensor")
        n = len({x for x in (*ids, *byd_namen.zuordnung(self.hass)) if _MODULE.fullmatch(x)})  # auch anders benannte (ab 1.6.4)
        return round(per * n, 2) if per and n else None

    @property
    def native_value(self) -> float | None:
        c = self._entry.runtime_data.health.capacity
        return c["value"] if c else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        c = self._entry.runtime_data.health.capacity or {}
        nom = self._nominal()
        out = {k: c.get(k) for k in ("richtung", "gemessen_am", "dauer_h", "entnommen_kwh", "entnommen_am", "geladen_kwh",
                                     "geladen_am", "messungen", "kwh_je_100_soc")}
        out["nenn_kwh"] = nom
        out["anteil_nenn_prozent"] = round(100 * c["value"] / nom) if nom and c.get("value") else None
        return out


class BalancingGainSensor(_HealthSensor):
    """Ausgleich aufgeholt (ab 1.2.0): wie viel ein Modul in 30 Tagen gegenüber dem Median seines Turms durch den
    Ausgleich aufgeholt hat, gerechnet aus den Ausgleichsminuten im Tagesarchiv × Ausgleichsstrom (keine Messung).
    Zustand: das Modul mit dem größten Wert; je Modul und Zeitraum (7/30/90 Tage) in den Attributen – die Karte
    Akku-Zellen zeigt das im Modulkasten. + = aufgeholt, − = mehr ausgeglichen als der Median.
    Experimentell und darum standardmäßig deaktiviert: Erst wer ihn in HA aktiviert, bekommt Werte und die Zeile in der
    Karte."""

    _attr_native_unit_of_measurement = "Ah"
    _attr_suggested_display_precision = 2
    _attr_icon = "mdi:scale-unbalanced"
    _attr_entity_registry_enabled_default = False  # experimentell: nur, wer den Sensor bewusst aktiviert
    # keine Langzeitstatistik: der Zustand springt zwischen Modulen, und nach dem Abschalten bliebe sie stehen
    _attr_state_class = None

    def __init__(self, entry: ConfigEntry) -> None:
        super().__init__(entry, "ausgleich_aufgeholt")

    @property
    def native_value(self) -> float | None:
        b = self._entry.runtime_data.health.balancing
        return b["value"] if b else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        b = self._entry.runtime_data.health.balancing or {}
        return {**{k: b.get(k) for k in ("turm", "modul", "bis", "strom_ma", "module_ah_7", "module_ah_30", "module_ah_90",
                                          "tage_7", "tage_30", "tage_90", "tage_unvollstaendig_30")}, **_tausch(self._entry)}


class SocJumpSensor(SensorEntity):
    """Wie weit der Ladestand des BMS zuletzt unten danebenlag: Beim Erreichen von „leer“ (tiefste Zelle ≈ 2,85 V)
    zeigte es noch so viele Prozentpunkte mehr und setzte dann auf 1 % (BMS-Log, „Start end SOC calibration“)."""

    _attr_has_entity_name = True
    _attr_translation_key = "soc_sprung_unten"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_icon = "mdi:arrow-collapse-down"

    def __init__(self, entry: ConfigEntry) -> None:
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_soc_sprung_unten"
        self._attr_device_info = device_info(entry)

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self._entry.runtime_data.bms.add_listener(self.async_write_ha_state))

    @property
    def native_value(self) -> int | None:
        j = (self._entry.runtime_data.bms.summary or {}).get("sprung_unten")
        return j.get("punkte") if j else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        s = self._entry.runtime_data.bms.summary or {}
        j, o = s.get("sprung_unten") or {}, s.get("sprung_oben") or {}
        return {"zeit": j.get("zeit"), "soc_vorher": j.get("soc"), "ziel": j.get("ziel"), "umin_mv": j.get("umin_mv"),
                "mittel_letzte_5": s.get("sprung_unten_mittel_5"), "oben_punkte": o.get("punkte"), "oben_zeit": o.get("zeit")}


class ArchivSensor(SensorEntity):
    """Neuester Tag im Tagesarchiv – gleich, wer schreibt (Integration oder Skript). Ist das nicht gestern, fehlt etwas.
    Das Attribut archiv_quelle sagt der Automation des Paketteils archiv, ob die Integration selbst schreibt."""

    _attr_has_entity_name = True
    _attr_translation_key = "tagesarchiv"
    _attr_device_class = SensorDeviceClass.DATE
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:archive-clock-outline"

    def __init__(self, entry: ConfigEntry) -> None:
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_tagesarchiv"
        self._attr_device_info = device_info(entry)

    async def async_added_to_hass(self) -> None:
        rt = self._entry.runtime_data
        self.async_on_remove(rt.archiv.add_listener(self.async_write_ha_state))
        self.async_on_remove(rt.health.add_listener(self.async_write_ha_state))

    @property
    def native_value(self) -> date | None:
        day = (self._entry.runtime_data.health.info or {}).get("neuester_tag")
        try:
            return date.fromisoformat(day) if day else None
        except ValueError:
            return None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        rt = self._entry.runtime_data
        info, a = rt.health.info or {}, rt.archiv
        mtime = info.get("geaendert")
        return {"tage": info.get("tage"), "geaendert": dt_util.utc_from_timestamp(mtime).isoformat() if mtime else None,
                "archiv_quelle": a.source, "letzter_lauf": a.last.isoformat() if a.last else None,
                "letzter_lauf_ok": a.ok, "ergebnis": a.result, "schreibt_gerade": a.writing,
                "energie_quelle": "wechselrichter" if a.energy else "bms", "energie_zaehler": list(a.energy) if a.energy else None,
                "tage_energie_zaehler": info.get("tage_zaehler"),
                "tageslogs_ordner": a.logs_dir, "tageslogs_heute": a.logs_today}


class ModuleLagSensor(SensorEntity):
    """Rückstand je Modul (ab 1.3.0, „A mit C“): wie viel Ladung ein Modul gegenüber dem Median der Module seines Turms
    weniger hat (Ah, + = weniger geladen). Gemessen beim Laden an der Stufe um 3,34 V, dazwischen mit den
    Ausgleichsminuten fortgeschrieben, mit Spanne. Den Widerstand je Zelle lernt die Integration selbst aus den
    Stromsprüngen. Zustand: das Modul mit dem größten Rückstand; alles je Turm und Modul in den Attributen – die Karte
    Akku-Zellen zeigt es im Modulkasten. Experimentell und darum ab Werk deaktiviert: Erst wer ihn aktiviert, startet das
    Lernen (stündlich, aus dem Recorder)."""

    _attr_has_entity_name = True
    _attr_translation_key = "modul_rueckstand"
    _attr_native_unit_of_measurement = "Ah"
    _attr_suggested_display_precision = 2
    _attr_icon = "mdi:battery-sync-outline"
    _attr_entity_registry_enabled_default = False  # experimentell: nur, wer den Sensor bewusst aktiviert
    _attr_state_class = None  # keine Langzeitstatistik: der Zustand springt zwischen Modulen

    def __init__(self, entry: ConfigEntry) -> None:
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_modul_rueckstand"
        self._attr_device_info = device_info(entry)

    async def async_added_to_hass(self) -> None:
        ms = self._entry.runtime_data.modul_soc
        if ms is not None:
            self.async_on_remove(ms.add_listener(self.async_write_ha_state))

    def _data(self) -> list[dict]:
        ms = self._entry.runtime_data.modul_soc
        return ((ms.data if ms else None) or {}).get("tuerme", [])

    def _max(self) -> tuple[float, int, int] | None:
        cand = [(m["ah"], t["turm"], k + 1) for t in self._data() for k, m in enumerate(t["module"]) if m["ah"] is not None]
        return max(cand) if cand else None

    @property
    def native_value(self) -> float | None:
        m = self._max()
        return m[0] if m else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        tw, ms = self._data(), self._entry.runtime_data.modul_soc
        mx = self._max()

        def zeit(t):
            return dt_util.utc_from_timestamp(t).isoformat() if t else None

        def je(key):
            return [[m[key] for m in t["module"]] for t in tw]

        return {"turm": mx[1] if mx else None, "modul": mx[2] if mx else None,
                "rueckstand_ah": je("ah"), "spanne_ah": je("spanne"), "status": je("status"), "messwert_ah": je("messwert"),
                "gemessen_am": [[zeit(m["gemessen"]) for m in t["module"]] for t in tw],
                "ah_zelle": [t["ah_zelle"] for t in tw],
                "widerstand_spruenge": [t["spruenge"] for t in tw], "widerstand_min": modul_soc.R_MIN,
                "widerstand_bereit": [t["r_bereit"] for t in tw], "widerstand_modul_mohm": [t["r_modul"] for t in tw],
                # ab 1.4.1: üblicher Abstand der letzten Abfragen mit Strom; über dem Höchstwert (80, bis 1.4.1 25) kommt kein Sprung dazu
                "abfrage_abstand_s": [t["abstand"] for t in tw], "abfrage_abstand_max_s": int(modul_soc.TAKT_MAX_S),
                "grund": [t["grund"] for t in tw], "uebersprungen": [t["skip"] for t in tw],
                "letzte_messung": [None if not t["letzte_messung"] else
                                   {"zeit": zeit(t["letzte_messung"]["t"]), "strom_a": t["letzte_messung"]["strom"],
                                    "zellen": t["letzte_messung"]["zellen"]} for t in tw],
                "strom_max_a": modul_soc.STROM_MAX_A, "stufen_mv": list(modul_soc.STUFEN),
                "letzter_lauf": ms.letzter_lauf.isoformat() if ms and ms.letzter_lauf else None,
                "fehler": ms.fehler if ms else None,
                # ab 1.3.1: Turmnummer je Listenplatz (fehlt einem Turm das Ergebnis, rutschen die übrigen nach vorn),
                # ob gerade gerechnet wird und warum ein Turm kein Ergebnis hat – die Karte zeigt sonst gar nichts
                "tuerme": [t["turm"] for t in tw], "rechnet": bool(ms and ms.rechnet),
                "ohne_ergebnis": dict((ms.info.get("ohne") or {}) if ms else {}),
                "hinweis": "keine_module" if ms and ms.info.get("tuerme") == [] else None,
                # ab 1.4.0: Dauerverlust je Modul gegen den Median (Ah/Tag, + = fällt weiter zurück), aus den Messungen gelernt
                "verlust_ah_tag": je("verlust"), "verlust_unsicherheit": je("verlust_sd"), "verlust_status": je("verlust_status"),
                "verlust_messungen": [t["verlust_messungen"] for t in tw], "verlust_tage": [t["verlust_tage"] for t in tw],
                "verlust_grenze_ah_tag": [t["verlust_grenze"] for t in tw],  # „keiner“ = sicher darunter
                "verlust_min": {"messungen": modul_soc.VERLUST_N, "tage": modul_soc.VERLUST_TAGE},
                "ausgleich_ma": [t["ausgleich_ma"] for t in tw], **_tausch(self._entry)}
