"""Vandvagt: Water leak monitoring, abnormal flow detection, and optional valve shutoff."""

from __future__ import annotations

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import config_validation as cv

from .const import (
    ATTR_DURATION_MINUTES,
    ATTR_REASON,
    DOMAIN,
    SERVICE_CLOSE_VALVE,
    SERVICE_PAUSE,
    SERVICE_RESET_ALARM,
    SERVICE_RESUME,
)
from .coordinator import VandvagtCoordinator

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.SENSOR,
    Platform.SWITCH,
]

type VandvagtConfigEntry = ConfigEntry[VandvagtCoordinator]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


def _coordinators(hass: HomeAssistant) -> list[VandvagtCoordinator]:
    entries = (
        hass.config_entries.async_loaded_entries(DOMAIN)
        if hasattr(hass.config_entries, "async_loaded_entries")
        else hass.config_entries.async_entries(DOMAIN)
    )
    return [entry.runtime_data for entry in entries if getattr(entry, "runtime_data", None)]


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Register domain-level services for Vandvagt."""

    async def _handle_reset_alarm(call: ServiceCall) -> None:
        for coordinator in _coordinators(hass):
            await coordinator.async_reset_alarm()

    async def _handle_pause(call: ServiceCall) -> None:
        duration = call.data.get(ATTR_DURATION_MINUTES)
        reason = call.data.get(ATTR_REASON)
        for coordinator in _coordinators(hass):
            await coordinator.async_pause(duration_minutes=duration, reason=reason)

    async def _handle_resume(call: ServiceCall) -> None:
        for coordinator in _coordinators(hass):
            await coordinator.async_resume()

    async def _handle_close_valve(call: ServiceCall) -> None:
        for coordinator in _coordinators(hass):
            await coordinator.async_close_valve(automatic=False)

    if not hass.services.has_service(DOMAIN, SERVICE_RESET_ALARM):
        hass.services.async_register(DOMAIN, SERVICE_RESET_ALARM, _handle_reset_alarm, schema=vol.Schema({}))

    if not hass.services.has_service(DOMAIN, SERVICE_PAUSE):
        hass.services.async_register(
            DOMAIN,
            SERVICE_PAUSE,
            _handle_pause,
            schema=vol.Schema(
                {
                    vol.Optional(ATTR_DURATION_MINUTES): vol.All(vol.Coerce(int), vol.Range(min=1, max=1440)),
                    vol.Optional(ATTR_REASON): cv.string,
                }
            ),
        )

    if not hass.services.has_service(DOMAIN, SERVICE_RESUME):
        hass.services.async_register(DOMAIN, SERVICE_RESUME, _handle_resume, schema=vol.Schema({}))

    if not hass.services.has_service(DOMAIN, SERVICE_CLOSE_VALVE):
        hass.services.async_register(DOMAIN, SERVICE_CLOSE_VALVE, _handle_close_valve, schema=vol.Schema({}))

    return True


async def async_setup_entry(hass: HomeAssistant, entry: VandvagtConfigEntry) -> bool:
    """Set up Vandvagt from a config entry."""
    coordinator = VandvagtCoordinator(hass, entry)
    entry.runtime_data = coordinator
    await coordinator.async_start()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload_entry))
    return True


async def _async_reload_entry(hass: HomeAssistant, entry: VandvagtConfigEntry) -> None:
    """Reload entry when options change."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: VandvagtConfigEntry) -> bool:
    """Unload a Vandvagt config entry."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded and entry.runtime_data is not None:
        await entry.runtime_data.async_stop()
    return unloaded
