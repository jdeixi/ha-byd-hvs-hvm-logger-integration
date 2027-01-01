"""Die Sensoren von byd_hvs finden, auch wenn sie anders heißen als üblich (ab 1.6.4).

Tagesarchiv, Tageslogs und „Rückstand je Modul“ rechnen mit den üblichen Namen (``sensor.byd_state_of_charge``, ``sensor.byd_power``
…). Manche Fassungen von byd_hvs bzw. Home Assistant legen sie anders an (``sensor.byd_battery_<Seriennummer>_…``, ``…_2``), und man
kann sie umbenennen. Bis 1.6.3 schrieb das Archiv dann Tage ohne Ladestand und Leistung und meldete Erfolg.

Gesucht wird wie in der Karte Akku-Zellen und in den Kennzahlen: im Entitäts-Register über die Plattform ``byd_hvs`` und die Kennung
(``unique_id`` ``byd_<Seriennummer>_soc``, ``…_hvs_soc_diagnosis_1``, ``…_tower1_module1``), die in allen Fassungen gleich ist. Gibt es
den üblichen Namen, bleibt es dabei. Ist es nicht eindeutig, gibt es keinen Eintrag: Dann fehlt der Wert, und das Archiv meldet es.

Die echte ID kann die Seriennummer enthalten: nie ins Protokoll, in eine Meldung oder in die Diagnose schreiben.
"""

from __future__ import annotations

import re

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er

from .const import BYD_DOMAIN, BYD_PREFIX

# Ende der üblichen ID → Kennung, nur wo beides verschieden ist (sonst gilt die Kennung selbst: power, battery_voltage, modules …)
_ANLAGE = {"state_of_charge": "soc", "state_of_health": "soh", "modulecellcount": "module_cell_count",
           "modulecelltempcount": "module_cell_temp_count"}
# tower_<t>_<Ende> → <Kennung>_<t>
_TURM = {"soc_diagnosis": "hvs_soc_diagnosis", "state_of_health": "soh", "battery_voltage": "battery_volt", "output_voltage": "out_volt",
         "temperature_min_cell": "min_cell_temp", "temperature_max_cell": "max_cell_temp", "temperature_min_cell_no": "min_cell_temp_cell",
         "temperature_max_cell_no": "max_cell_temp_cell", "voltage_min_cell_no": "min_cell_voltage_cell",
         "voltage_max_cell_no": "max_cell_voltage_cell"}
_ANLAGE_UM, _TURM_UM = {v: k for k, v in _ANLAGE.items()}, {v: k for k, v in _TURM.items()}
_UID = re.compile(r"byd_[A-Za-z0-9]*_(.+)")
_MODUL = re.compile(r"tower(\d+)_module(\d+)")
_JE_TURM = re.compile(r"(.+)_(\d)")
_ZELLE = re.compile(r"cell_(?:voltage|temperature)_\d+_")  # einzelne Zellen: braucht hier niemand


def ueblich(unique_id: str) -> str | None:
    """Die übliche Entitäts-ID zu einer Kennung von byd_hvs."""
    m = _UID.fullmatch(unique_id)
    if m is None or _ZELLE.match(m[1]):
        return None
    if t := _MODUL.fullmatch(m[1]):
        name = f"tower_{t[1]}_module_{t[2]}"
    elif t := _JE_TURM.fullmatch(m[1]):
        name = f"tower_{t[2]}_{_TURM_UM.get(t[1], t[1])}"
    else:
        name = _ANLAGE_UM.get(m[1], m[1])
    return f"sensor.{BYD_PREFIX}_{name}"


@callback
def zuordnung(hass: HomeAssistant) -> dict[str, str]:
    """{übliche ID: echte ID} für die Sensoren, die anders heißen. Leer, wenn alle so heißen wie üblich."""
    alle = er.async_get(hass).entities
    byd = [e for e in alle.values() if e.platform == BYD_DOMAIN and e.entity_id.startswith("sensor.")]
    if not byd:
        return {}
    # Zwei Akkus mit byd_hvs: nur die Sensoren des Eintrags, dem der Name des ersten Moduls gehört (sonst des ersten Eintrags)
    eintraege = [e.entry_id for e in hass.config_entries.async_entries(BYD_DOMAIN) if not e.disabled_by]
    if len(eintraege) > 1:
        erstes = next((e.config_entry_id for e in byd if e.entity_id == f"sensor.{BYD_PREFIX}_tower_1_module_1"), None)
        akku = erstes if erstes in eintraege else eintraege[0]
        byd = [e for e in byd if e.config_entry_id == akku]
    gruppen: dict[str, list] = {}
    for e in byd:
        if soll := ueblich(str(e.unique_id or "")):
            gruppen.setdefault(soll, []).append(e)

    def lebt(eid: str) -> bool:
        st = hass.states.get(eid)
        return st is not None and not st.attributes.get("restored")

    eigene, out = {e.entity_id for e in byd}, {}
    for soll, es in gruppen.items():
        lebend = [e.entity_id for e in es if lebt(e.entity_id)]
        if soll in lebend or (soll not in eigene and lebt(soll) and getattr(alle.get(soll), "platform", None) != BYD_DOMAIN):
            continue  # es gibt den üblichen Namen (auch als eigener Sensor des Nutzers)
        ids = lebend or [e.entity_id for e in es if not e.disabled_by] or [e.entity_id for e in es]
        if len(ids) == 1 and ids[0] != soll:
            out[soll] = ids[0]
    return out


@callback
def echte_id(hass: HomeAssistant, name: str) -> str:
    """Die Entität zu einem Namen ohne Anfang, z. B. „towers“ → sensor.byd_towers oder wie der Sensor hier wirklich heißt."""
    soll = f"sensor.{BYD_PREFIX}_{name}"
    return soll if hass.states.get(soll) is not None else zuordnung(hass).get(soll, soll)
