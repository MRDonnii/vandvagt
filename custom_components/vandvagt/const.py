"""Constants for the Vandvagt integration."""

from __future__ import annotations

DOMAIN = "vandvagt"
NAME = "Vandvagt"

SIGNAL_UPDATE = f"{DOMAIN}_update"
STORAGE_VERSION = 1
STORAGE_KEY = f"{DOMAIN}_state"

# Configuration keys
CONF_WATER_METER_ENTITY = "water_meter_entity"
CONF_FLOW_SENSOR_ENTITY = "flow_sensor_entity"
CONF_LEAK_SENSORS = "leak_sensors"
CONF_SHUTOFF_VALVE_ENTITY = "shutoff_valve_entity"
CONF_PRESENCE_ENTITY = "presence_entity"
CONF_APPLIANCE_POWER_ENTITIES = "appliance_power_entities"

CONF_NIGHT_START = "night_start"
CONF_NIGHT_END = "night_end"
CONF_MAX_LITERS_PER_HOUR = "max_liters_per_hour"
CONF_MAX_CONTINUOUS_FLOW_MIN = "max_continuous_flow_min"
CONF_MAX_NIGHT_LITERS = "max_night_liters"
CONF_MIN_NIGHT_PAUSE_MIN = "min_night_pause_min"
CONF_MAX_DAILY_LITERS = "max_daily_liters"
CONF_AWAY_MAX_LITERS = "away_max_liters"
CONF_AWAY_DELAY_MIN = "away_delay_min"

CONF_NOTIFY_SERVICES = "notify_services"
CONF_PERSISTENT_NOTIFICATION = "persistent_notification"
CONF_ESCALATION_MINUTES = "escalation_minutes"
CONF_PAUSE_DURATION_MIN = "pause_duration_min"

# Defaults
DEFAULT_NIGHT_START = "00:00"
DEFAULT_NIGHT_END = "06:00"
DEFAULT_MAX_LITERS_PER_HOUR = 100.0
DEFAULT_MAX_CONTINUOUS_FLOW_MIN = 60
DEFAULT_MAX_NIGHT_LITERS = 50.0
DEFAULT_MIN_NIGHT_PAUSE_MIN = 60
DEFAULT_MAX_DAILY_LITERS = 1000.0
DEFAULT_AWAY_MAX_LITERS = 5.0
DEFAULT_AWAY_DELAY_MIN = 30
DEFAULT_PERSISTENT_NOTIFICATION = True
DEFAULT_ESCALATION_MINUTES = 15
DEFAULT_PAUSE_DURATION_MIN = 60

# Meter filtering & analysis constants
MAX_JUMP_LITERS = 3000.0
MAX_DROP_IGNORE_LITERS = 10000.0
MAX_PAUSE_BETWEEN_FLOW_MIN = 20
SAMPLE_RETENTION_SECONDS = 86400  # 24 hours
APPLIANCE_ACTIVE_WATTS = 5.0
APPLIANCE_COOLDOWN_SECONDS = 1800  # 30 minutes
MAX_ESCALATION_LEVEL = 3

# Status values
STATUS_OK = "ok"
STATUS_PAUSED = "paused"
STATUS_WARNING = "warning"
STATUS_LEAK = "leak"
STATUS_VALVE_CLOSED = "valve_closed"

STATUS_OPTIONS = [
    STATUS_OK,
    STATUS_PAUSED,
    STATUS_WARNING,
    STATUS_LEAK,
    STATUS_VALVE_CLOSED,
]

# Alert types
ALERT_LEAK_SENSOR = "leak_sensor"
ALERT_MAJOR_LEAK = "major_leak"
ALERT_CONTINUOUS_FLOW = "continuous_flow"
ALERT_HOURLY_USAGE = "hourly_usage"
ALERT_DAILY_USAGE = "daily_usage"
ALERT_NIGHT_USAGE = "night_usage"
ALERT_NIGHT_DRIP = "night_drip"
ALERT_AWAY_USAGE = "away_usage"

# Services
SERVICE_RESET_ALARM = "reset_alarm"
SERVICE_PAUSE = "pause"
SERVICE_RESUME = "resume"
SERVICE_CLOSE_VALVE = "close_valve"

ATTR_DURATION_MINUTES = "duration_minutes"
ATTR_REASON = "reason"
