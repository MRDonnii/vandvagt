"""Config flow and options flow for Vandvagt."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers import selector

from .const import (
    CONF_APPLIANCE_POWER_ENTITIES,
    CONF_AWAY_DELAY_MIN,
    CONF_AWAY_MAX_LITERS,
    CONF_ESCALATION_MINUTES,
    CONF_FLOW_SENSOR_ENTITY,
    CONF_LEAK_SENSORS,
    CONF_MAX_CONTINUOUS_FLOW_MIN,
    CONF_MAX_DAILY_LITERS,
    CONF_MAX_LITERS_PER_HOUR,
    CONF_MAX_NIGHT_LITERS,
    CONF_MIN_NIGHT_PAUSE_MIN,
    CONF_NIGHT_END,
    CONF_NIGHT_START,
    CONF_NOTIFY_SERVICES,
    CONF_PAUSE_DURATION_MIN,
    CONF_PERSISTENT_NOTIFICATION,
    CONF_PRESENCE_ENTITY,
    CONF_SHUTOFF_VALVE_ENTITY,
    CONF_WATER_METER_ENTITY,
    DEFAULT_AWAY_DELAY_MIN,
    DEFAULT_AWAY_MAX_LITERS,
    DEFAULT_ESCALATION_MINUTES,
    DEFAULT_MAX_CONTINUOUS_FLOW_MIN,
    DEFAULT_MAX_DAILY_LITERS,
    DEFAULT_MAX_LITERS_PER_HOUR,
    DEFAULT_MAX_NIGHT_LITERS,
    DEFAULT_MIN_NIGHT_PAUSE_MIN,
    DEFAULT_NIGHT_END,
    DEFAULT_NIGHT_START,
    DEFAULT_PAUSE_DURATION_MIN,
    DEFAULT_PERSISTENT_NOTIFICATION,
    DOMAIN,
    NAME,
)
from .monitor import parse_hhmm


def _normalize_hhmm(value: str) -> str:
    h, m = parse_hhmm(value)
    return f"{h:02d}:{m:02d}"


def _sensors_schema(defaults: dict[str, Any]) -> vol.Schema:
    return vol.Schema(
        {
            vol.Optional(
                CONF_WATER_METER_ENTITY,
                description={"suggested_value": defaults.get(CONF_WATER_METER_ENTITY)},
            ): selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor")),
            vol.Optional(
                CONF_FLOW_SENSOR_ENTITY,
                description={"suggested_value": defaults.get(CONF_FLOW_SENSOR_ENTITY)},
            ): selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor")),
            vol.Optional(
                CONF_LEAK_SENSORS,
                default=defaults.get(CONF_LEAK_SENSORS, []),
            ): selector.EntitySelector(
                selector.EntitySelectorConfig(domain="binary_sensor", multiple=True)
            ),
            vol.Optional(
                CONF_SHUTOFF_VALVE_ENTITY,
                description={"suggested_value": defaults.get(CONF_SHUTOFF_VALVE_ENTITY)},
            ): selector.EntitySelector(selector.EntitySelectorConfig(domain=["valve", "switch"])),
            vol.Optional(
                CONF_PRESENCE_ENTITY,
                description={"suggested_value": defaults.get(CONF_PRESENCE_ENTITY)},
            ): selector.EntitySelector(
                selector.EntitySelectorConfig(domain=["zone", "binary_sensor", "input_boolean"])
            ),
            vol.Optional(
                CONF_APPLIANCE_POWER_ENTITIES,
                default=defaults.get(CONF_APPLIANCE_POWER_ENTITIES, []),
            ): selector.EntitySelector(
                selector.EntitySelectorConfig(domain="sensor", multiple=True)
            ),
        }
    )


def _thresholds_schema(defaults: dict[str, Any]) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(
                CONF_NIGHT_START,
                default=defaults.get(CONF_NIGHT_START, DEFAULT_NIGHT_START),
            ): selector.TimeSelector(),
            vol.Required(
                CONF_NIGHT_END,
                default=defaults.get(CONF_NIGHT_END, DEFAULT_NIGHT_END),
            ): selector.TimeSelector(),
            vol.Required(
                CONF_MAX_LITERS_PER_HOUR,
                default=defaults.get(CONF_MAX_LITERS_PER_HOUR, DEFAULT_MAX_LITERS_PER_HOUR),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=0, max=5000, step=5, unit_of_measurement="L/h", mode=selector.NumberSelectorMode.BOX
                )
            ),
            vol.Required(
                CONF_MAX_CONTINUOUS_FLOW_MIN,
                default=defaults.get(CONF_MAX_CONTINUOUS_FLOW_MIN, DEFAULT_MAX_CONTINUOUS_FLOW_MIN),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=0, max=720, step=5, unit_of_measurement="min", mode=selector.NumberSelectorMode.BOX
                )
            ),
            vol.Required(
                CONF_MAX_NIGHT_LITERS,
                default=defaults.get(CONF_MAX_NIGHT_LITERS, DEFAULT_MAX_NIGHT_LITERS),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=0, max=2000, step=5, unit_of_measurement="L", mode=selector.NumberSelectorMode.BOX
                )
            ),
            vol.Required(
                CONF_MIN_NIGHT_PAUSE_MIN,
                default=defaults.get(CONF_MIN_NIGHT_PAUSE_MIN, DEFAULT_MIN_NIGHT_PAUSE_MIN),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=0, max=360, step=5, unit_of_measurement="min", mode=selector.NumberSelectorMode.BOX
                )
            ),
            vol.Required(
                CONF_MAX_DAILY_LITERS,
                default=defaults.get(CONF_MAX_DAILY_LITERS, DEFAULT_MAX_DAILY_LITERS),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=0, max=20000, step=50, unit_of_measurement="L", mode=selector.NumberSelectorMode.BOX
                )
            ),
            vol.Required(
                CONF_AWAY_MAX_LITERS,
                default=defaults.get(CONF_AWAY_MAX_LITERS, DEFAULT_AWAY_MAX_LITERS),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=0, max=500, step=1, unit_of_measurement="L", mode=selector.NumberSelectorMode.BOX
                )
            ),
            vol.Required(
                CONF_AWAY_DELAY_MIN,
                default=defaults.get(CONF_AWAY_DELAY_MIN, DEFAULT_AWAY_DELAY_MIN),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=0, max=240, step=5, unit_of_measurement="min", mode=selector.NumberSelectorMode.BOX
                )
            ),
        }
    )


def _notifications_schema(defaults: dict[str, Any]) -> vol.Schema:
    return vol.Schema(
        {
            vol.Optional(
                CONF_NOTIFY_SERVICES,
                default=defaults.get(CONF_NOTIFY_SERVICES, ""),
            ): selector.TextSelector(selector.TextSelectorConfig(type=selector.TextSelectorType.TEXT)),
            vol.Required(
                CONF_PERSISTENT_NOTIFICATION,
                default=defaults.get(CONF_PERSISTENT_NOTIFICATION, DEFAULT_PERSISTENT_NOTIFICATION),
            ): selector.BooleanSelector(),
            vol.Required(
                CONF_ESCALATION_MINUTES,
                default=defaults.get(CONF_ESCALATION_MINUTES, DEFAULT_ESCALATION_MINUTES),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=0, max=240, step=5, unit_of_measurement="min", mode=selector.NumberSelectorMode.BOX
                )
            ),
            vol.Required(
                CONF_PAUSE_DURATION_MIN,
                default=defaults.get(CONF_PAUSE_DURATION_MIN, DEFAULT_PAUSE_DURATION_MIN),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=5, max=1440, step=5, unit_of_measurement="min", mode=selector.NumberSelectorMode.BOX
                )
            ),
        }
    )


def _validate_sensors(user_input: dict[str, Any]) -> dict[str, str]:
    errors: dict[str, str] = {}
    has_meter = bool(user_input.get(CONF_WATER_METER_ENTITY))
    has_flow = bool(user_input.get(CONF_FLOW_SENSOR_ENTITY))
    has_leaks = bool(user_input.get(CONF_LEAK_SENSORS))
    if not (has_meter or has_flow or has_leaks):
        errors["base"] = "no_source_selected"
    return errors


def _validate_thresholds(user_input: dict[str, Any]) -> tuple[dict[str, str], dict[str, Any]]:
    errors: dict[str, str] = {}
    cleaned = dict(user_input)
    for key in (CONF_NIGHT_START, CONF_NIGHT_END):
        try:
            cleaned[key] = _normalize_hhmm(str(user_input[key]))
        except ValueError:
            errors[key] = "invalid_time"
    if not errors and cleaned[CONF_NIGHT_START] == cleaned[CONF_NIGHT_END]:
        errors[CONF_NIGHT_END] = "same_night_times"
    return errors, cleaned


class VandvagtConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Vandvagt."""

    VERSION = 1

    def __init__(self) -> None:
        self._data: dict[str, Any] = {}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """Step 1: Select water meter, flow sensor, leak sensors, and optional valve."""
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")

        errors: dict[str, str] = {}
        if user_input is not None:
            errors = _validate_sensors(user_input)
            if not errors:
                self._data.update(user_input)
                return await self.async_step_thresholds()

        return self.async_show_form(
            step_id="user",
            data_schema=_sensors_schema(user_input or self._data),
            errors=errors,
        )

    async def async_step_thresholds(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """Step 2: Configure night window and flow/usage thresholds."""
        errors: dict[str, str] = {}
        if user_input is not None:
            errors, cleaned = _validate_thresholds(user_input)
            if not errors:
                self._data.update(cleaned)
                return await self.async_step_notifications()

        return self.async_show_form(
            step_id="thresholds",
            data_schema=_thresholds_schema(user_input or self._data),
            errors=errors,
        )

    async def async_step_notifications(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """Step 3: Configure notifications, escalation, and default pause duration."""
        if user_input is not None:
            self._data.update(user_input)
            return self.async_create_entry(title=NAME, data={}, options=self._data)

        return self.async_show_form(
            step_id="notifications",
            data_schema=_notifications_schema(self._data),
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: config_entries.ConfigEntry) -> VandvagtOptionsFlow:
        return VandvagtOptionsFlow()


class VandvagtOptionsFlow(config_entries.OptionsFlow):
    """Handle options flow for Vandvagt."""

    def _current(self) -> dict[str, Any]:
        return {**self.config_entry.data, **self.config_entry.options}

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """Show options menu."""
        return self.async_show_menu(
            step_id="init",
            menu_options=["sensors", "thresholds", "notifications"],
        )

    async def async_step_sensors(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """Update sensors, valve, presence, and appliances."""
        current = self._current()
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = _validate_sensors(user_input)
            if not errors:
                updated = {**current}
                for key in (
                    CONF_WATER_METER_ENTITY,
                    CONF_FLOW_SENSOR_ENTITY,
                    CONF_SHUTOFF_VALVE_ENTITY,
                    CONF_PRESENCE_ENTITY,
                ):
                    if user_input.get(key):
                        updated[key] = user_input[key]
                    else:
                        updated.pop(key, None)
                updated[CONF_LEAK_SENSORS] = user_input.get(CONF_LEAK_SENSORS, [])
                updated[CONF_APPLIANCE_POWER_ENTITIES] = user_input.get(CONF_APPLIANCE_POWER_ENTITIES, [])
                return self.async_create_entry(title="", data=updated)

        return self.async_show_form(
            step_id="sensors",
            data_schema=_sensors_schema(user_input or current),
            errors=errors,
        )

    async def async_step_thresholds(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """Update night window and flow/usage thresholds."""
        current = self._current()
        errors: dict[str, str] = {}
        if user_input is not None:
            errors, cleaned = _validate_thresholds(user_input)
            if not errors:
                return self.async_create_entry(title="", data={**current, **cleaned})

        return self.async_show_form(
            step_id="thresholds",
            data_schema=_thresholds_schema(user_input or current),
            errors=errors,
        )

    async def async_step_notifications(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """Update notifications, escalation, and default pause duration."""
        current = self._current()
        if user_input is not None:
            return self.async_create_entry(title="", data={**current, **user_input})

        return self.async_show_form(
            step_id="notifications",
            data_schema=_notifications_schema(current),
        )
