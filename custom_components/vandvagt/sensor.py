"""Sensor platform for Vandvagt."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfTime, UnitOfVolume
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import STATUS_OPTIONS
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
            VandvagtStatusSensor(coordinator),
            VandvagtContinuousFlowSensor(coordinator),
            VandvagtNightUsageSensor(coordinator),
            VandvagtEstimatedLeakRateSensor(coordinator),
        ]
    )


class VandvagtStatusSensor(VandvagtEntity, SensorEntity):
    """Overall Vandvagt status and human-readable reason."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = STATUS_OPTIONS
    _attr_icon = "mdi:water-check"

    def __init__(self, coordinator: VandvagtCoordinator) -> None:
        super().__init__(coordinator, "status", "sensor")

    @property
    def native_value(self) -> str:
        return self.coordinator.result.status

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        res = self.coordinator.result
        return {
            "reason": res.reason,
            "active_alerts": res.active_alerts,
            "critical_alerts": res.critical_alerts,
            "triggered_leak_sensors": res.triggered_leak_sensors,
            "paused": res.paused,
            "pause_until": res.pause_until.isoformat() if res.pause_until else None,
            "pause_reason": res.pause_reason,
            "escalation_level": self.coordinator.escalation_level,
            "valve_auto_closed": self.coordinator.monitor.valve_auto_closed,
        }


class VandvagtContinuousFlowSensor(VandvagtEntity, SensorEntity):
    """Duration in minutes of continuous water flow."""

    _attr_device_class = SensorDeviceClass.DURATION
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES
    _attr_icon = "mdi:timer-outline"

    def __init__(self, coordinator: VandvagtCoordinator) -> None:
        super().__init__(coordinator, "continuous_flow", "sensor")

    @property
    def native_value(self) -> float:
        return self.coordinator.result.continuous_flow_min


class VandvagtNightUsageSensor(VandvagtEntity, SensorEntity):
    """Total water usage in liters during the configured night window."""

    _attr_device_class = SensorDeviceClass.WATER
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfVolume.LITERS
    _attr_icon = "mdi:weather-night"

    def __init__(self, coordinator: VandvagtCoordinator) -> None:
        super().__init__(coordinator, "night_usage", "sensor")

    @property
    def native_value(self) -> float:
        return self.coordinator.result.night_usage_l

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        res = self.coordinator.result
        return {
            "longest_pause_min": res.night_longest_pause_min,
            "consumption_samples": res.night_consumption_samples,
            "night_window": res.night_window_label,
            "drip_suspected": res.drip_suspected,
        }


class VandvagtEstimatedLeakRateSensor(VandvagtEntity, SensorEntity):
    """Estimated flow / leak rate in L/h."""

    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = "L/h"
    _attr_icon = "mdi:water-pump"

    def __init__(self, coordinator: VandvagtCoordinator) -> None:
        super().__init__(coordinator, "estimated_leak_rate", "sensor")

    @property
    def native_value(self) -> float:
        return self.coordinator.result.estimated_leak_rate_lph

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        res = self.coordinator.result
        return {
            "source": res.rate_source,
            "liters_last_hour": res.liters_last_hour,
            "hour_longest_pause_min": res.hour_longest_pause_min,
            "daily_liters": res.daily_liters,
            "away_liters": res.away_liters,
            "filtered_total_l": res.filtered_total_l,
        }
