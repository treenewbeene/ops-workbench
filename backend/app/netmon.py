"""网络监测的检查和后台循环。

规则：
  - 每个监测项按自己的间隔去 ping，同一项不会同时测两次
  - ping 不通一次先记下来，连续失败 3 次才把状态改成“不通”
  - 只要再成功一次，马上恢复“正常”
  - 检测记录保留 7 天
"""

import asyncio
import contextlib
import logging
from datetime import timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from . import database
from .models import NetCheck, NetMonitor, utcnow
from .netprobe import PingResult, ping_once

logger = logging.getLogger("ops_workbench")

CHECK_TICK = 5  # 后台每隔多少秒看一次有没有到期的监测项
FAILURE_THRESHOLD = 3  # 连续失败多少次才判定“不通”
RETENTION_DAYS = 7  # 检测记录保留多少天
MAX_CHECKS_PER_MONITOR = 10_000  # 每个监测项最多留多少条记录
PRUNE_EVERY_TICKS = 12  # 每隔几个 tick 清理一次过期记录

# 正在检测的监测项 id
_checking: set[int] = set()


def is_checking(monitor_id: int) -> bool:
    return monitor_id in _checking


def _prune(db: Session, monitor_id: int) -> None:
    """删掉这个监测项过期的记录，太多了就只留最近的。"""
    cutoff = utcnow() - timedelta(days=RETENTION_DAYS)
    db.execute(
        delete(NetCheck).where(NetCheck.monitor_id == monitor_id, NetCheck.checked_at < cutoff)
    )
    # 比 MAX_CHECKS_PER_MONITOR 更早的那条记录的 id，比它旧的全部删掉
    boundary = db.scalars(
        select(NetCheck.id)
        .where(NetCheck.monitor_id == monitor_id)
        .order_by(NetCheck.id.desc())
        .offset(MAX_CHECKS_PER_MONITOR)
        .limit(1)
    ).first()
    if boundary is not None:
        db.execute(
            delete(NetCheck).where(NetCheck.monitor_id == monitor_id, NetCheck.id <= boundary)
        )


def prune_all_checks(db: Session) -> None:
    """清理所有监测项 7 天前的记录。"""
    cutoff = utcnow() - timedelta(days=RETENTION_DAYS)
    db.execute(delete(NetCheck).where(NetCheck.checked_at < cutoff))


async def check_monitor(app, monitor_id: int) -> NetCheck | None:
    """检测一次监测项并把结果记下来。监测项不存在或正在检测时返回 None。"""
    if monitor_id in _checking:
        return None
    _checking.add(monitor_id)
    try:
        with Session(database.engine) as db:
            monitor = db.get(NetMonitor, monitor_id)
            if monitor is None:
                return None
            kind, target, timeout = monitor.kind, monitor.target, monitor.timeout_seconds
            name = monitor.name

        try:
            if kind == "ping":
                result = await ping_once(target, timeout)
            else:
                result = PingResult(False, message=f"暂不支持这种监测类型：{kind}")
        except Exception as exc:
            # 保险：探测本身出意外也要把这次失败记下来
            logger.exception("检测监测项 %s 时出错", monitor_id)
            result = PingResult(False, message=f"检测时出错：{exc}")

        with Session(database.engine) as db:
            monitor = db.get(NetMonitor, monitor_id)
            if monitor is None:
                return None  # 检测期间被删掉了
            now = utcnow()
            was_status = monitor.status
            check = NetCheck(
                monitor_id=monitor_id,
                checked_at=now,
                ok=result.ok,
                latency_ms=result.latency_ms if result.ok else None,
                message="" if result.ok else result.message[:255],
            )
            db.add(check)
            monitor.last_checked_at = now
            if result.ok:
                monitor.status = "up"
                monitor.consecutive_failures = 0
                monitor.last_ok_at = now
                monitor.last_latency_ms = result.latency_ms
                monitor.last_message = ""
            else:
                monitor.consecutive_failures += 1
                monitor.last_latency_ms = None
                monitor.last_message = result.message[:255]
                if monitor.consecutive_failures >= FAILURE_THRESHOLD:
                    monitor.status = "down"
            db.flush()
            _prune(db, monitor_id)
            db.commit()
            # 状态发生变化时写进工作台运行日志，方便事后查是什么时候断的、什么时候恢复的
            if result.ok:
                if was_status == "down":
                    latency = f"{result.latency_ms} 毫秒" if result.latency_ms is not None else "未知"
                    logger.info("网络监测「%s」（%s）恢复正常，延迟 %s", name, target, latency)
            elif monitor.status == "down" and was_status != "down":
                logger.warning("网络监测「%s」（%s）不通：%s", name, target, result.message)
            db.refresh(check)
            return check
    finally:
        _checking.discard(monitor_id)


def _log_failure(run: asyncio.Task) -> None:
    if not run.cancelled() and run.exception() is not None:
        logger.error("网络监测在后台检测时出错", exc_info=run.exception())


async def run_due(app, *, wait: bool = False) -> list[NetCheck | None]:
    """检查到期的监测项，开始检测。wait=True 时等它们都测完再返回（测试用）。"""
    now = utcnow()
    plan: list[int] = []
    with Session(database.engine) as db:
        due = db.scalars(
            select(NetMonitor)
            .where(
                NetMonitor.enabled.is_(True),
                NetMonitor.next_check_at.is_not(None),
                NetMonitor.next_check_at <= now,
            )
            .order_by(NetMonitor.next_check_at)
        ).all()
        for monitor in due:
            if monitor.id in _checking:
                continue
            # 先把下次检测时间推后，免得检测期间又被挑中
            monitor.next_check_at = now + timedelta(seconds=monitor.interval_seconds)
            plan.append(monitor.id)
        db.commit()

    runs = [asyncio.create_task(check_monitor(app, monitor_id)) for monitor_id in plan]
    if wait:
        return list(await asyncio.gather(*runs))
    for run in runs:
        run.add_done_callback(_log_failure)
    return []


async def _loop(app) -> None:
    ticks = 0
    while True:
        try:
            await run_due(app)
            ticks += 1
            if ticks % PRUNE_EVERY_TICKS == 0:
                with Session(database.engine) as db:
                    prune_all_checks(db)
                    db.commit()
        except Exception:
            logger.exception("网络监测的后台循环出错")
        await asyncio.sleep(CHECK_TICK)


async def start(app) -> asyncio.Task:
    """启动网络监测的后台循环。"""
    return asyncio.create_task(_loop(app))


async def stop(task: asyncio.Task | None) -> None:
    if task is None:
        return
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task
