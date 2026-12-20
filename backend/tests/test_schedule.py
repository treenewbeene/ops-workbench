"""周期计算的单元测试：四种周期怎么算下一次执行时间、怎么用中文描述，以及调度里的几个纯函数。"""

from datetime import datetime, timedelta

from app import scheduler
from app.models import utcnow
from app.schedule import Schedule, describe, next_run_time, parse_time, to_local, to_utc, validate

MONDAY = datetime(2026, 12, 21, 10, 0, 0)  # 周一上午十点
SUNDAY = datetime(2026, 12, 20, 12, 0, 0)  # 周日中午


# ---------- 校验 ----------


def test_parse_time():
    assert parse_time("03:30") == (3, 30)
    assert parse_time(" 9:05 ") == (9, 5)
    assert parse_time("24:00") is None
    assert parse_time("12:60") is None
    assert parse_time("12") is None
    assert parse_time("abc") is None
    assert parse_time("") is None
    assert parse_time(None) is None


def test_validate_reports_missing_fields():
    assert validate(Schedule("interval")) == "请填写每隔多少分钟执行一次"
    assert validate(Schedule("interval", interval_minutes=10)) is None

    assert validate(Schedule("daily")) is not None
    assert validate(Schedule("daily", at_time="25:00")) is not None
    assert validate(Schedule("daily", at_time="03:30")) is None

    assert validate(Schedule("weekly", at_time="03:30")) is not None
    assert validate(Schedule("weekly", at_time="03:30", weekday=8)) is not None
    assert validate(Schedule("weekly", at_time="03:30", weekday=7)) is None

    assert validate(Schedule("cron")) is not None
    assert validate(Schedule("cron", cron="not a cron")) is not None
    # 只支持“分 时 日 月 周”五段，带秒的六段写法不认
    assert validate(Schedule("cron", cron="0 0 0 * * *")) is not None
    assert validate(Schedule("cron", cron="*/10 9-18 * * 1-5")) is None

    assert validate(Schedule("whatever")) == "未知的周期类型"


# ---------- 下一次执行时间 ----------


def test_interval_schedule():
    schedule = Schedule("interval", interval_minutes=30)
    assert next_run_time(schedule, MONDAY) == MONDAY + timedelta(minutes=30)
    assert describe(schedule) == "每隔 30 分钟"
    assert describe(Schedule("interval", interval_minutes=120)) == "每隔 2 小时"
    assert describe(Schedule("interval", interval_minutes=1440)) == "每隔 1 天"


def test_daily_schedule():
    schedule = Schedule("daily", at_time="09:00")
    # 今天的时间已经过了，就是明天
    assert next_run_time(schedule, MONDAY) == datetime(2026, 12, 22, 9, 0)
    # 还没到，就是今天
    assert next_run_time(schedule, MONDAY - timedelta(hours=2)) == datetime(2026, 12, 21, 9, 0)
    # 正好在执行时刻算的，不算现在，算明天
    assert next_run_time(schedule, datetime(2026, 12, 21, 9, 0)) == datetime(2026, 12, 22, 9, 0)
    assert describe(schedule) == "每天 09:00"


def test_weekly_schedule():
    monday = Schedule("weekly", at_time="09:00", weekday=1)
    # 周一的 09:00 已经过了，就是下周
    assert next_run_time(monday, MONDAY) == datetime(2026, 12, 28, 9, 0)
    # 周日算，下一次是明天
    assert next_run_time(monday, SUNDAY) == datetime(2026, 12, 21, 9, 0)
    assert next_run_time(Schedule("weekly", at_time="09:00", weekday=7), MONDAY) == datetime(
        2026, 12, 27, 9, 0
    )
    assert describe(monday) == "每周一 09:00"
    assert describe(Schedule("weekly", at_time="09:00", weekday=7)) == "每周日 09:00"


def test_cron_schedule():
    # 周一到周五 03:30：周日中午算，下一次是周一
    assert next_run_time(Schedule("cron", cron="30 3 * * 1-5"), SUNDAY) == datetime(2026, 12, 21, 3, 30)
    assert next_run_time(Schedule("cron", cron="*/7 * * * *"), SUNDAY) == datetime(2026, 12, 20, 12, 7)
    assert describe(Schedule("cron", cron="*/7 * * * *")) == "Cron：*/7 * * * *"


def test_utc_and_local_round_trip():
    assert to_local(to_utc(MONDAY)) == MONDAY
    assert to_utc(to_local(MONDAY)) == MONDAY


# ---------- 调度里的纯函数 ----------


def test_long_output_keeps_its_tail():
    assert scheduler.truncate_output("short") == "short"
    text = "x" * (scheduler.OUTPUT_LIMIT + 500) + "END"
    trimmed = scheduler.truncate_output(text)
    assert trimmed.endswith("END")
    assert f"共 {len(text)} 字" in trimmed
    # 只留末尾的 OUTPUT_LIMIT 个字
    assert trimmed.count("x") == scheduler.OUTPUT_LIMIT - len("END")


def test_missed_reason_explains_the_gap():
    now = utcnow()
    # 上次检测是很久以前：说明工作台中途没在运行
    reason = scheduler._missed_reason(now - timedelta(days=2), now)
    assert "工作台没有在运行" in reason
    assert "上次检测" in reason
    # 工作台一直在运行，只是这次执行晚了太久
    reason = scheduler._missed_reason(now - timedelta(seconds=30), now)
    assert "15 分钟" in reason
    # 从来没检测过（比如数据库是从别处拷来的）
    reason = scheduler._missed_reason(None, now)
    assert "工作台没有在运行" in reason
    assert "上次检测" not in reason
