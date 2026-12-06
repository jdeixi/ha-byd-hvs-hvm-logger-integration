"""Knöpfe „BMS-Log jetzt lesen“, „Tagesarchiv jetzt schreiben“ und „Tageslogs von heute schreiben“."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entity import device_info


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    async_add_entities([BmsReadButton(entry), ArchivWriteButton(entry), LogsTodayButton(entry)])


class BmsReadButton(ButtonEntity):
    _attr_has_entity_name = True
    _attr_translation_key = "bmslog_lesen"
    _attr_icon = "mdi:database-refresh-outline"

    def __init__(self, entry: ConfigEntry) -> None:
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_bmslog_lesen"
        self._attr_device_info = device_info(entry)

    async def async_press(self) -> None:
        bms = self._entry.runtime_data.bms
        why = bms.cannot_run()
        if why:
            raise HomeAssistantError(why)
        if bms.source == "skript":
            await bms.async_run()  # stößt nur die Aktion an – kehrt sofort zurück
            return
        # selbst lesen dauert Minuten (Pausen für byd_hvs): im Hintergrund, der Knopf kehrt sofort zurück
        self._entry.async_create_background_task(self.hass, bms.async_run(), "byd_hvs_logger BMS-Log lesen")


class ArchivWriteButton(ButtonEntity):
    """Fehlende Tage der letzten 9 Tage jetzt ins Tagesarchiv schreiben (selbst oder über die Aktion des Paketteils)."""

    _attr_has_entity_name = True
    _attr_translation_key = "archiv_schreiben"
    _attr_icon = "mdi:archive-arrow-down-outline"

    def __init__(self, entry: ConfigEntry) -> None:
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_archiv_schreiben"
        self._attr_device_info = device_info(entry)

    async def async_press(self) -> None:
        archiv = self._entry.runtime_data.archiv
        why = archiv.cannot_run()
        if why:
            raise HomeAssistantError(why)
        # dauert Sekunden bis eine Minute: im Hintergrund, der Knopf kehrt sofort zurück (Ergebnis im Sensor „Tagesarchiv“)
        self._entry.async_create_background_task(self.hass, archiv.async_run(), "byd_hvs_logger Tagesarchiv schreiben")


class LogsTodayButton(ButtonEntity):
    """Den laufenden Tag „bis jetzt“ als Dateien im Format des BYD-Loggers schreiben (der Nachtlauf ersetzt sie später
    durch den ganzen Tag). Nur verfügbar, wenn ein Ordner für die Tageslogs eingestellt ist und die Integration schreibt."""

    _attr_has_entity_name = True
    _attr_translation_key = "tageslogs_heute"
    _attr_icon = "mdi:file-clock-outline"

    def __init__(self, entry: ConfigEntry) -> None:
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_tageslogs_heute"
        self._attr_device_info = device_info(entry)

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self._entry.runtime_data.archiv.add_listener(self.async_write_ha_state))

    @property
    def available(self) -> bool:
        archiv = self._entry.runtime_data.archiv
        return bool(archiv.logs_dir) and archiv.source == "intern"

    async def async_press(self) -> None:
        # dauert Sekunden: abwarten, damit ein Fehler (Ordner fehlt, Sensoren fehlen) gleich am Knopf erscheint
        ok, result = await self._entry.runtime_data.archiv.async_logs_today()
        if not ok:
            raise HomeAssistantError(result)
