"""主机和主机分组的管理接口。"""

import asyncssh
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..audit import record_log
from ..deps import active_user, client_ip, get_db, get_master_key
from ..models import Host, HostGroup, ScheduledTask, User
from ..schemas import (
    GroupCreate,
    GroupOut,
    GroupUpdate,
    HostCreate,
    HostOut,
    HostTestResult,
    HostUpdate,
    Message,
)
from ..security import encode_secret
from ..ssh import forget_host_key, probe_host

router = APIRouter(prefix="/api", tags=["主机"])
groups_router = APIRouter(prefix="/api/host-groups", tags=["主机分组"])


def _blank(value: str | None) -> str | None:
    """把空字符串当成“没有填”。"""
    return value if value else None


def _get_host(db: Session, host_id: int) -> Host:
    host = db.get(Host, host_id)
    if host is None:
        raise HTTPException(status_code=404, detail="主机不存在")
    return host


def _resolve_group(db: Session, group_id: int) -> int | None:
    """group_id 为 0 表示“不分组”。"""
    if group_id == 0:
        return None
    if db.get(HostGroup, group_id) is None:
        raise HTTPException(status_code=400, detail="分组不存在")
    return group_id


def _apply_secret(
    host: Host, body: HostCreate | HostUpdate, master_key: bytes, *, creating: bool
) -> None:
    """根据表单里填的内容，更新主机的凭据。编辑时留空表示保持原样。"""
    auth_type = body.auth_type or host.auth_type
    password = _blank(body.password)
    private_key = _blank(body.private_key)
    passphrase = _blank(body.passphrase)

    if not creating and auth_type == host.auth_type and not password and not private_key:
        return

    if auth_type == "password":
        if not password:
            raise HTTPException(status_code=400, detail="请填写主机密码")
        host.secret_enc = encode_secret(master_key, auth_type="password", password=password)
    else:
        if not private_key:
            raise HTTPException(status_code=400, detail="请填写私钥")
        try:
            asyncssh.import_private_key(private_key, passphrase=passphrase)
        except Exception:
            raise HTTPException(status_code=400, detail="私钥无法解析，请检查私钥内容和口令")
        host.secret_enc = encode_secret(
            master_key,
            auth_type="key",
            private_key=private_key,
            passphrase=passphrase,
        )
    host.auth_type = auth_type


# ---------- 主机 ----------


@router.get("/hosts", response_model=list[HostOut])
def list_hosts(
    group_id: int | None = None,
    q: str | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(active_user),
) -> list[Host]:
    """主机列表。group_id=0 表示只看未分组的主机，q 按名称或地址搜索。"""
    stmt = select(Host).order_by(Host.created_at, Host.id)
    if group_id == 0:
        stmt = stmt.where(Host.group_id.is_(None))
    elif group_id is not None:
        stmt = stmt.where(Host.group_id == group_id)
    keyword = (q or "").strip()
    if keyword:
        like = f"%{keyword}%"
        stmt = stmt.where(Host.name.like(like) | Host.address.like(like))
    return list(db.execute(stmt).scalars().all())


@router.post("/hosts", response_model=HostOut, status_code=201)
def create_host(
    body: HostCreate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(active_user),
    master_key: bytes = Depends(get_master_key),
) -> Host:
    host = Host(
        name=body.name.strip(),
        address=body.address.strip(),
        port=body.port,
        username=body.username.strip(),
        group_id=_resolve_group(db, body.group_id or 0),
        notes=body.notes or "",
    )
    _apply_secret(host, body, master_key, creating=True)
    db.add(host)
    db.flush()  # 先拿到自增的 id，写日志时要用
    record_log(
        db,
        user=user,
        action="host.create",
        target_type="host",
        target_id=host.id,
        detail={"name": host.name, "address": host.address},
        ip=client_ip(request),
    )
    db.commit()
    db.refresh(host)
    return host


@router.get("/hosts/{host_id}", response_model=HostOut)
def get_host(
    host_id: int, db: Session = Depends(get_db), user: User = Depends(active_user)
) -> Host:
    return _get_host(db, host_id)


@router.put("/hosts/{host_id}", response_model=HostOut)
def update_host(
    host_id: int,
    body: HostUpdate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(active_user),
    master_key: bytes = Depends(get_master_key),
) -> Host:
    host = _get_host(db, host_id)
    for field in ("name", "address", "username"):
        value = getattr(body, field)
        if value is not None:
            setattr(host, field, value.strip())
    if body.port is not None:
        host.port = body.port
    if body.group_id is not None:
        host.group_id = _resolve_group(db, body.group_id)
    if body.notes is not None:
        host.notes = body.notes
    _apply_secret(host, body, master_key, creating=False)
    record_log(
        db,
        user=user,
        action="host.update",
        target_type="host",
        target_id=host.id,
        detail={"name": host.name, "address": host.address},
        ip=client_ip(request),
    )
    db.commit()
    db.refresh(host)
    return host


