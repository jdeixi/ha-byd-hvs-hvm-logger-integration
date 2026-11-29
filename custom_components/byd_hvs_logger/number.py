"""Zahl-Entität „Abfrageintervall“ – die Karte stellt sie ein (Knopf „⏱ Abfrage“)."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import CONF_POLL, POLL_MAX, POLL_MIN
from .entity import device_info


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    async_add_entities([PollNumber(entry)])


class PollNumber(NumberEntity):
    """0 = aus (Intervall von byd_hvs), sonst Abstand in Sekunden, in dem byd_hvs angestoßen wird."""

    _attr_has_entity_name = True
    _attr_translation_key = "abfrageintervall"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:timer-sync-outline"
    _attr_mode = NumberMode.BOX
    _attr_native_min_value = 0
    _attr_native_max_value = POLL_MAX
    _attr_native_step = 1
    _attr_native_unit_of_measurement = UnitOfTime.SECONDS

    def __init__(self, entry: ConfigEntry) -> None:
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_{CONF_POLL}"
        self._attr_device_info = device_info(entry)

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self._entry.runtime_data.poller.add_listener(self.async_write_ha_state))

    @property
    def native_value(self) -> float:
        return float(self._entry.runtime_data.poller.seconds)

    async def async_set_native_value(self, value: float) -> None:
        v = int(round(value))
        if v and v < POLL_MIN:
            v = POLL_MIN  # byd_hvs bzw. das BMU verkraften keine kürzeren Abstände
        self._entry.runtime_data.poller.apply(v)  # sofort übernehmen (meldet sich über den Listener)
        # und in den Optionen speichern, damit es einen Neustart überdauert
        self.hass.config_entries.async_update_entry(self._entry, options={**self._entry.options, CONF_POLL: v})
