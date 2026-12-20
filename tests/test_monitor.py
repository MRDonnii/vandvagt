"""Unit tests for Vandvagt pure monitoring logic."""

from datetime import UTC, datetime, timedelta

from custom_components.vandvagt.const import (
    ALERT_AWAY_USAGE,
    ALERT_CONTINUOUS_FLOW,
    ALERT_DAILY_USAGE,
    ALERT_LEAK_SENSOR,
    ALERT_MAJOR_LEAK,
    ALERT_NIGHT_DRIP,
    ALERT_NIGHT_USAGE,
    STATUS_LEAK,
    STATUS_OK,
    STATUS_PAUSED,
    STATUS_WARNING,
)
from custom_components.vandvagt.monitor import (
    MonitorConfig,
    WaterMonitor,
    compute_window_stats,
    convert_flow_to_lph,
    convert_meter_to_liters,
    get_night_window,
)


def test_unit_conversions():
    assert convert_meter_to_liters(12.345, "m³") == 12345.0
    assert convert_meter_to_liters(12.345, "m3") == 12345.0
    assert convert_meter_to_liters(500.0, "L") == 500.0
    assert convert_flow_to_lph(2.5, "L/min") == 150.0
    assert convert_flow_to_lph(1.2, "m³/h") == 1200.0
    assert convert_flow_to_lph(80.0, "L/h") == 80.0


def test_night_window_same_day_and_overnight():
    now_morning = datetime(2026, 6, 10, 7, 0, tzinfo=UTC)
    s, e, active = get_night_window(now_morning, "00:00", "06:00")
    assert (s.hour, e.hour, active) == (0, 6, False)

    now_night = datetime(2026, 6, 10, 2, 30, tzinfo=UTC)
    s, e, active = get_night_window(now_night, "23:00", "06:00")
    assert s == datetime(2026, 6, 9, 23, 0, tzinfo=UTC)
    assert e == datetime(2026, 6, 10, 6, 0, tzinfo=UTC)
    assert active is True


def test_meter_spike_and_drop_filtering():
    mon = WaterMonitor()
    t0 = datetime(2026, 6, 10, 10, 0, tzinfo=UTC).timestamp()

    assert mon.record_meter_reading(0.0, t0) is False
    assert mon.record_meter_reading(10000.0, t0) is True
    assert mon.total_l == 10000.0

    # Normal consumption
    assert mon.record_meter_reading(10025.0, t0 + 900) is True
    assert mon.total_l == 10025.0

    # Small drop ignored
    assert mon.record_meter_reading(10010.0, t0 + 1800) is False
    assert mon.total_l == 10025.0
    assert mon.rejected_reading["action"] == "ignored_drop"

    # Huge jump (>3000 L) resets baseline without counting as consumption
    assert mon.record_meter_reading(15000.0, t0 + 2700) is True
    assert mon.total_l == 15000.0
    assert mon.rejected_reading["action"] == "new_baseline"
    stats = compute_window_stats(mon.samples, t0, t0 + 3000)
    assert stats.liters == 0.0
    assert stats.consumption_samples == 0


def test_night_drip_detection_and_normal_night():
    cfg = MonitorConfig(night_start="00:00", night_end="06:00", min_night_pause_min=60, max_night_liters=50)
    mon = WaterMonitor(cfg)
    base_dt = datetime(2026, 6, 10, 0, 0, tzinfo=UTC)

    # Baseline at 23:55
    mon.record_meter_reading(10000.0, (base_dt - timedelta(minutes=5)).timestamp())
    # Consumption every 30 min from 00:15 to 05:45 (1 L each -> 12 L total, longest pause = 30 min < 60 min)
    total = 10000.0
    for mins in range(15, 360, 30):
        total += 1.0
        mon.record_meter_reading(total, (base_dt + timedelta(minutes=mins)).timestamp())

    res = mon.evaluate(base_dt + timedelta(hours=6, minutes=5))
    assert res.drip_suspected is True
    assert res.night_usage_alert is True
    assert ALERT_NIGHT_DRIP in res.active_alerts
    assert res.night_longest_pause_min == 30
    assert res.night_usage_l == 12.0

    # Reset alarm clears night drip for this night
    mon.reset_alarm(base_dt + timedelta(hours=6, minutes=10))
    res_after = mon.evaluate(base_dt + timedelta(hours=6, minutes=11))
    assert res_after.night_usage_alert is False
    assert res_after.status == STATUS_OK


def test_major_leak_at_night_and_appliance_doubling():
    cfg = MonitorConfig(max_liters_per_hour=100.0, night_start="00:00", night_end="06:00")
    mon = WaterMonitor(cfg)
    t0 = datetime(2026, 6, 10, 2, 0, tzinfo=UTC)

    mon.record_meter_reading(20000.0, t0.timestamp())
    # 4 readings of +30 L every 15 min -> 120 L/h, max pause 15 min <= 20 min
    for i in range(1, 5):
        mon.record_meter_reading(20000.0 + i * 30.0, (t0 + timedelta(minutes=15 * i)).timestamp())

    eval_time = t0 + timedelta(minutes=60)
    res = mon.evaluate(eval_time)
    assert res.leak_detected is True
    assert res.abnormal_flow is True
    assert ALERT_MAJOR_LEAK in res.critical_alerts
    assert res.status == STATUS_LEAK

    # If washer/dishwasher is active, hourly limit doubles to 200 L -> 120 L is no longer major leak
    mon.record_appliance_state(True, eval_time.timestamp())
    res_app = mon.evaluate(eval_time)
    assert ALERT_MAJOR_LEAK not in res_app.critical_alerts
    assert res_app.leak_detected is False


