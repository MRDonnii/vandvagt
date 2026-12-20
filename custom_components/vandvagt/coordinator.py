"""Coordinator for the Vandvagt integration."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, State, callback
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_state_change_event, async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    APPLIANCE_ACTIVE_WATTS,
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
    MAX_ESCALATION_LEVEL,
    SIGNAL_UPDATE,
    STORAGE_KEY,
    STORAGE_VERSION,
)
from .monitor import (
    EvaluationResult,
    MonitorConfig,
    WaterMonitor,
    convert_flow_to_lph,
    convert_meter_to_liters,
)

_LOGGER = logging.getLogger(__name__)
NOTIFICATION_ID = "vandvagt_alarm"


def _parse_float(state: State | None) -> float | None:
    if state is None or state.state in (STATE_UNKNOWN, STATE_UNAVAILABLE, ""):
        return None
    try:
        return float(str(state.state).replace(",", "."))
    except (TypeError, ValueError):
        return None


def _parse_notify_services(raw: Any) -> list[str]:
    if not raw:
        return []
    items = raw if isinstance(raw, list) else str(raw).split(",")
    cleaned: list[str] = []
    for item in items:
        s = str(item).strip()
        if not s:
            continue
        if "." not in s:
            s = f"notify.{s}"
        if s not in cleaned:
            cleaned.append(s)
    return cleaned


class VandvagtCoordinator:
    """Central runtime coordinator for Vandvagt."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, f"{STORAGE_KEY}_{entry.entry_id}")
        self.monitor = WaterMonitor(self._build_monitor_config())
        self.result = EvaluationResult()

        self.auto_shutoff_enabled: bool = False
        self.escalation_level: int = 0
        self.last_notified_ts: float | None = None
        self._alarm_was_active: bool = False
        self._last_was_critical: bool = False
        self._unsubs: list[CALLBACK_TYPE] = []

    def _cfg(self, key: str, default: Any = None) -> Any:
        if key in self.entry.options:
            return self.entry.options[key]
        return self.entry.data.get(key, default)

    def _build_monitor_config(self) -> MonitorConfig:
        return MonitorConfig(
            night_start=str(self._cfg(CONF_NIGHT_START, DEFAULT_NIGHT_START)),
            night_end=str(self._cfg(CONF_NIGHT_END, DEFAULT_NIGHT_END)),
            max_liters_per_hour=float(self._cfg(CONF_MAX_LITERS_PER_HOUR, DEFAULT_MAX_LITERS_PER_HOUR)),
            max_continuous_flow_min=int(self._cfg(CONF_MAX_CONTINUOUS_FLOW_MIN, DEFAULT_MAX_CONTINUOUS_FLOW_MIN)),
            max_night_liters=float(self._cfg(CONF_MAX_NIGHT_LITERS, DEFAULT_MAX_NIGHT_LITERS)),
            min_night_pause_min=int(self._cfg(CONF_MIN_NIGHT_PAUSE_MIN, DEFAULT_MIN_NIGHT_PAUSE_MIN)),
            max_daily_liters=float(self._cfg(CONF_MAX_DAILY_LITERS, DEFAULT_MAX_DAILY_LITERS)),
            away_max_liters=float(self._cfg(CONF_AWAY_MAX_LITERS, DEFAULT_AWAY_MAX_LITERS)),
            away_delay_min=int(self._cfg(CONF_AWAY_DELAY_MIN, DEFAULT_AWAY_DELAY_MIN)),
        )

    @property
    def shutoff_valve_entity(self) -> str | None:
        val = self._cfg(CONF_SHUTOFF_VALVE_ENTITY)
        return str(val).strip() if val else None

    @property
    def notify_services(self) -> list[str]:
        return _parse_notify_services(self._cfg(CONF_NOTIFY_SERVICES, ""))

    @property
    def persistent_notification_enabled(self) -> bool:
        return bool(self._cfg(CONF_PERSISTENT_NOTIFICATION, DEFAULT_PERSISTENT_NOTIFICATION))

    @property
    def escalation_minutes(self) -> int:
        return max(0, int(self._cfg(CONF_ESCALATION_MINUTES, DEFAULT_ESCALATION_MINUTES)))

    @property
    def default_pause_duration_min(self) -> int:
        return max(1, int(self._cfg(CONF_PAUSE_DURATION_MIN, DEFAULT_PAUSE_DURATION_MIN)))

    @property
    def signal_name(self) -> str:
        return f"{SIGNAL_UPDATE}_{self.entry.entry_id}"

    async def async_start(self) -> None:
        """Load persisted state, register listeners, and run initial evaluation."""
        stored = await self.store.async_load()
        if isinstance(stored, dict):
            self.monitor.load_dict(stored.get("monitor"))
            self.auto_shutoff_enabled = bool(stored.get("auto_shutoff_enabled", False))

        tracked: list[str] = []
        for single_key in (CONF_WATER_METER_ENTITY, CONF_FLOW_SENSOR_ENTITY, CONF_PRESENCE_ENTITY):
            entity_id = self._cfg(single_key)
            if entity_id:
                tracked.append(str(entity_id))
        for list_key in (CONF_LEAK_SENSORS, CONF_APPLIANCE_POWER_ENTITIES):
            for entity_id in self._cfg(list_key, []) or []:
                if entity_id and entity_id not in tracked:
                    tracked.append(str(entity_id))

        if tracked:
            self._unsubs.append(
                async_track_state_change_event(self.hass, tracked, self._handle_state_change)
            )

        self._unsubs.append(
            async_track_time_interval(self.hass, self._handle_tick, timedelta(minutes=1))
        )

        # Read current states immediately
        now = dt_util.now()
        self._ingest_all_states(now)
        await self.async_evaluate(now=now)

    async def async_stop(self) -> None:
        """Unsubscribe listeners and persist state."""
        while self._unsubs:
            unsub = self._unsubs.pop()
            unsub()
        await self._async_save()

    async def _async_save(self) -> None:
        await self.store.async_save(
            {
                "auto_shutoff_enabled": self.auto_shutoff_enabled,
                "monitor": self.monitor.to_dict(),
            }
        )

    @callback
    def _handle_state_change(self, event: Event) -> None:
        entity_id = event.data.get("entity_id")
        now = dt_util.now()
        self._ingest_entity(entity_id, now)
        self.hass.async_create_task(self.async_evaluate(now=now))

    async def _handle_tick(self, now: datetime) -> None:
        self._ingest_presence_and_appliances(now)
        await self.async_evaluate(now=now)

    def _ingest_all_states(self, now: datetime) -> None:
        self._ingest_presence_and_appliances(now)
        meter_id = self._cfg(CONF_WATER_METER_ENTITY)
        if meter_id:
            self._ingest_meter(meter_id, now)
        flow_id = self._cfg(CONF_FLOW_SENSOR_ENTITY)
        if flow_id:
            self._ingest_flow(flow_id, now)

    def _ingest_entity(self, entity_id: str | None, now: datetime) -> None:
        if not entity_id:
            return
        if entity_id == self._cfg(CONF_WATER_METER_ENTITY):
            self._ingest_meter(entity_id, now)
        elif entity_id == self._cfg(CONF_FLOW_SENSOR_ENTITY):
            self._ingest_flow(entity_id, now)
        elif entity_id == self._cfg(CONF_PRESENCE_ENTITY) or entity_id in (
            self._cfg(CONF_APPLIANCE_POWER_ENTITIES, []) or []
        ):
            self._ingest_presence_and_appliances(now)

    def _ingest_meter(self, entity_id: str, now: datetime) -> None:
        state = self.hass.states.get(entity_id)
        val = _parse_float(state)
        if val is None:
            return
        unit = state.attributes.get("unit_of_measurement") if state else None
        liters = convert_meter_to_liters(val, unit)
        self.monitor.record_meter_reading(liters, now.timestamp())

    def _ingest_flow(self, entity_id: str, now: datetime) -> None:
        state = self.hass.states.get(entity_id)
        val = _parse_float(state)
        if val is None:
            self.monitor.record_flow_reading(None, now.timestamp())
            return
        unit = state.attributes.get("unit_of_measurement") if state else None
        lph = convert_flow_to_lph(val, unit)
        self.monitor.record_flow_reading(lph, now.timestamp())

    def _ingest_presence_and_appliances(self, now: datetime) -> None:
        now_ts = now.timestamp()
        presence_id = self._cfg(CONF_PRESENCE_ENTITY)
        if presence_id:
            state = self.hass.states.get(presence_id)
            if state is not None and state.state not in (STATE_UNKNOWN, STATE_UNAVAILABLE):
                is_away = state.state in ("0", "not_home", STATE_OFF, "away")
                self.monitor.record_presence(is_away, now_ts)

        appliance_ids = self._cfg(CONF_APPLIANCE_POWER_ENTITIES, []) or []
        if appliance_ids:
            any_active = False
            for app_id in appliance_ids:
                val = _parse_float(self.hass.states.get(app_id))
                if val is not None and val > APPLIANCE_ACTIVE_WATTS:
                    any_active = True
                    break
            self.monitor.record_appliance_state(any_active, now_ts)

    def _get_triggered_leak_sensors(self) -> list[str]:
        triggered: list[str] = []
        for sensor_id in self._cfg(CONF_LEAK_SENSORS, []) or []:
            state = self.hass.states.get(sensor_id)
            if state is not None and state.state == STATE_ON:
                name = state.attributes.get("friendly_name") or sensor_id
                triggered.append(str(name))
        return triggered

    async def async_evaluate(self, now: datetime | None = None) -> EvaluationResult:
        """Evaluate monitoring rules, trigger valve/notifications if needed, and update entities."""
        now = now or dt_util.now()
        self.monitor.update_config(self._build_monitor_config())
        triggered_leaks = self._get_triggered_leak_sensors()
        result = self.monitor.evaluate(now, triggered_leak_sensors=triggered_leaks)

        # Auto shutoff valve on critical leak
        if (
            result.critical_alerts
            and self.auto_shutoff_enabled
            and self.shutoff_valve_entity
            and not self.monitor.valve_auto_closed
        ):
            closed = await self.async_close_valve(automatic=True)
            if closed:
                result = self.monitor.evaluate(now, triggered_leak_sensors=triggered_leaks)

        self.result = result
        async_dispatcher_send(self.hass, self.signal_name)
        await self._handle_notifications(result, now)
        await self._async_save()
        return result

    async def _handle_notifications(self, result: EvaluationResult, now: datetime) -> None:
        now_ts = now.timestamp()
        has_alert = bool(result.active_alerts)
        is_critical = bool(result.critical_alerts)

        if has_alert:
            should_notify = False
            if not self._alarm_was_active:
                self.escalation_level = 0
                should_notify = True
            elif is_critical and not self._last_was_critical:
                # Upgraded from warning to critical
                should_notify = True
            elif (
                self.escalation_minutes > 0
                and self.escalation_level < MAX_ESCALATION_LEVEL
                and self.last_notified_ts is not None
                and (now_ts - self.last_notified_ts) >= self.escalation_minutes * 60
            ):
                self.escalation_level += 1
                should_notify = True

            self._alarm_was_active = True
            self._last_was_critical = is_critical

            if should_notify:
                self.last_notified_ts = now_ts
                await self._send_alert_notification(result, is_critical)
        elif self._alarm_was_active:
            self._alarm_was_active = False
            self._last_was_critical = False
            self.escalation_level = 0
            self.last_notified_ts = None
            await self._clear_alert_notifications()

    async def _send_alert_notification(self, result: EvaluationResult, is_critical: bool) -> None:
        prefix = "VANDLÆKAGE ALARM" if is_critical else "Vandvagt advarsel"
        if self.escalation_level > 0:
            title = f"{prefix} (eskalering {self.escalation_level}/{MAX_ESCALATION_LEVEL})"
        else:
            title = prefix

        extra = " Hovedvandventilen er lukket automatisk." if self.monitor.valve_auto_closed else ""
        message = f"{result.reason}.{extra}"

        if (
            self.persistent_notification_enabled
            and (is_critical or self.escalation_level > 0)
            and self.hass.services.has_service("persistent_notification", "create")
        ):
            try:
                await self.hass.services.async_call(
                    "persistent_notification",
                    "create",
                    {
                        "notification_id": NOTIFICATION_ID,
                        "title": title,
                        "message": message,
                    },
                    blocking=False,
                )
            except Exception as err:  # noqa: BLE001
                _LOGGER.warning("Vandvagt failed to create persistent notification: %s", err)

        for service_full in self.notify_services:
            domain, _, service = service_full.partition(".")
            if not domain or not service:
                continue
            data: dict[str, Any] = {
                "tag": NOTIFICATION_ID,
                "notification_icon": "mdi:water-alert",
                "color": "#ef4444" if is_critical else "#f97316",
            }
            if is_critical or self.escalation_level >= 2:
                data["push"] = {
                    "interruption-level": "critical",
                    "sound": {"name": "default", "critical": 1, "volume": 1.0},
                }
            else:
                data["push"] = {"interruption-level": "time-sensitive"}

            try:
                await self.hass.services.async_call(
                    domain,
                    service,
                    {"title": title, "message": message, "data": data},
                    blocking=False,
                )
            except Exception as err:  # noqa: BLE001
                _LOGGER.warning("Vandvagt failed to call %s: %s", service_full, err)

    async def _clear_alert_notifications(self) -> None:
        if self.persistent_notification_enabled and self.hass.services.has_service(
            "persistent_notification", "dismiss"
        ):
            try:
                await self.hass.services.async_call(
                    "persistent_notification",
                    "dismiss",
                    {"notification_id": NOTIFICATION_ID},
                    blocking=False,
                )
            except Exception as err:  # noqa: BLE001
                _LOGGER.debug("Failed to dismiss persistent notification: %s", err)

        for service_full in self.notify_services:
            domain, _, service = service_full.partition(".")
            if not domain or not service:
                continue
            try:
                await self.hass.services.async_call(
                    domain,
                    service,
                    {"message": "clear_notification", "data": {"tag": NOTIFICATION_ID}},
                    blocking=False,
                )
            except Exception as err:  # noqa: BLE001
                _LOGGER.debug("Failed to clear notification on %s: %s", service_full, err)

    async def async_set_auto_shutoff(self, enabled: bool) -> None:
        """Enable or disable automatic valve shutoff."""
        self.auto_shutoff_enabled = bool(enabled)
        await self._async_save()
        async_dispatcher_send(self.hass, self.signal_name)

    async def async_pause(self, duration_minutes: int | None = None, reason: str | None = None) -> None:
        """Activate pause/snooze mode."""
        minutes = duration_minutes if duration_minutes is not None else self.default_pause_duration_min
        now = dt_util.now()
        self.monitor.set_pause(int(minutes), now.timestamp(), reason=reason)
        await self.async_evaluate(now=now)

    async def async_resume(self) -> None:
        """Cancel pause/snooze mode immediately."""
        self.monitor.clear_pause()
        await self.async_evaluate()

    async def async_reset_alarm(self) -> None:
        """Reset active alarm, escalation counter, and notifications."""
        now = dt_util.now()
        self.monitor.reset_alarm(now)
        self.escalation_level = 0
        self.last_notified_ts = None
        if self._alarm_was_active:
            self._alarm_was_active = False
            self._last_was_critical = False
            await self._clear_alert_notifications()
        await self.async_evaluate(now=now)

    async def async_close_valve(self, automatic: bool = False) -> bool:
        """Close the configured main water shutoff valve (valve or switch)."""
        entity_id = self.shutoff_valve_entity
        if not entity_id:
            return False

        domain = entity_id.split(".", 1)[0]
        if domain == "valve":
            service_domain, service_name = "valve", "close_valve"
        elif domain == "switch":
            service_domain, service_name = "switch", "turn_off"
        else:
            _LOGGER.warning("Unsupported shutoff valve domain for %s", entity_id)
            return False

        try:
            await self.hass.services.async_call(
                service_domain,
                service_name,
                {"entity_id": entity_id},
                blocking=True,
            )
        except Exception as err:  # noqa: BLE001
            _LOGGER.error("Failed to close shutoff valve %s: %s", entity_id, err)
            return False

        if automatic:
            self.monitor.valve_auto_closed = True
        return True
