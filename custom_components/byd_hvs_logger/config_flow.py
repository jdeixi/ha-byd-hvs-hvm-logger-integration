"""Einrichtung: eine Instanz, optional gleich das Abfrageintervall."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback

from .const import BMS_CHOICES, BMS_DEFAULT, CONF_BMS, CONF_POLL, DOMAIN, POLL_MAX, POLL_MIN


def _schema(poll: int, bms: int) -> vol.Schema:
    return vol.Schema({
        vol.Required(CONF_POLL, default=poll): vol.All(vol.Coerce(int), vol.Range(min=0, max=POLL_MAX)),
        vol.Required(CONF_BMS, default=bms): vol.All(vol.Coerce(int), vol.In(BMS_CHOICES)),
    })


def _check(value: int) -> dict[str, str]:
    return {CONF_POLL: "too_low"} if 0 < value < POLL_MIN else {}


class BydHvsLoggerConfigFlow(ConfigFlow, domain=DOMAIN):
    """Einrichtungsdialog."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = _check(user_input[CONF_POLL])
            if not errors:
                return self.async_create_entry(title="BYD HVS/HVM Logger", data={},
                                               options={CONF_POLL: user_input[CONF_POLL], CONF_BMS: user_input[CONF_BMS]})
        return self.async_show_form(step_id="user", data_schema=_schema(0, BMS_DEFAULT), errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return BydHvsLoggerOptionsFlow()


class BydHvsLoggerOptionsFlow(OptionsFlow):
    """Abfrageintervall ändern (auch über die Karte bzw. die Zahl-Entität möglich)."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = _check(user_input[CONF_POLL])
            if not errors:
                return self.async_create_entry(data={**self.config_entry.options, **user_input})
        o = self.config_entry.options
        return self.async_show_form(step_id="init", data_schema=_schema(int(o.get(CONF_POLL, 0)), int(o.get(CONF_BMS, BMS_DEFAULT))), errors=errors)
