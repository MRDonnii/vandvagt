"""Binary sensor platform for Vandvagt."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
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
            VandvagtLeakBinarySensor(coordinator),
            VandvagtAbnormalFlowBinarySensor(coordinator),
            VandvagtNightUsageBinarySensor(coordinator),
        ]
    )


class VandvagtLeakBinarySensor(VandvagtEntity, BinarySensorEntity):
    """Indicates an active water leak (leak sensor or critical major leak)."""

    _attr_device_class = BinarySensorDeviceClass.MOISTURE
    _attr_icon = "mdi:pipe-leak"

    def __init__(self, coordinator: VandvagtCoordinator) -> None:
        super().__init__(coordinator, "leak", "binary_sensor")

    @property
    def is_on(self) -> bool:
        return self.coordinator.result.leak_detected

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        res = self.coordinator.result
        return {
            "critical_alerts": res.critical_alerts,
            "triggered_leak_sensors": res.triggered_leak_sensors,
            "liters_last_hour": res.liters_last_hour,
            "valve_auto_closed": self.coordinator.monitor.valve_auto_closed,
        }


class VandvagtAbnormalFlowBinarySensor(VandvagtEntity, BinarySensorEntity):
    """Indicates abnormal continuous flow, hourly/daily limit breach, or away usage."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_icon = "mdi:water-alert"

    def __init__(self, coordinator: VandvagtCoordinator) -> None:
        super().__init__(coordinator, "abnormal_flow", "binary_sensor")

    @property
    def is_on(self) -> bool:
        return self.coordinator.result.abnormal_flow

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        res = self.coordinator.result
        return {
            "continuous_flow_min": res.continuous_flow_min,
            "liters_last_hour": res.liters_last_hour,
            "daily_liters": res.daily_liters,
            "away_liters": res.away_liters,
            "appliance_active": res.appliance_active,
            "active_alerts": res.active_alerts,
        }


class VandvagtNightUsageBinarySensor(VandvagtEntity, BinarySensorEntity):
    """Indicates abnormal night water usage or suspected drip/running toilet."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_icon = "mdi:water-sync"

    def __init__(self, coordinator: VandvagtCoordinator) -> None:
        super().__init__(coordinator, "night_usage", "binary_sensor")

    @property
    def is_on(self) -> bool:
        return self.coordinator.result.night_usage_alert

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        res = self.coordinator.result
        return {
            "night_usage_l": res.night_usage_l,
            "longest_pause_min": res.night_longest_pause_min,
            "consumption_samples": res.night_consumption_samples,
            "drip_suspected": res.drip_suspected,
            "night_window": res.night_window_label,
        }
