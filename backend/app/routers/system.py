"""健康检查和工作台首页要的概览数据。"""

from fastapi import APIRouter, Depends
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from .. import scheduler
from ..deps import active_user, get_db
from ..models import Host, HostGroup, NetMonitor, OperationLog, ScheduledTask, TaskRun, User
from ..schemas import HostOut, LogOut, Message, Overview
from .monitors import monitor_out
from .tasks import task_out

router = APIRouter(prefix="/api", tags=["系统"])


@router.get("/health")
def health() -> Message:
    """不需要登录。用来确认后端活着。"""
    return Message(message="ok")


@router.get("/overview", response_model=Overview)
def overview(
    db: Session = Depends(get_db), user: User = Depends(active_user)
) -> Overview:
    """首页的数字卡片、需要留意的定时任务、最近添加的主机、最近的操作记录。"""
    host_count = db.scalar(select(func.count()).select_from(Host)) or 0
    group_count = db.scalar(select(func.count()).select_from(HostGroup)) or 0
    task_count = db.scalar(select(func.count()).select_from(ScheduledTask)) or 0
    hosts = db.execute(
        select(Host).order_by(Host.created_at.desc(), Host.id.desc()).limit(6)
    ).scalars().all()
    logs = db.execute(
        select(OperationLog)
        .order_by(OperationLog.created_at.desc(), OperationLog.id.desc())
        .limit(8)
    ).scalars().all()
    # 上次执行没成功，或者有“未执行”还没被确认的任务
    unconfirmed = select(TaskRun.task_id).where(
        TaskRun.status == "missed", TaskRun.acknowledged.is_(False)
    )
    attention = db.scalars(
        select(ScheduledTask)
        .where(or_(ScheduledTask.last_status.in_(scheduler.BAD_STATUSES), ScheduledTask.id.in_(unconfirmed)))
        .order_by(ScheduledTask.updated_at.desc(), ScheduledTask.id.desc())
        .limit(5)
    ).all()
    missed = scheduler.missed_count(db)
    monitor_count = db.scalar(select(func.count()).select_from(NetMonitor)) or 0
    monitors_down = db.scalars(
        select(NetMonitor)
        .where(NetMonitor.status == "down")
        .order_by(NetMonitor.name, NetMonitor.id)
        .limit(10)
    ).all()
    return Overview(
        host_count=host_count,
        group_count=group_count,
        task_count=task_count,
        task_attention=[task_out(task, missed) for task in attention],
        monitor_count=monitor_count,
        monitors_down=[monitor_out(monitor) for monitor in monitors_down],
        hosts=[HostOut.model_validate(host) for host in hosts],
        logs=[LogOut.from_row(log) for log in logs],
    )
