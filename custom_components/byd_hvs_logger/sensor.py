"""Sensoren „BMS-Log nächster Lesevorgang“, „BMS-Log zuletzt angestoßen“, „letzte Kalibrierung (BMS)“, „Tagesarchiv“
und die Frühwarnung: „Schwächstes Modul“, „Nutzbare Kapazität“ (Tagesarchiv) und „SOC-Sprung unten“ (BMS-Log); ab 1.2.0
„Ausgleich aufgeholt“ (Tagesarchiv).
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

from .entity import device_info


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    async_add_entities([BmsTimeSensor(entry, "bmslog_naechster"), BmsTimeSensor(entry, "bmslog_zuletzt"), BmsCalibrationSensor(entry),
                        WeakestModuleSensor(entry), CapacitySensor(entry), BalancingGainSensor(entry), SocJumpSensor(entry),
                        ArchivSensor(entry)])
    if entry.runtime_data.kennzahlen is not None:
        entry.runtime_data.kennzahlen.async_setup_sensors(async_add_entities)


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
        return {k: w.get(k) for k in ("turm", "modul", "tage", "letzter_tag", "letzter_wert_mv", "soc_letzter_tag",
                                       "vergleich_mv", "aenderung_mv", "module_mv", "soc_grenze")}


class CapacitySensor(_HealthSensor):
    """Nutzbare Kapazität: zuletzt gemessene Energie von voll bis leer (sonst von leer bis voll) laut Tagesarchiv."""

    _attr_device_class = SensorDeviceClass.ENERGY_STORAGE
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_suggested_display_precision = 1
    _attr_icon = "mdi:battery-heart-variant"

    def __init__(self, entry: ConfigEntry) -> None:
        super().__init__(entry, "nutzbare_kapazitaet")

    def _nominal(self) -> float | None:
        typ = self.hass.states.get("sensor.byd_battery_type")
        per = _KWH.get(typ.state) if typ else None
        n = sum(1 for eid in self.hass.states.async_entity_ids("sensor") if _MODULE.fullmatch(eid))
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
        return {k: b.get(k) for k in ("turm", "modul", "bis", "strom_ma", "module_ah_7", "module_ah_30", "module_ah_90",
                                       "tage_7", "tage_30", "tage_90", "tage_unvollstaendig_30")}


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
