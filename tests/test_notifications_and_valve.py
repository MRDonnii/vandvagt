"""Tests for automatic valve shutoff and escalating notifications in Vandvagt."""

from datetime import timedelta

from pytest_homeassistant_custom_component.common import MockConfigEntry, async_mock_service

from custom_components.vandvagt.const import (
    CONF_ESCALATION_MINUTES,
    CONF_LEAK_SENSORS,
    CONF_NOTIFY_SERVICES,
    CONF_PERSISTENT_NOTIFICATION,
    CONF_SHUTOFF_VALVE_ENTITY,
    DOMAIN,
    SERVICE_CLOSE_VALVE,
    STATUS_VALVE_CLOSED,
)


async def test_auto_shutoff_valve_and_manual_close(hass):
    hass.states.async_set("binary_sensor.utility_water_leak", "off")
    hass.states.async_set("valve.main_water", "open")

    valve_calls = async_mock_service(hass, "valve", "close_valve")

    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Vandvagt",
        data={},
        options={
            CONF_LEAK_SENSORS: ["binary_sensor.utility_water_leak"],
            CONF_SHUTOFF_VALVE_ENTITY: "valve.main_water",
            CONF_PERSISTENT_NOTIFICATION: False,
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    # Auto shutoff is OFF by default -> leak does NOT close valve
    hass.states.async_set("binary_sensor.utility_water_leak", "on")
    await hass.async_block_till_done()
    assert len(valve_calls) == 0

    # Clear leak, enable auto shutoff, trigger leak -> valve closes automatically
    hass.states.async_set("binary_sensor.utility_water_leak", "off")
    await hass.async_block_till_done()
    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": "switch.vandvagt_auto_shutoff"}, blocking=True
    )
    await hass.async_block_till_done()

    hass.states.async_set("binary_sensor.utility_water_leak", "on")
    await hass.async_block_till_done()
    assert len(valve_calls) == 1
    assert valve_calls[0].data["entity_id"] == "valve.main_water"
    assert hass.states.get("sensor.vandvagt_status").state == STATUS_VALVE_CLOSED

    # Manual close service also works
    await hass.services.async_call(DOMAIN, SERVICE_CLOSE_VALVE, {}, blocking=True)
    await hass.async_block_till_done()
    assert len(valve_calls) == 2


async def test_auto_shutoff_switch_entity(hass):
    hass.states.async_set("binary_sensor.kitchen_leak", "off")
    hass.states.async_set("switch.main_water_relay", "on")

    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Vandvagt",
        data={},
        options={
            CONF_LEAK_SENSORS: ["binary_sensor.kitchen_leak"],
            CONF_SHUTOFF_VALVE_ENTITY: "switch.main_water_relay",
            CONF_PERSISTENT_NOTIFICATION: False,
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    switch_calls = async_mock_service(hass, "switch", "turn_off")

    await entry.runtime_data.async_set_auto_shutoff(True)
    hass.states.async_set("binary_sensor.kitchen_leak", "on")
    await hass.async_block_till_done()

    assert any(c.data.get("entity_id") == "switch.main_water_relay" for c in switch_calls)


async def test_escalating_notifications_and_clear(hass):
    from homeassistant.util import dt as dt_util

    hass.states.async_set("binary_sensor.utility_water_leak", "off")

    notify_calls = async_mock_service(hass, "notify", "test_phone")
    pn_create = async_mock_service(hass, "persistent_notification", "create")
    pn_dismiss = async_mock_service(hass, "persistent_notification", "dismiss")

    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Vandvagt",
        data={},
        options={
            CONF_LEAK_SENSORS: ["binary_sensor.utility_water_leak"],
            CONF_NOTIFY_SERVICES: "notify.test_phone",
            CONF_PERSISTENT_NOTIFICATION: True,
            CONF_ESCALATION_MINUTES: 15,
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    coord = entry.runtime_data
    t0 = dt_util.now()

    # Trigger leak -> initial notification (escalation 0)
    hass.states.async_set("binary_sensor.utility_water_leak", "on")
    await hass.async_block_till_done()

    assert len(notify_calls) == 1
    assert len(pn_create) == 1
    assert coord.escalation_level == 0
    assert notify_calls[0].data["data"]["push"]["interruption-level"] == "critical"

    # 10 min later -> no escalation yet
    await coord.async_evaluate(now=t0 + timedelta(minutes=10))
    await hass.async_block_till_done()
    assert len(notify_calls) == 1

    # 16 min later -> escalation 1
    await coord.async_evaluate(now=t0 + timedelta(minutes=16))
    await hass.async_block_till_done()
    assert len(notify_calls) == 2
    assert coord.escalation_level == 1
    assert "eskalering 1/3" in notify_calls[1].data["title"]

    # Leak clears -> dismiss persistent notification and clear push notification
    hass.states.async_set("binary_sensor.utility_water_leak", "off")
    await coord.async_evaluate(now=t0 + timedelta(minutes=20))
    await hass.async_block_till_done()

    assert coord.escalation_level == 0
    assert len(pn_dismiss) >= 1
    assert notify_calls[-1].data["message"] == "clear_notification"