@router.delete("/hosts/{host_id}", response_model=Message)
def delete_host(
    host_id: int,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(active_user),
) -> Message:
    host = _get_host(db, host_id)
    # 这台主机上的定时任务要停掉，不然之后每次都执行失败。任务本身留着，可以改成在别的主机上执行
    tasks = db.scalars(select(ScheduledTask).where(ScheduledTask.host_id == host.id)).all()
    for task in tasks:
        task.enabled = False
        task.next_run_at = None
    record_log(
        db,
        user=user,
        action="host.delete",
        target_type="host",
        target_id=host.id,
        detail={"name": host.name, "address": host.address, "tasks_disabled": len(tasks)},
        ip=client_ip(request),
    )
    db.delete(host)
    db.commit()
    if not tasks:
        return Message(message="主机已删除")
    return Message(message=f"主机已删除，它上面的 {len(tasks)} 个定时任务已停用")


@router.post("/hosts/{host_id}/test", response_model=HostTestResult)
async def test_host(
    host_id: int,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(active_user),
    master_key: bytes = Depends(get_master_key),
) -> HostTestResult:
    """试着登录一次，看这台主机能不能连上。"""
    host = _get_host(db, host_id)
    result = await probe_host(host, master_key)
    record_log(
        db,
        user=user,
        action="host.test",
        target_type="host",
        target_id=host.id,
        detail={"name": host.name, "ok": result.ok, "message": result.message},
        ip=client_ip(request),
    )
    db.commit()
    return HostTestResult(ok=result.ok, seconds=round(result.seconds, 2), message=result.message)


@router.delete("/hosts/{host_id}/host-key", response_model=Message)
def delete_host_key(
    host_id: int,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(active_user),
) -> Message:
    """主机重装系统后密钥会变，导致连接被拒绝。确认主机没问题后，可以在这里清除旧记录。"""
    host = _get_host(db, host_id)
    forget_host_key(host)
    record_log(
        db,
        user=user,
        action="host.forget_key",
        target_type="host",
        target_id=host.id,
        detail={"name": host.name, "address": host.address},
        ip=client_ip(request),
    )
    db.commit()
    return Message(message="已清除这台主机记录的密钥，下次连接时会重新记录")


# ---------- 主机分组 ----------


@groups_router.get("", response_model=list[GroupOut])
def list_groups(
    db: Session = Depends(get_db), user: User = Depends(active_user)
) -> list[GroupOut]:
    stmt = (
        select(HostGroup, func.count(Host.id).label("host_count"))
        .outerjoin(Host, Host.group_id == HostGroup.id)
        .group_by(HostGroup.id)
        .order_by(HostGroup.name)
    )
    return [
        GroupOut(id=group.id, name=group.name, host_count=count, created_at=group.created_at)
        for group, count in db.execute(stmt).all()
    ]


@groups_router.post("", response_model=GroupOut, status_code=201)
def create_group(
    body: GroupCreate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(active_user),
) -> GroupOut:
    name = body.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="请填写分组名称")
    existing = db.execute(select(HostGroup).where(HostGroup.name == name)).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=400, detail="已经有同名的分组了")
    group = HostGroup(name=name)
    db.add(group)
    db.flush()
    record_log(
        db,
        user=user,
        action="group.create",
        target_type="group",
        target_id=group.id,
        detail={"name": name},
        ip=client_ip(request),
    )
    db.commit()
    return GroupOut(id=group.id, name=group.name, host_count=0, created_at=group.created_at)


@groups_router.put("/{group_id}", response_model=GroupOut)
def rename_group(
    group_id: int,
    body: GroupUpdate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(active_user),
) -> GroupOut:
    group = db.get(HostGroup, group_id)
    if group is None:
        raise HTTPException(status_code=404, detail="分组不存在")
    name = body.name.strip()
    clash = db.execute(
        select(HostGroup).where(HostGroup.name == name, HostGroup.id != group.id)
    ).scalar_one_or_none()
    if clash:
        raise HTTPException(status_code=400, detail="已经有同名的分组了")
    old_name = group.name
    group.name = name
    record_log(
        db,
        user=user,
        action="group.update",
        target_type="group",
        target_id=group.id,
        detail={"from": old_name, "to": name},
        ip=client_ip(request),
    )
    db.commit()
    count = db.scalar(
        select(func.count()).select_from(Host).where(Host.group_id == group.id)
    )
    return GroupOut(id=group.id, name=group.name, host_count=count or 0, created_at=group.created_at)


@groups_router.delete("/{group_id}", response_model=Message)
def delete_group(
    group_id: int,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(active_user),
) -> Message:
    """删除分组。组里的主机不会被删，只是变成“未分组”。"""
    group = db.get(HostGroup, group_id)
    if group is None:
        raise HTTPException(status_code=404, detail="分组不存在")
    record_log(
        db,
        user=user,
        action="group.delete",
        target_type="group",
        target_id=group.id,
        detail={"name": group.name},
        ip=client_ip(request),
    )
    db.delete(group)
    db.commit()
    return Message(message="分组已删除，组里的主机变为未分组")
