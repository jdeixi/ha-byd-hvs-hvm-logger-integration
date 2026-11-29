"""Sensoren „BMS-Log nächster Lesevorgang“, „BMS-Log zuletzt angestoßen“ und „letzte Kalibrierung (BMS)“."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .entity import device_info


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    async_add_entities([BmsTimeSensor(entry, "bmslog_naechster"), BmsTimeSensor(entry, "bmslog_zuletzt"), BmsCalibrationSensor(entry)])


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
