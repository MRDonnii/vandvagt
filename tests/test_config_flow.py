"""Config flow and options flow tests for Vandvagt."""

import voluptuous_serialize
from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import config_validation as cv

from custom_components.vandvagt.const import (
    CONF_FLOW_SENSOR_ENTITY,
    CONF_LEAK_SENSORS,
    CONF_MAX_CONTINUOUS_FLOW_MIN,
    CONF_MAX_LITERS_PER_HOUR,
    CONF_NIGHT_END,
    CONF_NIGHT_START,
    CONF_NOTIFY_SERVICES,
    CONF_SHUTOFF_VALVE_ENTITY,
    CONF_WATER_METER_ENTITY,
    DOMAIN,
)


def _assert_serializable(flow_result):
    voluptuous_serialize.convert(flow_result["data_schema"], custom_serializer=cv.custom_serializer)


async def test_full_config_flow_and_single_instance(hass):
    hass.states.async_set("sensor.water_meter_total", "125.4", {"unit_of_measurement": "m³"})
    hass.states.async_set("binary_sensor.utility_water_leak", "off")
    hass.states.async_set("valve.main_water", "open")

    # Step 1: sensors
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    _assert_serializable(result)

    # Validation error when nothing is selected
    bad = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert bad["errors"] == {"base": "no_source_selected"}

    # Valid step 1 -> step 2 (thresholds)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_WATER_METER_ENTITY: "sensor.water_meter_total",
            CONF_LEAK_SENSORS: ["binary_sensor.utility_water_leak"],
            CONF_SHUTOFF_VALVE_ENTITY: "valve.main_water",
        },
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "thresholds"
    _assert_serializable(result)

    # Validation error when night_start == night_end
    bad_time = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_NIGHT_START: "02:00:00", CONF_NIGHT_END: "02:00:00"},
    )
    assert bad_time["errors"] == {CONF_NIGHT_END: "same_night_times"}

    # Valid step 2 -> step 3 (notifications)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NIGHT_START: "23:30:00",
            CONF_NIGHT_END: "06:00:00",
            CONF_MAX_LITERS_PER_HOUR: 120,
            CONF_MAX_CONTINUOUS_FLOW_MIN: 45,
        },
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "notifications"
    _assert_serializable(result)

    # Complete step 3
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_NOTIFY_SERVICES: "notify.mobile_app_phone"},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["options"][CONF_NIGHT_START] == "23:30"
    assert result["options"][CONF_NIGHT_END] == "06:00"
    assert result["options"][CONF_MAX_LITERS_PER_HOUR] == 120
    assert result["options"][CONF_NOTIFY_SERVICES] == "notify.mobile_app_phone"
    await hass.async_block_till_done()

    # Single instance enforcement
    again = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert again["type"] is FlowResultType.ABORT
    assert again["reason"] == "single_instance_allowed"


async def test_options_flow_all_sections(hass):
    hass.states.async_set("sensor.water_meter_total", "50.0", {"unit_of_measurement": "m³"})
    hass.states.async_set("sensor.water_flow", "0.0", {"unit_of_measurement": "L/min"})

    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    flow = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {CONF_WATER_METER_ENTITY: "sensor.water_meter_total"}
    )
    flow = await hass.config_entries.flow.async_configure(flow["flow_id"], {})
    flow = await hass.config_entries.flow.async_configure(flow["flow_id"], {})
    await hass.async_block_till_done()

    entry = hass.config_entries.async_entries(DOMAIN)[0]

    # Open options menu -> sensors
    opt = await hass.config_entries.options.async_init(entry.entry_id)
    assert opt["type"] is FlowResultType.MENU
    opt = await hass.config_entries.options.async_configure(opt["flow_id"], {"next_step_id": "sensors"})
    assert opt["step_id"] == "sensors"
    _assert_serializable(opt)
    opt = await hass.config_entries.options.async_configure(
        opt["flow_id"],
        {
            CONF_WATER_METER_ENTITY: "sensor.water_meter_total",
            CONF_FLOW_SENSOR_ENTITY: "sensor.water_flow",
        },
    )
    assert opt["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.options[CONF_FLOW_SENSOR_ENTITY] == "sensor.water_flow"

    # Options menu -> thresholds
    opt = await hass.config_entries.options.async_init(entry.entry_id)
    opt = await hass.config_entries.options.async_configure(opt["flow_id"], {"next_step_id": "thresholds"})
    _assert_serializable(opt)
    opt = await hass.config_entries.options.async_configure(
        opt["flow_id"],
        {CONF_MAX_LITERS_PER_HOUR: 150, CONF_NIGHT_START: "00:00", CONF_NIGHT_END: "05:30"},
    )
    assert opt["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.options[CONF_MAX_LITERS_PER_HOUR] == 150
    assert entry.options[CONF_NIGHT_END] == "05:30"

    # Options menu -> notifications
    opt = await hass.config_entries.options.async_init(entry.entry_id)
    opt = await hass.config_entries.options.async_configure(opt["flow_id"], {"next_step_id": "notifications"})
    _assert_serializable(opt)
    opt = await hass.config_entries.options.async_configure(
        opt["flow_id"],
        {CONF_NOTIFY_SERVICES: "notify.example_service"},
    )
    assert opt["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.options[CONF_NOTIFY_SERVICES] == "notify.example_service"
