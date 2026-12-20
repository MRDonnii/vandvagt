"""Switch platform for Vandvagt."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import VandvagtCoordinator
from .entity import VandvagtEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: VandvagtCoordinator = entry.runtime_data
    async_add_entities(
        [
            VandvagtAutoShutoffSwitch(coordinator),
            VandvagtPauseSwitch(coordinator),
        ]
    )


class VandvagtAutoShutoffSwitch(VandvagtEntity, SwitchEntity):
    """Switch to enable/disable automatic shutoff of the main water valve."""

    _attr_icon = "mdi:valve-closed"

    def __init__(self, coordinator: VandvagtCoordinator) -> None:
        super().__init__(coordinator, "auto_shutoff", "switch")

    @property
    def is_on(self) -> bool:
        return self.coordinator.auto_shutoff_enabled

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            "shutoff_valve_entity": self.coordinator.shutoff_valve_entity,
            "valve_auto_closed": self.coordinator.monitor.valve_auto_closed,
        }

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_auto_shutoff(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_auto_shutoff(False)


class VandvagtPauseSwitch(VandvagtEntity, SwitchEntity):
    """Switch for temporary pause / garden watering / pool fill mode."""

    _attr_icon = "mdi:watering-can"

    def __init__(self, coordinator: VandvagtCoordinator) -> None:
        super().__init__(coordinator, "pause", "switch")

    @property
    def is_on(self) -> bool:
        return self.coordinator.result.paused

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        res = self.coordinator.result
        return {
            "pause_until": res.pause_until.isoformat() if res.pause_until else None,
            "pause_reason": res.pause_reason,
            "default_duration_min": self.coordinator.default_pause_duration_min,
        }

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.async_pause()

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_resume()
