"""Einrichtung: eine Instanz, optional gleich das Abfrageintervall. Ab 0.8.0 zeigen beide Dialoge die Prüfung
„gefunden / fehlt“ (pruefung.py) – nur gelesen, als ✓ / ✗ / – vor festen Zeilen aus den Übersetzungen."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers.selector import (EntitySelector, EntitySelectorConfig, SelectSelector, SelectSelectorConfig,
                                            SelectSelectorMode, TextSelector)

from . import pruefung
from .const import (ARCHIV_SOURCES, BMS_CHOICES, BMS_DEFAULT, BMS_SOURCES, CONF_ARCHIV_SOURCE, CONF_BMS, CONF_BMS_SOURCE,
                    CONF_ENERGY_IN, CONF_ENERGY_OUT, CONF_LOGS_DIR, CONF_POLL, DOMAIN, POLL_MAX, POLL_MIN)

_ENERGY = (CONF_ENERGY_IN, CONF_ENERGY_OUT)


def _schema(poll: int, bms: int, source: str | None = None, archiv: str | None = None,
            energy: dict | None = None, logs: str | None = None) -> vol.Schema:
    fields = {
        vol.Required(CONF_POLL, default=poll): vol.All(vol.Coerce(int), vol.Range(min=0, max=POLL_MAX)),
        vol.Required(CONF_BMS, default=bms): vol.All(vol.Coerce(int), vol.In(BMS_CHOICES)),
    }
    if source is not None:  # nur in den Optionen: wer liest das BMS-Log
        fields[vol.Required(CONF_BMS_SOURCE, default=source)] = SelectSelector(SelectSelectorConfig(
            options=BMS_SOURCES, translation_key=CONF_BMS_SOURCE, mode=SelectSelectorMode.LIST))
    if archiv is not None:  # nur in den Optionen: wer schreibt das Tagesarchiv
        fields[vol.Required(CONF_ARCHIV_SOURCE, default=archiv)] = SelectSelector(SelectSelectorConfig(
            options=ARCHIV_SOURCES, translation_key=CONF_ARCHIV_SOURCE, mode=SelectSelectorMode.LIST))
    if energy is not None:  # nur in den Optionen: Akku-Energiezähler des Wechselrichters (beide oder keiner)
        for key in _ENERGY:
            fields[vol.Optional(key, description={"suggested_value": energy.get(key)})] = EntitySelector(
                EntitySelectorConfig(domain="sensor", device_class="energy"))
        # nur in den Optionen: Ordner für die Tageslogs im Format des BYD-Loggers (leer = aus)
        fields[vol.Optional(CONF_LOGS_DIR, description={"suggested_value": logs or ""})] = TextSelector()
    return vol.Schema(fields)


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
        return self.async_show_form(step_id="user", data_schema=_schema(0, BMS_DEFAULT), errors=errors,
                                    description_placeholders={**pruefung.zeichen(pruefung.pruefen(self.hass)),
                                                              **pruefung.links(self.hass)})

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return BydHvsLoggerOptionsFlow(config_entry)


class BydHvsLoggerOptionsFlow(OptionsFlow):
    """Abfrageintervall, BMS-Log und Tagesarchiv einstellen (Abfrageintervall auch über die Karte bzw. die Zahl-Entität)."""

    def __init__(self, entry: ConfigEntry) -> None:
        # eigener Name: `self.config_entry` stellt Home Assistant erst ab 2024.12 selbst bereit (2024.11 kennt es nicht)
        self._entry = entry

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        ph: dict[str, str] = {"ein": "–", "eout": "–", "falsch": "–", "tage": "0", "fehler": "",
                              **pruefung.zeichen(pruefung.pruefen(self.hass)), **pruefung.links(self.hass)}
        o = self._entry.options
        rt = getattr(self._entry, "runtime_data", None)
        if user_input is not None:
            errors = _check(user_input[CONF_POLL])
            ein, eout = user_input.get(CONF_ENERGY_IN), user_input.get(CONF_ENERGY_OUT)
            if not errors and bool(ein) != bool(eout):
                errors["base"] = "energy_both"
            elif not errors and ein and (ein, eout) != (o.get(CONF_ENERGY_IN), o.get(CONF_ENERGY_OUT)) and rt is not None:
                if ein == eout:
                    errors["base"] = "energy_both"
                else:
                    c = await rt.archiv.async_check_energy((ein, eout))
                    if c.get("fehler"):
                        errors["base"], ph["fehler"] = "energy_error", c["fehler"]
                    elif not c.get("ok"):
                        fmt = lambda x: "–" if x is None else f"{x:.2f}".replace(".", ",")  # noqa: E731
                        errors["base"] = "energy_bad"
                        ph.update(ein=fmt(c["in"]), eout=fmt(c["out"]), tage=str(c["tage"]),
                                  falsch=" / ".join(fmt(x) for x in c["falsch"]))
            logs = str(user_input.get(CONF_LOGS_DIR) or "").strip()
            if not errors and logs and logs != str(o.get(CONF_LOGS_DIR) or "") and rt is not None:
                why = await rt.archiv.async_check_logs(logs)
                if why:
                    errors["base"], ph["fehler"] = "logs_bad", why
            if not errors:
                data = {**o, **user_input, CONF_LOGS_DIR: logs}
                for key in _ENERGY:  # geleertes Feld = ohne Zähler
                    if not user_input.get(key):
                        data.pop(key, None)
                if not logs:  # geleertes Feld = ohne Tageslogs
                    data.pop(CONF_LOGS_DIR, None)
                return self.async_create_entry(data=data)
        src = o.get(CONF_BMS_SOURCE) or (rt.bms.source if rt else "intern")
        arc = o.get(CONF_ARCHIV_SOURCE) or (rt.archiv.source if rt else "intern")
        cur = user_input if user_input is not None else o
        return self.async_show_form(step_id="init", data_schema=_schema(int(o.get(CONF_POLL, 0)), int(o.get(CONF_BMS, BMS_DEFAULT)), src, arc,
                                                                        {k: cur.get(k) for k in _ENERGY}, str(cur.get(CONF_LOGS_DIR) or "")),
                                    errors=errors, description_placeholders=ph)
