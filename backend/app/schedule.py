"""定时任务的周期：算出下一次执行时间，生成看得懂的中文描述。

“几点几分”都按运行工作台的这台电脑的本地时间来算（用户心里的时间就是本机时间），
数据库里照旧存不带时区的 UTC。
"""

from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone

import croniter

# 一周七天，下标是“星期几减一”（周一 = 1）
WEEKDAY_NAMES = ("一", "二", "三", "四", "五", "六", "日")


@dataclass(frozen=True)
class Schedule:
    """一个任务的周期设置。kind 决定另外几项里哪一项有用，见 ScheduledTask.schedule_kind。"""

    kind: str
    interval_minutes: int | None = None
    at_time: str | None = None
    weekday: int | None = None
    cron: str | None = None

    @classmethod
    def of(cls, task) -> "Schedule":
        return cls(
            kind=task.schedule_kind,
            interval_minutes=task.interval_minutes,
            at_time=task.at_time,
            weekday=task.weekday,
            cron=task.cron,
        )


def to_local(moment_utc: datetime) -> datetime:
    """数据库里的 UTC 时间 → 本机时区的时间（两边都不带时区信息）。"""
    return moment_utc.replace(tzinfo=timezone.utc).astimezone().replace(tzinfo=None)


def to_utc(moment_local: datetime) -> datetime:
    """本机时区的时间 → 数据库里的 UTC 时间。"""
    return moment_local.astimezone().astimezone(timezone.utc).replace(tzinfo=None)


def parse_time(value: str | None) -> tuple[int, int] | None:
    """把 "HH:MM" 拆成（小时，分钟）。格式不对时返回 None。"""
    try:
        hour_text, minute_text = (value or "").strip().split(":")
        hour, minute = int(hour_text), int(minute_text)
    except ValueError:
        return None
    if 0 <= hour <= 23 and 0 <= minute <= 59:
        return hour, minute
    return None


def _cron_is_valid(expression: str) -> bool:
    try:
        return croniter.croniter.is_valid(expression)
    except Exception:
        return False


def validate(schedule: Schedule) -> str | None:
    """检查周期设置填得全不全。有问题时返回给用户看的说明，没问题返回 None。"""
    if schedule.kind == "interval":
        if not schedule.interval_minutes or schedule.interval_minutes < 1:
            return "请填写每隔多少分钟执行一次"
    elif schedule.kind in ("daily", "weekly"):
        if parse_time(schedule.at_time) is None:
            return "请填写几点几分执行，格式是 HH:MM，例如 03:30"
        if schedule.kind == "weekly" and schedule.weekday not in range(1, 8):
            return "请选择星期几执行"
    elif schedule.kind == "cron":
        if not schedule.cron or not _cron_is_valid(schedule.cron):
            return "Cron 表达式无法识别，请检查格式（分 时 日 月 周，例如 */10 9-18 * * 1-5）"
    else:
        return "未知的周期类型"
    return None


def normalized(schedule: Schedule) -> Schedule:
    """整理用户填的值：去掉首尾空格，时间统一成 HH:MM。"""
    hour_minute = parse_time(schedule.at_time)
    return replace(
        schedule,
        at_time=f"{hour_minute[0]:02d}:{hour_minute[1]:02d}" if hour_minute else schedule.at_time,
        cron=(schedule.cron or "").strip() or None,
    )


def next_run_time(schedule: Schedule, after: datetime) -> datetime:
    """从 after 之后算起，第一次该执行的时刻（本机时区）。after 这个时刻本身不算。"""
    if schedule.kind == "interval":
        return after + timedelta(minutes=schedule.interval_minutes)
    hour, minute = parse_time(schedule.at_time) or (0, 0)
    today = after.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if schedule.kind == "daily":
        return today if today > after else today + timedelta(days=1)
    if schedule.kind == "weekly":
        days_ahead = (schedule.weekday - after.isoweekday()) % 7
        candidate = today + timedelta(days=days_ahead)
        return candidate if candidate > after else candidate + timedelta(days=7)
    return croniter.croniter(schedule.cron, after).get_next(datetime)


def upcoming(schedule: Schedule, count: int = 5) -> list[datetime]:
    """接下来的几次执行时间（本机时区），给表单预览用。"""
    times = []
    cursor = datetime.now()
    for _ in range(count):
        cursor = next_run_time(schedule, cursor)
        times.append(cursor)
    return times


def _describe_interval(minutes: int | None) -> str:
    if not minutes or minutes < 1:
        return "每隔 ? 分钟"
    if minutes % 1440 == 0:
        return f"每隔 {minutes // 1440} 天"
    if minutes % 60 == 0:
        return f"每隔 {minutes // 60} 小时"
    return f"每隔 {minutes} 分钟"


def describe(schedule: Schedule) -> str:
    """用一句话说明周期，比如“每天 03:30”“每周一 09:00”“Cron：*/10 * * * *”。"""
    if schedule.kind == "interval":
        return _describe_interval(schedule.interval_minutes)
    if schedule.kind == "daily":
        return f"每天 {schedule.at_time}"
    if schedule.kind == "weekly":
        name = WEEKDAY_NAMES[schedule.weekday - 1] if schedule.weekday in range(1, 8) else "?"
        return f"每周{name} {schedule.at_time}"
    return f"Cron：{schedule.cron}"
