"""Knopf „BMS-Log jetzt lesen“."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import BMS_SERVICE
from .entity import device_info


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    async_add_entities([BmsReadButton(entry)])


class BmsReadButton(ButtonEntity):
    _attr_has_entity_name = True
    _attr_translation_key = "bmslog_lesen"
    _attr_icon = "mdi:database-refresh-outline"

    def __init__(self, entry: ConfigEntry) -> None:
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_bmslog_lesen"
        self._attr_device_info = device_info(entry)

    async def async_press(self) -> None:
        if not await self._entry.runtime_data.bms.async_run():
            raise HomeAssistantError(f"Aktion {BMS_SERVICE[0]}.{BMS_SERVICE[1]} fehlt – Paketteil bmslog einbauen")
