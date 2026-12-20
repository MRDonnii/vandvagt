"""Button platform for Vandvagt."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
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
    async_add_entities([VandvagtResetAlarmButton(coordinator)])


class VandvagtResetAlarmButton(VandvagtEntity, ButtonEntity):
    """Button to reset active alarms and clear notifications."""

    _attr_icon = "mdi:bell-check"

    def __init__(self, coordinator: VandvagtCoordinator) -> None:
        super().__init__(coordinator, "reset_alarm", "button")

    async def async_press(self) -> None:
        await self.coordinator.async_reset_alarm()
