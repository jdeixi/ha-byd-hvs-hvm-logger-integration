"""Adresse des Akkus (ab 0.9.0).

Die Integration liest das BMS-Log selbst aus dem Akku und braucht dafür seine Adresse. Bis 0.8.0 holte sie sich die bei
jedem Lauf aus dem Konfigurationseintrag von byd_hvs. Seit 0.9.0 steht die Adresse in den **eigenen** Einstellungen
(``akku_adresse``, ``akku_port``); im Betrieb wird nur noch dort nachgesehen (``aus_optionen``).

Der Eintrag von byd_hvs wird nur noch an **einer** Stelle gelesen – ``vorschlag`` – und nur dafür:
- als Vorschlag im Einrichtungsdialog und in „Konfigurieren“ (der Nutzer sieht ihn und speichert ihn selbst);
- einmal beim Umstieg einer bestehenden Installation (``async_migrate_entry``), damit das BMS-Log nach dem Update
  ohne Zutun weiterläuft.
byd_hvs zeigt die Adresse sonst nirgends (kein Gerät, kein Attribut) – einen anderen Weg zum Vorschlag gibt es nicht.
"""

from __future__ import annotations

from collections.abc import Mapping
import re
from typing import Any

from homeassistant.core import HomeAssistant, callback

from .const import BYD_DOMAIN, CONF_HOST, CONF_PORT, PORT_DEFAULT

# IPv4-Adresse oder Rechnername: Buchstaben, Ziffern, Punkt, Bindestrich – kein „http://“, kein Pfad, kein Port
_NAME = re.compile(r"^(?!-)[A-Za-z0-9-]{1,63}(?<!-)(\.(?!-)[A-Za-z0-9-]{1,63}(?<!-))*$")
_ZAHLEN = re.compile(r"^[0-9.]+$")


def sauber(text: Any) -> str:
    """Eingabe ohne Leerzeichen außen (leer = keine Adresse)."""
    return str(text or "").strip()


def gueltig(host: str) -> bool:
    """Nur die Form prüfen – verbunden wird hier nicht (der Akku nimmt nur eine Verbindung an, byd_hvs fragt ihn ab)."""
    if not host or len(host) > 253 or not _NAME.match(host):
        return False
    if _ZAHLEN.match(host):  # sieht aus wie eine IPv4-Adresse: dann muss es auch eine sein
        teile = host.split(".")
        return len(teile) == 4 and all(t.isdigit() and len(t) <= 3 and int(t) <= 255 for t in teile)
    return True


def port_zahl(wert: Any) -> int:
    try:
        port = int(wert)
    except (TypeError, ValueError):
        return PORT_DEFAULT
    return port if 1 <= port <= 65535 else PORT_DEFAULT


def aus_optionen(options: Mapping[str, Any]) -> tuple[str | None, int]:
    """Adresse und Port aus den eigenen Einstellungen. Die einzige Quelle im Betrieb."""
    host = sauber(options.get(CONF_HOST))
    return (host if gueltig(host) else None), port_zahl(options.get(CONF_PORT))


@callback
def vorschlag(hass: HomeAssistant) -> tuple[str | None, int]:
    """Die Adresse, die byd_hvs abfragt – als Vorschlag für den Dialog und einmal beim Umstieg (siehe oben).

    Die einzige Stelle, an der Daten aus dem Eintrag von byd_hvs gelesen werden. Geändert wird dort nichts.
    """
    for e in hass.config_entries.async_entries(BYD_DOMAIN):
        host = sauber(e.data.get("ip_address") or e.data.get("host"))
        if gueltig(host):
            return host, port_zahl(e.data.get("port"))
    return None, PORT_DEFAULT
