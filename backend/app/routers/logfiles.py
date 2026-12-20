"""日志管理的接口：服务器日志目录浏览和查看、工作台运行日志查看。"""

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from .. import logfiles
from ..audit import record_log
from ..deps import active_user, client_ip, get_db, get_master_key
from ..models import Host, User
from ..schemas import AppLogTail, HostLogBrowse, HostLogTail

router = APIRouter(prefix="/api", tags=["日志管理"])


def _get_host(db: Session, host_id: int) -> Host:
    host = db.get(Host, host_id)
    if host is None:
        raise HTTPException(status_code=404, detail="主机不存在")
    return host


@router.get("/host-logs/browse", response_model=HostLogBrowse)
async def browse_host_logs(
    host_id: int,
    path: str = "/var/log",
    db: Session = Depends(get_db),
    user: User = Depends(active_user),
    master_key: bytes = Depends(get_master_key),
) -> HostLogBrowse:
    """列出主机上某个目录里的子目录和文件。"""
    host = _get_host(db, host_id)
    try:
        data = await logfiles.browse_host_logs(host, master_key, path)
    except logfiles.LogFileError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    return HostLogBrowse(host_id=host.id, **data)


@router.get("/host-logs/tail", response_model=HostLogTail)
async def tail_host_log(
    host_id: int,
    request: Request,
    path: str = Query(..., min_length=1, max_length=4096),
    lines: int = Query(default=200, ge=1, le=1000),
    keyword: str = Query(default="", max_length=200),
    ignore_case: bool = True,
    db: Session = Depends(get_db),
    user: User = Depends(active_user),
    master_key: bytes = Depends(get_master_key),
) -> HostLogTail:
    """读取主机上某个日志文件的末尾，keyword 不为空时只保留包含关键字的行。"""
    host = _get_host(db, host_id)
    try:
        data = await logfiles.tail_host_log(
            host, master_key, path, lines=lines, keyword=keyword, ignore_case=ignore_case
        )
    except logfiles.LogFileError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    record_log(
        db,
        user=user,
        action="host.log_view",
        target_type="host",
        target_id=host.id,
        detail={
            "name": host.name,
            "address": host.address,
            "path": data["path"],
            "lines": lines,
            "keyword": data["keyword"],
        },
        ip=client_ip(request),
    )
    db.commit()
    return HostLogTail(**data)


@router.get("/app-logs", response_model=AppLogTail)
def list_app_logs(
    lines: int = Query(default=200, ge=1, le=1000),
    keyword: str = Query(default="", max_length=200),
    ignore_case: bool = True,
    user: User = Depends(active_user),
) -> AppLogTail:
    """读取工作台自己的运行日志文件的末尾。"""
    try:
        data = logfiles.tail_app_log(lines=lines, keyword=keyword, ignore_case=ignore_case)
    except logfiles.LogFileError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    return AppLogTail(**data)
