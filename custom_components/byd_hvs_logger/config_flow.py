"""Einrichtung: eine Instanz, optional gleich das Abfrageintervall. Ab 0.8.0 zeigen beide Dialoge die Prüfung
„gefunden / fehlt“ (pruefung.py) – nur gelesen, als ✓ / ✗ / – vor festen Zeilen aus den Übersetzungen.

Ab 0.9.0 fragen beide Dialoge die Adresse des Akkus ab (für das BMS-Log). Vorgeschlagen wird die, die byd_hvs
abfragt (adresse.vorschlag); gespeichert wird sie in den eigenen Einstellungen, und nur dort sieht die Integration
im Betrieb nach. Geprüft wird nur die Form – verbunden wird im Dialog nicht."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers.selector import (DateSelector, EntitySelector, EntitySelectorConfig, SelectSelector,
                                            SelectSelectorConfig, SelectSelectorMode, TextSelector)
from homeassistant.util import dt as dt_util

from . import adresse, health, pruefung
from .const import (ARCHIV_SOURCES, BMS_CHOICES, BMS_DEFAULT, BMS_SOURCES, CONF_ARCHIV_SOURCE, CONF_BMS, CONF_BMS_SOURCE,
                    CONF_ENERGY_IN, CONF_ENERGY_OUT, CONF_HOST, CONF_LOGS_DIR, CONF_MODUL_TAUSCH, CONF_POLL, CONF_PORT,
                    CONF_TAUSCH_LOESCHEN, DOMAIN, PORT_DEFAULT, POLL_MAX, POLL_MIN)

_ENERGY = (CONF_ENERGY_IN, CONF_ENERGY_OUT)


def _schema(poll: int, bms: int, akku: tuple[str | None, int], source: str | None = None, archiv: str | None = None,
            energy: dict | None = None, logs: str | None = None, tausch: str | None = None,
            loeschen: bool = False) -> vol.Schema:
    fields = {
        vol.Required(CONF_POLL, default=poll): vol.All(vol.Coerce(int), vol.Range(min=0, max=POLL_MAX)),
        vol.Required(CONF_BMS, default=bms): vol.All(vol.Coerce(int), vol.In(BMS_CHOICES)),
    }
    if source is not None:  # nur in den Optionen: wer liest das BMS-Log
        fields[vol.Required(CONF_BMS_SOURCE, default=source)] = SelectSelector(SelectSelectorConfig(
            options=BMS_SOURCES, translation_key=CONF_BMS_SOURCE, mode=SelectSelectorMode.LIST))
    # Adresse des Akkus (ab 0.9.0): leer = keine. Nur ein Vorschlag im Feld – gespeichert wird, was abgeschickt wird.
    fields[vol.Optional(CONF_HOST, description={"suggested_value": akku[0] or ""})] = TextSelector()
    fields[vol.Required(CONF_PORT, default=akku[1])] = vol.All(vol.Coerce(int), vol.Range(min=1, max=65535))
    if archiv is not None:  # nur in den Optionen: wer schreibt das Tagesarchiv
        fields[vol.Required(CONF_ARCHIV_SOURCE, default=archiv)] = SelectSelector(SelectSelectorConfig(
            options=ARCHIV_SOURCES, translation_key=CONF_ARCHIV_SOURCE, mode=SelectSelectorMode.LIST))
    if energy is not None:  # nur in den Optionen: Akku-Energiezähler des Wechselrichters (beide oder keiner)
        for key in _ENERGY:
            fields[vol.Optional(key, description={"suggested_value": energy.get(key)})] = EntitySelector(
                EntitySelectorConfig(domain="sensor", device_class="energy"))
        # nur in den Optionen: Ordner für die Tageslogs im Format des BYD-Loggers (leer = aus)
        fields[vol.Optional(CONF_LOGS_DIR, description={"suggested_value": logs or ""})] = TextSelector()
        # nur in den Optionen, ab 1.6.0: Tag des letzten Modul-Tauschs (leer = nie). Das Datumsfeld von HA hat nichts zum
        # Leeren – darum ein Haken dafür, sobald ein Datum drinsteht
        fields[vol.Optional(CONF_MODUL_TAUSCH, description={"suggested_value": tausch})] = DateSelector()
        if tausch:
            fields[vol.Optional(CONF_TAUSCH_LOESCHEN, default=loeschen)] = bool
    return vol.Schema(fields)


def _check(user_input: dict[str, Any]) -> dict[str, str]:
    errors = {CONF_POLL: "too_low"} if 0 < user_input[CONF_POLL] < POLL_MIN else {}
    host = adresse.sauber(user_input.get(CONF_HOST))
    if host and not adresse.gueltig(host):
        errors[CONF_HOST] = "adresse_bad"
    return errors


def _akku(hass, options: dict[str, Any], user_input: dict[str, Any] | None) -> tuple[str | None, int]:
    """Was im Feld steht: die Eingabe von eben, sonst die eigene Einstellung, sonst der Vorschlag aus byd_hvs."""
    if user_input is not None:
        return adresse.sauber(user_input.get(CONF_HOST)) or None, adresse.port_zahl(user_input.get(CONF_PORT))
    if adresse.sauber(options.get(CONF_HOST)):
        return adresse.sauber(options.get(CONF_HOST)), adresse.port_zahl(options.get(CONF_PORT))
    return adresse.vorschlag(hass)


def _mit_adresse(data: dict[str, Any], user_input: dict[str, Any]) -> dict[str, Any]:
    """Adresse ohne Leerzeichen speichern; ein geleertes Feld heißt: keine Adresse."""
    host = adresse.sauber(user_input.get(CONF_HOST))
    data[CONF_PORT] = adresse.port_zahl(user_input.get(CONF_PORT, PORT_DEFAULT))
    if host:
        data[CONF_HOST] = host
    else:
        data.pop(CONF_HOST, None)
    return data


class BydHvsLoggerConfigFlow(ConfigFlow, domain=DOMAIN):
    """Einrichtungsdialog."""

    VERSION = 1
    MINOR_VERSION = 2  # 1.2 (ab 0.9.0): Adresse des Akkus in den eigenen Optionen – Umstieg in async_migrate_entry

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = _check(user_input)
            if not errors:
                return self.async_create_entry(title="BYD HVS/HVM Logger", data={}, options=_mit_adresse(
                    {CONF_POLL: user_input[CONF_POLL], CONF_BMS: user_input[CONF_BMS]}, user_input))
        cur = user_input or {}
        return self.async_show_form(step_id="user", errors=errors,
                                    data_schema=_schema(int(cur.get(CONF_POLL, 0)), int(cur.get(CONF_BMS, BMS_DEFAULT)),
                                                        _akku(self.hass, {}, user_input)),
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
        ph: dict[str, str] = {"ein": "–", "eout": "–", "falsch": "–", "tage": "0", "fehler": "", "typ": "–", "max": "–", "n": "–",
                              **pruefung.zeichen(pruefung.pruefen(self.hass)), **pruefung.links(self.hass)}
        o = self._entry.options
        rt = getattr(self._entry, "runtime_data", None)
        if user_input is not None:
            errors = _check(user_input)
            roh = None if user_input.get(CONF_TAUSCH_LOESCHEN) else user_input.get(CONF_MODUL_TAUSCH)
            tausch = health.tausch_tag(roh)
            if roh and (tausch is None or tausch > dt_util.now().date()):
                errors[CONF_MODUL_TAUSCH] = "tausch_bad"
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
                g = await rt.archiv.async_logs_grund(logs)
                if g:
                    errors["base"] = g[0]
                    ph.update(g[1])
            if not errors:
                data = _mit_adresse({**o, **user_input, CONF_LOGS_DIR: logs}, user_input)
                for key in _ENERGY:  # geleertes Feld = ohne Zähler
                    if not user_input.get(key):
                        data.pop(key, None)
                if not logs:  # geleertes Feld = ohne Tageslogs
                    data.pop(CONF_LOGS_DIR, None)
                data.pop(CONF_TAUSCH_LOESCHEN, None)
                if tausch:
                    data[CONF_MODUL_TAUSCH] = tausch.isoformat()
                else:  # Haken gesetzt oder Feld leer = nie getauscht
                    data.pop(CONF_MODUL_TAUSCH, None)
                return self.async_create_entry(data=data)
        src = o.get(CONF_BMS_SOURCE) or (rt.bms.source if rt else "intern")
        arc = o.get(CONF_ARCHIV_SOURCE) or (rt.archiv.source if rt else "intern")
        cur = user_input if user_input is not None else o
        return self.async_show_form(step_id="init", data_schema=_schema(int(o.get(CONF_POLL, 0)), int(o.get(CONF_BMS, BMS_DEFAULT)),
                                                                        _akku(self.hass, dict(o), user_input), src, arc,
                                                                        {k: cur.get(k) for k in _ENERGY}, str(cur.get(CONF_LOGS_DIR) or ""),
                                                                        cur.get(CONF_MODUL_TAUSCH) or None,
                                                                        bool(cur.get(CONF_TAUSCH_LOESCHEN))),
                                    errors=errors, description_placeholders=ph)
