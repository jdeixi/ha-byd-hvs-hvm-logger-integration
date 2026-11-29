"""Sensoren „BMS-Log nächster Lesevorgang“ und „BMS-Log zuletzt angestoßen“."""

from __future__ import annotations

from datetime import datetime

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entity import device_info


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    async_add_entities([BmsTimeSensor(entry, "bmslog_naechster"), BmsTimeSensor(entry, "bmslog_zuletzt")])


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
