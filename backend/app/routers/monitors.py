"""网络监测的接口：增删改查、立即检测、历史记录。"""

import math
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import netmon
from ..audit import record_log
from ..deps import active_user, client_ip, get_db
from ..models import NetCheck, NetMonitor, User, utcnow
from ..schemas import (
    Message,
    MonitorCheckOut,
    MonitorCreate,
    MonitorHistory,
    MonitorOut,
    MonitorUpdate,
)

router = APIRouter(prefix="/api", tags=["网络监测"])

MAX_POINTS = 1000  # 历史曲线最多返回多少个点，太多了浏览器画起来慢
_ALLOWED_TARGET_CHARS = set("0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ.-:_")


def _get_monitor(db: Session, monitor_id: int) -> NetMonitor:
    monitor = db.get(NetMonitor, monitor_id)
    if monitor is None:
        raise HTTPException(status_code=404, detail="监测项不存在")
    return monitor


def _clean(name: str, target: str) -> tuple[str, str]:
    """检查名称和地址。地址会直接交给系统的 ping 命令，所以格式要收紧一点。"""
    name = name.strip()
    target = target.strip()
    if not name:
        raise HTTPException(status_code=400, detail="请填写监测项名称")
    if not target:
        raise HTTPException(status_code=400, detail="请填写要监测的地址")
    if any(ch.isspace() for ch in target):
        raise HTTPException(status_code=400, detail="地址里不能有空格")
    # 不能以 - 开头（会被 ping 当成参数），只能用 IP 地址、域名里常见的字符
    if target.startswith("-") or any(ch not in _ALLOWED_TARGET_CHARS for ch in target):
        raise HTTPException(status_code=400, detail="地址格式不对，请填写 IP 地址或域名，例如 192.168.1.10")
    return name, target


def monitor_out(monitor: NetMonitor) -> MonitorOut:
    """把监测项整理成接口返回的格式，顺便带上“现在是不是正在检测”。"""
    out = MonitorOut.model_validate(monitor)
    out.checking = netmon.is_checking(monitor.id)
    return out


@router.get("/monitors", response_model=list[MonitorOut])
def list_monitors(
    db: Session = Depends(get_db), user: User = Depends(active_user)
) -> list[MonitorOut]:
    """监测项列表，按创建的先后排列。"""
    monitors = db.scalars(
        select(NetMonitor).order_by(NetMonitor.created_at, NetMonitor.id)
    ).all()
    return [monitor_out(monitor) for monitor in monitors]


@router.post("/monitors", response_model=MonitorOut, status_code=201)
def create_monitor(
    body: MonitorCreate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(active_user),
) -> MonitorOut:
    name, target = _clean(body.name, body.target)
    monitor = NetMonitor(
        name=name,
        kind=body.kind,
        target=target,
        interval_seconds=body.interval_seconds,
        timeout_seconds=body.timeout_seconds,
        enabled=body.enabled,
        notes=body.notes or "",
        # 一建好就安排检测，后台几秒内会测第一次
        next_check_at=utcnow() if body.enabled else None,
    )
    db.add(monitor)
    db.flush()
    record_log(
        db,
        user=user,
        action="monitor.create",
        target_type="monitor",
        target_id=monitor.id,
        detail={"name": monitor.name, "address": monitor.target},
        ip=client_ip(request),
    )
    db.commit()
    db.refresh(monitor)
    return monitor_out(monitor)


@router.get("/monitors/{monitor_id}", response_model=MonitorOut)
def get_monitor(
    monitor_id: int, db: Session = Depends(get_db), user: User = Depends(active_user)
) -> MonitorOut:
    return monitor_out(_get_monitor(db, monitor_id))


