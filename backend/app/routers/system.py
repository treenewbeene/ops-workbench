"""健康检查和工作台首页要的概览数据。"""

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..deps import active_user, get_db
from ..models import Host, HostGroup, OperationLog, User
from ..schemas import HostOut, LogOut, Message, Overview

router = APIRouter(prefix="/api", tags=["系统"])


@router.get("/health")
def health() -> Message:
    """不需要登录。用来确认后端活着。"""
    return Message(message="ok")


@router.get("/overview", response_model=Overview)
def overview(
    db: Session = Depends(get_db), user: User = Depends(active_user)
) -> Overview:
    """首页的数字卡片、最近添加的主机、最近的操作记录。"""
    host_count = db.scalar(select(func.count()).select_from(Host)) or 0
    group_count = db.scalar(select(func.count()).select_from(HostGroup)) or 0
    hosts = db.execute(
        select(Host).order_by(Host.created_at.desc(), Host.id.desc()).limit(6)
    ).scalars().all()
    logs = db.execute(
        select(OperationLog)
        .order_by(OperationLog.created_at.desc(), OperationLog.id.desc())
        .limit(8)
    ).scalars().all()
    return Overview(
        host_count=host_count,
        group_count=group_count,
        hosts=[HostOut.model_validate(host) for host in hosts],
        logs=[LogOut.from_row(log) for log in logs],
    )
