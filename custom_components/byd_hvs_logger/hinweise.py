"""Hinweise unter Einstellungen → Reparaturen (ab 0.8.0).

Die Integration meldet dort nur, was sie sicher erkennt (siehe pruefung.py), und ändert nie etwas. Jeder Hinweis
verschwindet von selbst, sobald die Ursache weg ist – ohne Neustart.

Gegen Fehlalarm:
- Die erste Prüfung läuft erst 2 Minuten nach dem Start von Home Assistant (byd_hvs braucht seine erste Abfrage);
  Änderungen am Register oder am Eintrag von byd_hvs ziehen sie nicht vor.
- Ein Befund muss zweimal hintereinander gelten (60 s Abstand), bevor der Hinweis erscheint. Weg ist er sofort.
- Lebt kein Sensor von byd_hvs (Akku nicht erreichbar), wird „Modul-Sensoren fehlen“ nicht beurteilt.
- „Adresse des Akkus fehlt“ (ab 0.9.0) kommt nur aus den eigenen Einstellungen: BMS-Log liest die Integration selbst,
  das Lesen ist an, das Feld ist leer.
- „Kennzahl-Sensoren liefern nichts mehr“ (ab 0.9.0): nur wenn ein fremder Sensor unter einer der vier festen IDs nur
  noch im Register steht (Zustand ``restored``) – zweimal hintereinander, also frühestens 3 Minuten nach dem Start.
- „Kopf-Sensoren deaktiviert“ (ab 1.0.1): „Modules“, „Module Cell Count“ oder bei mehreren Türmen „Towers“ von
  byd_hvs ist deaktiviert und keiner mit derselben Kennung lebt; nur wenn byd_hvs lebt und Modul-Sensoren da sind.

„Ignorieren“ bleibt: Home Assistant vergisst es, sobald ein Hinweis gelöscht wird. Beim bloßen Neuladen der Integration
(z. B. nach „Konfigurieren“) bleiben die Hinweise deshalb stehen; entfernt werden sie, wenn die Ursache weg ist oder die
Integration deaktiviert bzw. gelöscht wird.
"""

from __future__ import annotations

from datetime import timedelta
import logging

from homeassistant.config_entries import SIGNAL_CONFIG_ENTRY_CHANGED, ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.event import async_call_later, async_track_time_interval
from homeassistant.helpers.start import async_at_started

from . import pruefung
from .const import BYD_DOMAIN, DOMAIN

_LOGGER = logging.getLogger(__name__)

START_S = 120  # erste Prüfung nach dem Start von Home Assistant
NEU_GELADEN_S = 20  # … bzw. wenn nur diese Integration neu geladen wurde
BESTAETIGEN_S = 60  # ein neuer Befund muss nach dieser Zeit noch gelten
ENTPRELLEN_S = 10  # nach einer Änderung im Entitäts-Register oder am Eintrag von byd_hvs
TAKT_MIN = 15  # sonst so oft