@router.put("/monitors/{monitor_id}", response_model=MonitorOut)
def update_monitor(
    monitor_id: int,
    body: MonitorUpdate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(active_user),
) -> MonitorOut:
    monitor = _get_monitor(db, monitor_id)
    changes = body.model_dump(exclude_unset=True)
    name, target = _clean(
        changes.get("name", monitor.name), changes.get("target", monitor.target)
    )

    was_enabled = monitor.enabled
    # 地址、间隔、超时这些改了，就按新的设置尽快重新检测
    reschedule = any(
        key in changes and changes[key] != getattr(monitor, key)
        for key in ("target", "interval_seconds", "timeout_seconds")
    )
    monitor.name = name
    monitor.target = target
    if "interval_seconds" in changes:
        monitor.interval_seconds = changes["interval_seconds"]
    if "timeout_seconds" in changes:
        monitor.timeout_seconds = changes["timeout_seconds"]
    if "enabled" in changes:
        monitor.enabled = changes["enabled"]
    if "notes" in changes:
        monitor.notes = changes["notes"] or ""

    if not monitor.enabled:
        monitor.next_check_at = None
    elif not was_enabled or reschedule or monitor.next_check_at is None:
        monitor.next_check_at = utcnow()

    record_log(
        db,
        user=user,
        action="monitor.update",
        target_type="monitor",
        target_id=monitor.id,
        detail={"name": monitor.name, "address": monitor.target, "enabled": monitor.enabled},
        ip=client_ip(request),
    )
    db.commit()
    db.refresh(monitor)
    return monitor_out(monitor)


@router.delete("/monitors/{monitor_id}", response_model=Message)
def delete_monitor(
    monitor_id: int,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(active_user),
) -> Message:
    """删除监测项，它的历史检测记录也会一起删掉。"""
    monitor = _get_monitor(db, monitor_id)
    record_log(
        db,
        user=user,
        action="monitor.delete",
        target_type="monitor",
        target_id=monitor.id,
        detail={"name": monitor.name, "address": monitor.target},
        ip=client_ip(request),
    )
    db.delete(monitor)
    db.commit()
    return Message(message="监测项已删除")


@router.post("/monitors/{monitor_id}/check", response_model=MonitorCheckOut)
async def check_now(
    monitor_id: int,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(active_user),
) -> MonitorCheckOut:
    """不等间隔，现在就 ping 一次，等结果回来再返回。"""
    monitor = _get_monitor(db, monitor_id)
    check = await netmon.check_monitor(request.app, monitor.id)
    if check is None:
        raise HTTPException(status_code=409, detail="这个监测项正在检测中，请稍后再试")
    record_log(
        db,
        user=user,
        action="monitor.check",
        target_type="monitor",
        target_id=monitor.id,
        detail={
            "name": monitor.name,
            "address": monitor.target,
            "ok": check.ok,
            "message": check.message,
            "latency_ms": check.latency_ms,
        },
        ip=client_ip(request),
    )
    db.commit()
    return MonitorCheckOut.model_validate(check)


@router.get("/monitors/{monitor_id}/checks", response_model=MonitorHistory)
def list_checks(
    monitor_id: int,
    hours: int = Query(default=24, ge=1, le=168),
    db: Session = Depends(get_db),
    user: User = Depends(active_user),
) -> MonitorHistory:
    """某个监测项最近一段时间的检测记录。统计数字用全部记录算，画图用的点太多时抽样。"""
    _get_monitor(db, monitor_id)
    cutoff = utcnow() - timedelta(hours=hours)
    rows = db.scalars(
        select(NetCheck)
        .where(NetCheck.monitor_id == monitor_id, NetCheck.checked_at >= cutoff)
        .order_by(NetCheck.checked_at, NetCheck.id)
    ).all()

    total = len(rows)
    ok_count = sum(1 for row in rows if row.ok)
    latencies = [row.latency_ms for row in rows if row.ok and row.latency_ms is not None]
    avg_latency = round(sum(latencies) / len(latencies), 1) if latencies else None
    max_latency = max(latencies) if latencies else None

    if total > MAX_POINTS:
        step = math.ceil(total / MAX_POINTS)
        # 失败的点都留着，画出来才不会漏掉断网的时段
        items = [row for index, row in enumerate(rows) if not row.ok or index % step == 0]
    else:
        items = rows

    return MonitorHistory(
        hours=hours,
        total=total,
        ok_count=ok_count,
        fail_count=total - ok_count,
        avg_latency_ms=avg_latency,
        max_latency_ms=max_latency,
        items=[MonitorCheckOut.model_validate(row) for row in items],
    )
