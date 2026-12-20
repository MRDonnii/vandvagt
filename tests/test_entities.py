"""Entity and service integration tests for Vandvagt."""

from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.vandvagt.const import (
    ATTR_DURATION_MINUTES,
    ATTR_REASON,
    CONF_FLOW_SENSOR_ENTITY,
    CONF_LEAK_SENSORS,
    CONF_WATER_METER_ENTITY,
    DOMAIN,
    SERVICE_PAUSE,
    SERVICE_RESET_ALARM,
    SERVICE_RESUME,
    STATUS_LEAK,
    STATUS_OK,
    STATUS_PAUSED,
)


async def _setup_entry(hass, options=None):
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Vandvagt",
        data={},
        options=options
        or {
            CONF_WATER_METER_ENTITY: "sensor.water_meter_total",
            CONF_FLOW_SENSOR_ENTITY: "sensor.water_flow",
            CONF_LEAK_SENSORS: ["binary_sensor.utility_water_leak"],
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_all_entities_created_and_updated(hass):
    hass.states.async_set("sensor.water_meter_total", "10.0", {"unit_of_measurement": "m³"})
    hass.states.async_set("sensor.water_flow", "2.0", {"unit_of_measurement": "L/min"})
    hass.states.async_set(
        "binary_sensor.utility_water_leak", "off", {"friendly_name": "Bryggers lækage"}
    )

    entry = await _setup_entry(hass)

    # All 10 entities exist
    expected_entities = [
        "binary_sensor.vandvagt_leak",
        "binary_sensor.vandvagt_abnormal_flow",
        "binary_sensor.vandvagt_night_usage",
        "sensor.vandvagt_status",
        "sensor.vandvagt_continuous_flow",
        "sensor.vandvagt_night_usage",
        "sensor.vandvagt_estimated_leak_rate",
        "switch.vandvagt_auto_shutoff",
        "switch.vandvagt_pause",
        "button.vandvagt_reset_alarm",
    ]
    for entity_id in expected_entities:
        assert hass.states.get(entity_id) is not None, f"Missing entity {entity_id}"

    assert hass.states.get("sensor.vandvagt_status").state == STATUS_OK
    assert hass.states.get("binary_sensor.vandvagt_leak").state == "off"
    assert float(hass.states.get("sensor.vandvagt_estimated_leak_rate").state) == 120.0

    # Trigger leak sensor
    hass.states.async_set(
        "binary_sensor.utility_water_leak", "on", {"friendly_name": "Bryggers lækage"}
    )
    await hass.async_block_till_done()

    assert hass.states.get("binary_sensor.vandvagt_leak").state == "on"
    assert hass.states.get("sensor.vandvagt_status").state == STATUS_LEAK
    assert "Bryggers lækage" in hass.states.get("sensor.vandvagt_status").attributes["triggered_leak_sensors"]

    # Clear leak sensor -> back to OK
    hass.states.async_set(
        "binary_sensor.utility_water_leak", "off", {"friendly_name": "Bryggers lækage"}
    )
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.vandvagt_leak").state == "off"
    assert hass.states.get("sensor.vandvagt_status").state == STATUS_OK

    # Unload cleanly
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


async def test_pause_switch_and_services_and_reset_button(hass):
    hass.states.async_set("sensor.water_meter_total", "25.0", {"unit_of_measurement": "m³"})
    hass.states.async_set("binary_sensor.utility_water_leak", "off")

    await _setup_entry(hass)

    # Turn on pause via switch
    await hass.services.async_call("switch", "turn_on", {"entity_id": "switch.vandvagt_pause"}, blocking=True)
    await hass.async_block_till_done()
    assert hass.states.get("switch.vandvagt_pause").state == "on"
    assert hass.states.get("sensor.vandvagt_status").state == STATUS_PAUSED

    # Turn off pause via resume service
    await hass.services.async_call(DOMAIN, SERVICE_RESUME, {}, blocking=True)
    await hass.async_block_till_done()
    assert hass.states.get("switch.vandvagt_pause").state == "off"
    assert hass.states.get("sensor.vandvagt_status").state == STATUS_OK

    # Pause with custom duration and reason via service
    await hass.services.async_call(
        DOMAIN,
        SERVICE_PAUSE,
        {ATTR_DURATION_MINUTES: 90, ATTR_REASON: "Pool-opfyldning"},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert hass.states.get("switch.vandvagt_pause").state == "on"
    assert hass.states.get("switch.vandvagt_pause").attributes["pause_reason"] == "Pool-opfyldning"

    # Reset button and service both execute cleanly
    await hass.services.async_call(
        "button", "press", {"entity_id": "button.vandvagt_reset_alarm"}, blocking=True
    )
    await hass.services.async_call(DOMAIN, SERVICE_RESET_ALARM, {}, blocking=True)
    await hass.async_block_till_done()