class Hinweise:
    """Hält die Hinweise unter „Reparaturen“ auf dem Stand der Prüfung."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.befund: pruefung.Befund | None = None  # letzter Stand (für die Diagnose)
        self.aktiv: set[str] = set()  # gemeldete Hinweise
        self._gesehen: set[str] = set()  # Befund der vorigen Prüfung (noch nicht gemeldet)
        self._unsubs: list[CALLBACK_TYPE] = []
        self._timer: CALLBACK_TYPE | None = None
        self._faellig = 0.0
        self._nicht_vor = 0.0  # vor diesem Zeitpunkt wird nicht geprüft (Frist nach dem Start)

    @callback
    def async_start(self) -> None:
        # Hinweise, die schon stehen (die Integration wurde nur neu geladen), gelten weiter
        register = ir.async_get(self.hass)
        self.aktiv = {k for k in pruefung.HINWEISE if (i := register.async_get_issue(DOMAIN, k)) is not None and i.active}
        erste = NEU_GELADEN_S if self.hass.is_running else START_S

        @callback
        def _gestartet(_hass: HomeAssistant) -> None:  # @callback: sonst liefe es in einem Arbeits-Thread
            self._los(erste)

        self._unsubs.append(async_at_started(self.hass, _gestartet))

    @callback
    def _los(self, erste: int) -> None:
        self._nicht_vor = self.hass.loop.time() + erste
        self._spaeter(0)
        self._unsubs.append(self.hass.bus.async_listen(er.EVENT_ENTITY_REGISTRY_UPDATED, self._register_geaendert))
        self._unsubs.append(async_dispatcher_connect(self.hass, SIGNAL_CONFIG_ENTRY_CHANGED, self._eintrag_geaendert))
        self._unsubs.append(async_track_time_interval(self.hass, self._pruefen, timedelta(minutes=TAKT_MIN)))

    @callback
    def _register_geaendert(self, _event) -> None:
        self._spaeter(ENTPRELLEN_S)

    @callback
    def _eintrag_geaendert(self, _art, entry: ConfigEntry) -> None:
        """byd_hvs wurde eingerichtet, geändert, neu geladen oder entfernt (das Register ändert sich dabei nicht immer) –
        oder die eigenen Einstellungen wurden gespeichert (Adresse des Akkus eingetragen)."""
        if entry.domain in (BYD_DOMAIN, DOMAIN):
            self._spaeter(ENTPRELLEN_S)

    @callback
    def _spaeter(self, sekunden: int) -> None:
        """Prüfung in so vielen Sekunden – nie vor der ersten Frist; eine schon früher angesetzte bleibt stehen."""
        jetzt = self.hass.loop.time()
        faellig = max(jetzt + sekunden, self._nicht_vor)
        if self._timer and self._faellig <= faellig:
            return
        if self._timer:
            self._timer()
        self._faellig = faellig
        self._timer = async_call_later(self.hass, faellig - jetzt, self._pruefen)

    @callback
    def _pruefen(self, _now=None) -> None:
        if self._timer:
            self._timer()
            self._timer = None
        self.befund = b = pruefung.pruefen(self.hass)
        soll = pruefung.hinweise(b)
        for key in pruefung.HINWEISE:
            if key in soll and (key in self.aktiv or key in self._gesehen):
                ir.async_create_issue(
                    self.hass, DOMAIN, key, is_fixable=False, severity=ir.IssueSeverity.WARNING, translation_key=key,
                    translation_placeholders={"sensoren": ", ".join(b.balancing_aus),
                                              "kennzahlen": ", ".join(b.kennzahlen_verwaist),
                                              # ab 0.11.0: je Sensor ein Link, der die Entitäten gefiltert öffnet (P18)
                                              "kennzahlen_links": ", ".join(f"[{e}](/config/entities?search={e})" for e in b.kennzahlen_verwaist),
                                              # ab 1.0.1: deaktivierte Kopf-Sensoren von byd_hvs, je einer mit Link
                                              "kopf_links": ", ".join(f"[{e}](/config/entities?search={e})" for e in b.kopf_aus),
                                              **pruefung.links(self.hass)})
                if key not in self.aktiv:
                    _LOGGER.info("Hinweis unter Reparaturen: %s", key)
                self.aktiv.add(key)
            elif key not in soll and key in self.aktiv:
                ir.async_delete_issue(self.hass, DOMAIN, key)
                self.aktiv.discard(key)
                _LOGGER.info("Hinweis erledigt: %s", key)
        self._gesehen = soll
        if soll - self.aktiv:  # neuer Befund: gilt er gleich noch, wird er gemeldet
            self._spaeter(BESTAETIGEN_S)

    @callback
    def async_stop(self, entfernen: bool = False) -> None:
        """Entladen: Takt beenden. Die Hinweise bleiben beim bloßen Neuladen stehen (sonst ginge „Ignorieren“ verloren);
        ``entfernen``: die Integration wird deaktiviert – dann meldet sie nichts mehr."""
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        if self._timer:
            self._timer()
            self._timer = None
        if entfernen:
            alle_entfernen(self.hass)
        self.aktiv.clear()
        self._gesehen = set()


@callback
def alle_entfernen(hass: HomeAssistant) -> None:
    """Alle Hinweise der Integration entfernen (deaktiviert oder gelöscht)."""
    for key in pruefung.HINWEISE:
        ir.async_delete_issue(hass, DOMAIN, key)
