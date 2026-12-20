"""Pure water-monitoring and leak-detection logic for Vandvagt."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from .const import (
    ALERT_AWAY_USAGE,
    ALERT_CONTINUOUS_FLOW,
    ALERT_DAILY_USAGE,
    ALERT_HOURLY_USAGE,
    ALERT_LEAK_SENSOR,
    ALERT_MAJOR_LEAK,
    ALERT_NIGHT_DRIP,
    ALERT_NIGHT_USAGE,
    APPLIANCE_COOLDOWN_SECONDS,
    DEFAULT_AWAY_DELAY_MIN,
    DEFAULT_AWAY_MAX_LITERS,
    DEFAULT_MAX_CONTINUOUS_FLOW_MIN,
    DEFAULT_MAX_DAILY_LITERS,
    DEFAULT_MAX_LITERS_PER_HOUR,
    DEFAULT_MAX_NIGHT_LITERS,
    DEFAULT_MIN_NIGHT_PAUSE_MIN,
    DEFAULT_NIGHT_END,
    DEFAULT_NIGHT_START,
    MAX_DROP_IGNORE_LITERS,
    MAX_JUMP_LITERS,
    MAX_PAUSE_BETWEEN_FLOW_MIN,
    SAMPLE_RETENTION_SECONDS,
    STATUS_LEAK,
    STATUS_OK,
    STATUS_PAUSED,
    STATUS_VALVE_CLOSED,
    STATUS_WARNING,
)


@dataclass(frozen=True)
class MonitorConfig:
    """Thresholds and rules for water monitoring."""

    night_start: str = DEFAULT_NIGHT_START
    night_end: str = DEFAULT_NIGHT_END
    max_liters_per_hour: float = DEFAULT_MAX_LITERS_PER_HOUR
    max_continuous_flow_min: int = DEFAULT_MAX_CONTINUOUS_FLOW_MIN
    max_night_liters: float = DEFAULT_MAX_NIGHT_LITERS
    min_night_pause_min: int = DEFAULT_MIN_NIGHT_PAUSE_MIN
    max_daily_liters: float = DEFAULT_MAX_DAILY_LITERS
    away_max_liters: float = DEFAULT_AWAY_MAX_LITERS
    away_delay_min: int = DEFAULT_AWAY_DELAY_MIN


@dataclass(frozen=True)
class WindowStats:
    """Water usage statistics for a time window."""

    liters: float
    longest_pause_min: int
    consumption_samples: int


@dataclass
class EvaluationResult:
    """Result of evaluating all Vandvagt rules at a point in time."""

    status: str = STATUS_OK
    reason: str = "Ingen unormalt vandforbrug registreret"
    leak_detected: bool = False
    abnormal_flow: bool = False
    night_usage_alert: bool = False
    drip_suspected: bool = False
    paused: bool = False
    pause_until: datetime | None = None
    pause_reason: str | None = None
    active_alerts: list[str] = field(default_factory=list)
    critical_alerts: list[str] = field(default_factory=list)
    triggered_leak_sensors: list[str] = field(default_factory=list)
    continuous_flow_min: float = 0.0
    night_usage_l: float = 0.0
    night_longest_pause_min: int = 0
    night_consumption_samples: int = 0
    night_window_label: str = ""
    liters_last_hour: float = 0.0
    hour_longest_pause_min: int = 60
    daily_liters: float = 0.0
    away_liters: float = 0.0
    estimated_leak_rate_lph: float = 0.0
    rate_source: str = "none"
    appliance_active: bool = False
    filtered_total_l: float | None = None


def parse_hhmm(value: str) -> tuple[int, int]:
    """Parse 'HH:MM' or 'HH:MM:SS' into (hour, minute)."""
    parts = value.strip().split(":")
    if len(parts) < 2:
        raise ValueError(f"Invalid time string: {value}")
    hour = int(parts[0])
    minute = int(parts[1])
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValueError(f"Time out of range: {value}")
    return hour, minute


def convert_meter_to_liters(value: float, unit: str | None) -> float:
    """Convert a total water meter reading into liters."""
    norm = (unit or "").strip().lower().replace("³", "3").replace("^3", "3")
    if norm in {"m3", "cbm", "cubic_meters", "cubic meter", "cubic meters"}:
        return value * 1000.0
    if norm in {"gal", "gallon", "gallons"}:
        return value * 3.78541
    if norm in {"ft3", "ccf"}:
        return value * (28.3168 if norm == "ft3" else 2831.68)
    return value


def convert_flow_to_lph(value: float, unit: str | None) -> float:
    """Convert a flow rate reading into liters per hour (L/h)."""
    norm = (unit or "").strip().lower().replace("³", "3").replace("^3", "3").replace(" ", "")
    if norm in {"l/min", "lpm", "liter/min", "liters/min"}:
        return value * 60.0
    if norm in {"l/s", "lps"}:
        return value * 3600.0
    if norm in {"m3/h", "m3/hr", "cbm/h"}:
        return value * 1000.0
    if norm in {"m3/min"}:
        return value * 60000.0
    if norm in {"gal/min", "gpm"}:
        return value * 227.1246
    return value


def get_night_window(now: datetime, night_start: str, night_end: str) -> tuple[datetime, datetime, bool]:
    """Return (start, end, is_currently_in_night) for the active or most recent night window."""
    sh, sm = parse_hhmm(night_start)
    eh, em = parse_hhmm(night_end)

    today_start = now.replace(hour=sh, minute=sm, second=0, microsecond=0)
    today_end = now.replace(hour=eh, minute=em, second=0, microsecond=0)

    if (sh, sm) < (eh, em):
        # Same-day window, e.g. 00:00 -> 06:00
        if now < today_start:
            win_start = today_start - timedelta(days=1)
            win_end = today_end - timedelta(days=1)
            return win_start, win_end, False
        if today_start <= now < today_end:
            return today_start, today_end, True
        return today_start, today_end, False

    # Overnight window crossing midnight, e.g. 23:00 -> 06:00
    if now >= today_start:
        return today_start, today_end + timedelta(days=1), True
    if now < today_end:
        return today_start - timedelta(days=1), today_end, True
    return today_start - timedelta(days=1), today_end, False


def compute_window_stats(
    samples: list[list[float | int]],
    start_ts: float,
    end_ts: float,
) -> WindowStats:
    """Compute liters used, longest pause without consumption (min), and consumption sample count.

    Migrated from vandlaek.jinja: pauses are measured from window start to first consumption,
    between consecutive consumption samples, and from last consumption to window end.
    """
    if end_ts <= start_ts:
        return WindowStats(liters=0.0, longest_pause_min=0, consumption_samples=0)

    base: float | None = None
    first: float | None = None
    cur: float | None = None
    last_ts = start_ts
    max_gap = 0.0
    count = 0

    for sample in samples:
        ts = float(sample[0])
        val = float(sample[1])
        is_consumption = int(sample[2]) if len(sample) >= 3 else 1

        if ts <= start_ts:
            base = val
        elif ts <= end_ts:
            if first is None:
                first = val
            cur = val
            if is_consumption == 1:
                max_gap = max(max_gap, ts - last_ts)
                last_ts = ts
                count += 1

    max_gap = max(max_gap, end_ts - last_ts)
    start_val = base if base is not None else first
    liters = max(0.0, cur - start_val) if (cur is not None and start_val is not None) else 0.0
    return WindowStats(
        liters=round(liters, 2),
        longest_pause_min=round(max_gap / 60.0),
        consumption_samples=count,
    )


class WaterMonitor:
    """Stateful water monitor with spike filtering, window analysis, and pause/alarm state."""

    def __init__(self, config: MonitorConfig | None = None) -> None:
        self.config = config or MonitorConfig()
        self.total_l: float | None = None
        self.samples: list[list[float | int]] = []
        self.last_consumption_ts: float | None = None
        self.rejected_reading: dict[str, Any] | None = None

        self.current_flow_lph: float | None = None
        self.flow_started_ts: float | None = None

        self.away_pending_since_ts: float | None = None
        self.away_since_ts: float | None = None
        self.away_baseline_l: float | None = None
        self.away_appliance_deducted_l: float = 0.0

        self.appliance_last_active_ts: float | None = None
        self.appliance_currently_drawing: bool = False

        self.pause_until_ts: float | None = None
        self.pause_reason: str | None = None

        self.valve_auto_closed: bool = False
        self.acknowledged_until_ts: float | None = None
        self.acknowledged_night_key: str | None = None

    def update_config(self, config: MonitorConfig) -> None:
        """Replace monitoring thresholds."""
        self.config = config

    def record_appliance_state(self, active: bool, now_ts: float) -> None:
        """Update whether a water-consuming appliance (washer/dishwasher) is running."""
        self.appliance_currently_drawing = active
        if active:
            self.appliance_last_active_ts = now_ts

    def is_appliance_active(self, now_ts: float) -> bool:
        """Return True if an appliance is drawing power or within cooldown."""
        if self.appliance_currently_drawing:
            return True
        if self.appliance_last_active_ts is None:
            return False
        return (now_ts - self.appliance_last_active_ts) <= APPLIANCE_COOLDOWN_SECONDS

    def record_presence(self, is_away: bool, now_ts: float) -> None:
        """Track home/away state with configured delay before arming away baseline."""
        if not is_away:
            self.away_pending_since_ts = None
            self.away_since_ts = None
            self.away_baseline_l = None
            self.away_appliance_deducted_l = 0.0
            return

        if self.away_pending_since_ts is None:
            self.away_pending_since_ts = now_ts

        delay_s = self.config.away_delay_min * 60
        if self.away_baseline_l is None and (now_ts - self.away_pending_since_ts) >= delay_s:
            self.away_since_ts = self.away_pending_since_ts
            self.away_baseline_l = self.total_l
            self.away_appliance_deducted_l = 0.0

    def record_flow_reading(self, flow_lph: float | None, now_ts: float) -> None:
        """Record a direct flow sensor reading in L/h."""
        if flow_lph is None or flow_lph < 0:
            self.current_flow_lph = None
            return

        self.current_flow_lph = round(flow_lph, 2)
        if flow_lph > 0:
            if self.flow_started_ts is None:
                self.flow_started_ts = now_ts
        else:
            self.flow_started_ts = None

    def record_meter_reading(self, raw_liters: float | None, now_ts: float) -> bool:
        """Record a cumulative meter reading in liters with spike/glitch filtering.

        Returns True if the reading was accepted as valid consumption or baseline.
        """
        if raw_liters is None or raw_liters <= 0:
            if raw_liters is not None:
                self.rejected_reading = {
                    "ts": now_ts,
                    "value": raw_liters,
                    "action": "ignored_invalid",
                }
            return False

        liters = round(raw_liters, 2)
        accepted = False

        if self.total_l is None:
            self.total_l = liters
            self.samples.append([now_ts, liters, 0])
            if self.away_since_ts is not None and self.away_baseline_l is None:
                self.away_baseline_l = liters
            accepted = True
        else:
            delta = round(liters - self.total_l, 2)
            if 0 < delta <= MAX_JUMP_LITERS:
                self.total_l = liters
                self.samples.append([now_ts, liters, 1])
                self.last_consumption_ts = now_ts
                if self.away_baseline_l is not None and self.is_appliance_active(now_ts):
                    self.away_baseline_l = round(self.away_baseline_l + delta, 2)
                    self.away_appliance_deducted_l = round(self.away_appliance_deducted_l + delta, 2)
                accepted = True
            elif delta > MAX_JUMP_LITERS or delta < -MAX_DROP_IGNORE_LITERS:
                self.rejected_reading = {
                    "ts": now_ts,
                    "from_l": self.total_l,
                    "to_l": liters,
                    "action": "new_baseline",
                }
                if self.away_baseline_l is not None:
                    self.away_baseline_l = liters
                self.total_l = liters
                self.samples = [[now_ts, liters, 0]]
                accepted = True
            elif delta < 0:
                self.rejected_reading = {
                    "ts": now_ts,
                    "from_l": self.total_l,
                    "to_l": liters,
                    "action": "ignored_drop",
                }

        self._prune_samples(now_ts)
        return accepted

    def _prune_samples(self, now_ts: float) -> None:
        """Keep last 24h of samples plus one anchor sample before the cutoff."""
        cutoff = now_ts - SAMPLE_RETENTION_SECONDS
        anchor: list[float | int] | None = None
        keep: list[list[float | int]] = []
        for sample in self.samples:
            if float(sample[0]) >= cutoff:
                keep.append(sample)
            else:
                anchor = sample
        self.samples = ([anchor] if anchor is not None else []) + keep

    def set_pause(self, duration_minutes: int, now_ts: float, reason: str | None = None) -> None:
        """Temporarily pause flow/usage alarms (e.g. garden watering or pool fill)."""
        if duration_minutes <= 0:
            self.clear_pause()
            return
        self.pause_until_ts = now_ts + duration_minutes * 60
        self.pause_reason = reason or "Midlertidig pause / havevanding"

    def clear_pause(self) -> None:
        """Cancel any active pause immediately."""
        self.pause_until_ts = None
        self.pause_reason = None

    def is_paused(self, now_ts: float) -> bool:
        """Return True if pause mode is currently active (and auto-expire if elapsed)."""
        if self.pause_until_ts is None:
            return False
        if now_ts >= self.pause_until_ts:
            self.clear_pause()
            return False
        return True

    def reset_alarm(self, now: datetime) -> None:
        """Acknowledge current alerts and clear auto-closed valve state."""
        self.valve_auto_closed = False
        self.flow_started_ts = None
        self.acknowledged_until_ts = now.timestamp() + 900  # 15 min grace for flow/usage alerts
        win_start, win_end, _ = get_night_window(now, self.config.night_start, self.config.night_end)
        self.acknowledged_night_key = f"{win_start.isoformat()}_{win_end.isoformat()}"
        if self.away_baseline_l is not None and self.total_l is not None:
            self.away_baseline_l = self.total_l

    def _compute_continuous_flow_minutes(self, now_ts: float) -> float:
        """Calculate how many minutes water has been flowing continuously."""
        flow_min = 0.0
        if self.current_flow_lph is not None and self.current_flow_lph > 0 and self.flow_started_ts is not None:
            flow_min = max(0.0, (now_ts - self.flow_started_ts) / 60.0)

        # Also estimate from cumulative meter consumption samples
        max_gap_s = MAX_PAUSE_BETWEEN_FLOW_MIN * 60
        consumption_times = [float(s[0]) for s in self.samples if len(s) < 3 or int(s[2]) == 1]
        meter_min = 0.0
        if consumption_times and (now_ts - consumption_times[-1]) <= max_gap_s:
            run_start = consumption_times[-1]
            for idx in range(len(consumption_times) - 2, -1, -1):
                if (consumption_times[idx + 1] - consumption_times[idx]) <= max_gap_s:
                    run_start = consumption_times[idx]
                else:
                    break
            meter_min = max(0.0, (consumption_times[-1] - run_start) / 60.0)

        return round(max(flow_min, meter_min), 1)

    def evaluate(
        self,
        now: datetime,
        triggered_leak_sensors: list[str] | None = None,
    ) -> EvaluationResult:
        """Evaluate all rules and return a complete snapshot."""
        now_ts = now.timestamp()
        leak_sensors = list(triggered_leak_sensors or [])
        paused = self.is_paused(now_ts)
        pause_until_dt = (
            datetime.fromtimestamp(self.pause_until_ts, tz=now.tzinfo)
            if paused and self.pause_until_ts is not None
            else None
        )
        appliance_active = self.is_appliance_active(now_ts)

        # Update away arming if away_pending has crossed delay
        if self.away_pending_since_ts is not None and self.away_baseline_l is None:
            self.record_presence(True, now_ts)

        # Hourly window
        hour_stats = compute_window_stats(self.samples, now_ts - 3600, now_ts)

        # Daily window (since local midnight)
        day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        day_stats = compute_window_stats(self.samples, day_start.timestamp(), now_ts)

        # Night window
        night_start_dt, night_end_dt, in_night = get_night_window(
            now, self.config.night_start, self.config.night_end
        )
        night_eval_end = min(now_ts, night_end_dt.timestamp())
        night_stats = compute_window_stats(self.samples, night_start_dt.timestamp(), night_eval_end)
        night_key = f"{night_start_dt.isoformat()}_{night_end_dt.isoformat()}"
        night_completed = not in_night and now >= night_end_dt

        # Away usage
        away_active = self.away_baseline_l is not None and self.total_l is not None
        away_liters = round(max(0.0, self.total_l - self.away_baseline_l), 2) if away_active else 0.0

        # Continuous flow duration
        continuous_flow_min = self._compute_continuous_flow_minutes(now_ts)

        # Estimated leak / flow rate
        if self.current_flow_lph is not None:
            estimated_rate = self.current_flow_lph
            rate_source = "flow_sensor"
        elif self.total_l is not None:
            estimated_rate = hour_stats.liters
            rate_source = "meter_hourly"
        else:
            estimated_rate = 0.0
            rate_source = "none"

        # Check alerts
        active_alerts: list[str] = []
        critical_alerts: list[str] = []
        reasons: list[str] = []

        # 1. Physical leak sensors ALWAYS trigger (even during pause!)
        if leak_sensors:
            active_alerts.append(ALERT_LEAK_SENSOR)
            critical_alerts.append(ALERT_LEAK_SENSOR)
            reasons.append(f"Lækagesensor udløst ({', '.join(leak_sensors)})")

        in_ack_grace = self.acknowledged_until_ts is not None and now_ts < self.acknowledged_until_ts

        if not paused and not in_ack_grace:
            # 2. Major leak (high hourly usage without pause during night or away)
            hourly_limit = self.config.max_liters_per_hour * (2.0 if appliance_active else 1.0)
            if (
                hourly_limit > 0
                and hour_stats.liters >= hourly_limit
                and hour_stats.longest_pause_min <= MAX_PAUSE_BETWEEN_FLOW_MIN
                and (in_night or away_active)
            ):
                active_alerts.append(ALERT_MAJOR_LEAK)
                critical_alerts.append(ALERT_MAJOR_LEAK)
                ctx = "ingen hjemme" if away_active else "nat"
                reasons.append(f"Stor lækage: {hour_stats.liters:.0f} L/t uden pause ({ctx})")
            elif hourly_limit > 0 and hour_stats.liters >= hourly_limit:
                active_alerts.append(ALERT_HOURLY_USAGE)
                reasons.append(f"Højt timeforbrug: {hour_stats.liters:.0f} L/t")

            # 3. Continuous flow duration (double threshold while dishwasher/washer is running)
            continuous_limit = self.config.max_continuous_flow_min * (2.0 if appliance_active else 1.0)
            if (
                continuous_limit > 0
                and continuous_flow_min >= continuous_limit
            ):
                active_alerts.append(ALERT_CONTINUOUS_FLOW)
                reasons.append(f"Kontinuerligt vandflow i {continuous_flow_min:.0f} min")

            # 4. Daily usage threshold
            if self.config.max_daily_liters > 0 and day_stats.liters >= self.config.max_daily_liters:
                active_alerts.append(ALERT_DAILY_USAGE)
                reasons.append(f"Højt dagsforbrug: {day_stats.liters:.0f} L")

            # 5. Away usage
            if (
                away_active
                and not appliance_active
                and self.config.away_max_liters > 0
                and away_liters >= self.config.away_max_liters
            ):
                active_alerts.append(ALERT_AWAY_USAGE)
                reasons.append(f"Vandforbrug mens ingen er hjemme: {away_liters:.0f} L")

        # 6. Night usage & drip detection (skipped if paused or acknowledged for this night)
        drip_suspected = False
        night_alert = False
        night_acked = self.acknowledged_night_key == night_key
        if not paused and not night_acked:
            if self.config.max_night_liters > 0 and night_stats.liters >= self.config.max_night_liters:
                active_alerts.append(ALERT_NIGHT_USAGE)
                night_alert = True
                reasons.append(f"Unormalt natforbrug: {night_stats.liters:.0f} L")

            if (
                night_completed
                and self.total_l is not None
                and night_stats.consumption_samples > 0
                and self.config.min_night_pause_min > 0
                and night_stats.longest_pause_min < self.config.min_night_pause_min
            ):
                active_alerts.append(ALERT_NIGHT_DRIP)
                drip_suspected = True
                night_alert = True
                reasons.append(
                    f"Dryp-mistanke i nat (længste pause {night_stats.longest_pause_min} min)"
                )

        leak_detected = bool(critical_alerts)
        abnormal_flow = any(
            a in active_alerts
            for a in (ALERT_MAJOR_LEAK, ALERT_CONTINUOUS_FLOW, ALERT_HOURLY_USAGE, ALERT_DAILY_USAGE, ALERT_AWAY_USAGE)
        )

        # Overall status
        if self.valve_auto_closed:
            status = STATUS_VALVE_CLOSED
            if not reasons:
                reasons.append("Hovedvandventil er lukket automatisk efter lækage")
        elif leak_detected:
            status = STATUS_LEAK
        elif active_alerts:
            status = STATUS_WARNING
        elif paused:
            status = STATUS_PAUSED
            reasons.append(self.pause_reason or "Pause / havevanding aktiv")
        else:
            status = STATUS_OK

        return EvaluationResult(
            status=status,
            reason="; ".join(reasons) if reasons else "Alt normalt",
            leak_detected=leak_detected,
            abnormal_flow=abnormal_flow,
            night_usage_alert=night_alert,
            drip_suspected=drip_suspected,
            paused=paused,
            pause_until=pause_until_dt,
            pause_reason=self.pause_reason if paused else None,
            active_alerts=active_alerts,
            critical_alerts=critical_alerts,
            triggered_leak_sensors=leak_sensors,
            continuous_flow_min=continuous_flow_min,
            night_usage_l=night_stats.liters,
            night_longest_pause_min=night_stats.longest_pause_min,
            night_consumption_samples=night_stats.consumption_samples,
            night_window_label=f"{self.config.night_start}-{self.config.night_end}",
            liters_last_hour=hour_stats.liters,
            hour_longest_pause_min=hour_stats.longest_pause_min,
            daily_liters=day_stats.liters,
            away_liters=away_liters,
            estimated_leak_rate_lph=round(estimated_rate, 2),
            rate_source=rate_source,
            appliance_active=appliance_active,
            filtered_total_l=self.total_l,
        )

    def to_dict(self) -> dict[str, Any]:
        """Serialize persistent monitor state."""
        return {
            "total_l": self.total_l,
            "samples": self.samples,
            "last_consumption_ts": self.last_consumption_ts,
            "rejected_reading": self.rejected_reading,
            "away_pending_since_ts": self.away_pending_since_ts,
            "away_since_ts": self.away_since_ts,
            "away_baseline_l": self.away_baseline_l,
            "away_appliance_deducted_l": self.away_appliance_deducted_l,
            "appliance_last_active_ts": self.appliance_last_active_ts,
            "pause_until_ts": self.pause_until_ts,
            "pause_reason": self.pause_reason,
            "valve_auto_closed": self.valve_auto_closed,
            "acknowledged_night_key": self.acknowledged_night_key,
        }

    def load_dict(self, data: dict[str, Any] | None) -> None:
        """Restore persisted monitor state."""
        if not isinstance(data, dict):
            return
        self.total_l = data.get("total_l")
        raw_samples = data.get("samples")
        if isinstance(raw_samples, list):
            self.samples = [s for s in raw_samples if isinstance(s, list) and len(s) >= 2]
        self.last_consumption_ts = data.get("last_consumption_ts")
        self.rejected_reading = data.get("rejected_reading")
        self.away_pending_since_ts = data.get("away_pending_since_ts")
        self.away_since_ts = data.get("away_since_ts")
        self.away_baseline_l = data.get("away_baseline_l")
        self.away_appliance_deducted_l = float(data.get("away_appliance_deducted_l") or 0.0)
        self.appliance_last_active_ts = data.get("appliance_last_active_ts")
        self.pause_until_ts = data.get("pause_until_ts")
        self.pause_reason = data.get("pause_reason")
        self.valve_auto_closed = bool(data.get("valve_auto_closed", False))
        self.acknowledged_night_key = data.get("acknowledged_night_key")