def test_continuous_flow_and_daily_limit():
    cfg = MonitorConfig(max_continuous_flow_min=45, max_daily_liters=500.0, max_liters_per_hour=0)
    mon = WaterMonitor(cfg)
    t0 = datetime(2026, 6, 10, 12, 0, tzinfo=UTC)

    mon.record_flow_reading(120.0, t0.timestamp())
    res_short = mon.evaluate(t0 + timedelta(minutes=30))
    assert res_short.continuous_flow_min == 30.0
    assert res_short.abnormal_flow is False

    res_long = mon.evaluate(t0 + timedelta(minutes=50))
    assert res_long.continuous_flow_min == 50.0
    assert res_long.abnormal_flow is True
    assert ALERT_CONTINUOUS_FLOW in res_long.active_alerts
    assert res_long.status == STATUS_WARNING

    # Daily usage alert
    mon.record_flow_reading(0.0, (t0 + timedelta(minutes=51)).timestamp())
    mon.record_meter_reading(5000.0, (t0 + timedelta(minutes=52)).timestamp())
    mon.record_meter_reading(5600.0, (t0 + timedelta(minutes=55)).timestamp())
    res_day = mon.evaluate(t0 + timedelta(minutes=56))
    assert ALERT_DAILY_USAGE in res_day.active_alerts
    assert res_day.daily_liters == 600.0


def test_away_usage_and_appliance_deduction():
    cfg = MonitorConfig(away_delay_min=30, away_max_liters=5.0)
    mon = WaterMonitor(cfg)
    t0 = datetime(2026, 6, 10, 9, 0, tzinfo=UTC)

    mon.record_meter_reading(1000.0, t0.timestamp())
    mon.record_presence(True, t0.timestamp())

    # After 35 minutes away, baseline is armed
    t_armed = t0 + timedelta(minutes=35)
    mon.record_presence(True, t_armed.timestamp())
    assert mon.away_baseline_l == 1000.0

    # Appliance runs and uses 20 L -> deducted from away baseline
    mon.record_appliance_state(True, (t_armed + timedelta(minutes=5)).timestamp())
    mon.record_meter_reading(1020.0, (t_armed + timedelta(minutes=10)).timestamp())
    assert mon.away_baseline_l == 1020.0

    # Appliance stops and cooldown expires (>30 min later)
    mon.record_appliance_state(False, (t_armed + timedelta(minutes=15)).timestamp())
    t_leak = t_armed + timedelta(minutes=50)
    mon.record_meter_reading(1028.0, t_leak.timestamp())
    res = mon.evaluate(t_leak)
    assert ALERT_AWAY_USAGE in res.active_alerts
    assert res.away_liters == 8.0


def test_pause_suppresses_flow_but_not_physical_leak_sensor():
    cfg = MonitorConfig(max_night_liters=20.0)
    mon = WaterMonitor(cfg)
    t0 = datetime(2026, 6, 10, 1, 0, tzinfo=UTC)
    mon.record_meter_reading(1000.0, t0.timestamp())
    mon.record_meter_reading(1040.0, (t0 + timedelta(minutes=10)).timestamp())

    mon.set_pause(60, (t0 + timedelta(minutes=10)).timestamp(), reason="Havevanding")
    res_paused = mon.evaluate(t0 + timedelta(minutes=15))
    assert res_paused.paused is True
    assert res_paused.status == STATUS_PAUSED
    assert ALERT_NIGHT_USAGE not in res_paused.active_alerts

    # Physical leak sensor STILL triggers critical leak while paused!
    res_leak = mon.evaluate(t0 + timedelta(minutes=20), triggered_leak_sensors=["Bryggers"])
    assert res_leak.leak_detected is True
    assert ALERT_LEAK_SENSOR in res_leak.critical_alerts
    assert res_leak.status == STATUS_LEAK

    # Pause expires after 60 minutes
    res_expired = mon.evaluate(t0 + timedelta(minutes=75))
    assert res_expired.paused is False
    assert ALERT_NIGHT_USAGE in res_expired.active_alerts


def test_state_serialization_roundtrip():
    mon = WaterMonitor()
    t0 = datetime(2026, 6, 10, 10, 0, tzinfo=UTC).timestamp()
    mon.record_meter_reading(1234.0, t0)
    mon.record_meter_reading(1240.0, t0 + 600)
    mon.set_pause(30, t0 + 600, reason="Pool")

    saved = mon.to_dict()
    restored = WaterMonitor()
    restored.load_dict(saved)

    assert restored.total_l == 1240.0
    assert len(restored.samples) == 2
    assert restored.pause_reason == "Pool"
    assert restored.is_paused(t0 + 900) is True
