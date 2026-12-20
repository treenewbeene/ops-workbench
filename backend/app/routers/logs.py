"""操作审计日志的查询接口。"""

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..deps import active_user, get_db
from ..models import OperationLog, User
from ..schemas import LogOut, LogPage

router = APIRouter(prefix="/api", tags=["日志"])


@router.get("/logs", response_model=LogPage)
def list_logs(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
    action: str | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(active_user),
) -> LogPage:
    """按时间倒序分页返回操作记录。action 可以只看某一类操作。"""
    conditions = []
    if action:
        conditions.append(OperationLog.action == action)

    total = (
        db.scalar(select(func.count()).select_from(OperationLog).where(*conditions)) or 0
    )
    rows = db.execute(
        select(OperationLog)
        .where(*conditions)
        .order_by(OperationLog.created_at.desc(), OperationLog.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).scalars().all()
    return LogPage(
        items=[LogOut.from_row(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )
