"""Auswahl „BMS-Log lesen alle“ – aus, 2, 3, 6, 12 oder 24 Stunden."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import BMS_CHOICES, CONF_BMS
from .entity import device_info


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    async_add_entities([BmsIntervalSelect(entry)])


class BmsIntervalSelect(SelectEntity):
    """Optionen sind Stunden als Text ("0" = aus); angezeigt werden sie übersetzt („alle 3 h“)."""

    _attr_has_entity_name = True
    _attr_translation_key = "bmslog_intervall"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:database-clock-outline"
    _attr_options = [str(h) for h in BMS_CHOICES]

    def __init__(self, entry: ConfigEntry) -> None:
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_{CONF_BMS}"
        self._attr_device_info = device_info(entry)

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self._entry.runtime_data.bms.add_listener(self.async_write_ha_state))

    @property
    def current_option(self) -> str:
        return str(self._entry.runtime_data.bms.hours)

    async def async_select_option(self, option: str) -> None:
        h = int(option)
        self._entry.runtime_data.bms.apply(h)
        self.hass.config_entries.async_update_entry(self._entry, options={**self._entry.options, CONF_BMS: h})
