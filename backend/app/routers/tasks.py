"""定时任务的接口：增删改查、立即执行、执行记录、未执行的确认、周期预览。"""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from .. import scheduler
from ..audit import record_log
from ..deps import active_user, client_ip, get_db
from ..models import Host, ScheduledTask, TaskRun, User
from ..schemas import (
    MissedAckRequest,
    MissedRunOut,
    Message,
    RunPage,
    TaskCreate,
    TaskOut,
    TaskRunBrief,
    TaskRunOut,
    TaskUpdate,
)
from ..schedule import Schedule, next_run_time, normalized, to_utc, upcoming, validate

router = APIRouter(prefix="/api", tags=["定时任务"])

SCHEDULE_FIELDS = ("schedule_kind", "interval_minutes", "at_time", "weekday", "cron")
TASK_FIELDS = ("name", "target", "host_id", "command", "timeout_seconds", "enabled", *SCHEDULE_FIELDS)


def _get_task(db: Session, task_id: int) -> ScheduledTask:
    task = db.get(ScheduledTask, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    return task


def _target_text(task: ScheduledTask) -> str:
    """任务在哪里执行，写操作记录时用。"""
    if task.target == "host" and task.host_name:
        return task.host_name
    return "本机"


def _check(values: dict, db: Session) -> dict:
    """校验执行位置和周期，返回整理过的周期字段。有问题时直接返回 400。"""
    if values["name"].strip() == "":
        raise HTTPException(status_code=400, detail="请填写任务名称")
    if values["command"].strip() == "":
        raise HTTPException(status_code=400, detail="请填写要执行的命令")
    if values["target"] == "host" and (not values["host_id"] or db.get(Host, values["host_id"]) is None):
        raise HTTPException(status_code=400, detail="请选择一台主机")

    schedule = normalized(
        Schedule(
            kind=values["schedule_kind"],
            interval_minutes=values["interval_minutes"],
            at_time=values["at_time"],
            weekday=values["weekday"],
            cron=values["cron"],
        )
    )
    problem = validate(schedule)
    if problem:
        raise HTTPException(status_code=400, detail=problem)
    # 只留下当前这种周期用得上的字段，其他清空，免得以后换周期类型时留下旧值
    return {
        "schedule_kind": schedule.kind,
        "interval_minutes": schedule.interval_minutes if schedule.kind == "interval" else None,
        "at_time": schedule.at_time if schedule.kind in ("daily", "weekly") else None,
        "weekday": schedule.weekday if schedule.kind == "weekly" else None,
        "cron": schedule.cron if schedule.kind == "cron" else None,
    }


def _first_run(task: ScheduledTask) -> datetime:
    """从现在算起，第一次该执行的时间。"""
    return to_utc(next_run_time(Schedule.of(task), datetime.now()))


def task_out(task: ScheduledTask, missed: dict[int, int]) -> TaskOut:
    """把任务整理成接口返回的格式。missed 是 scheduler.missed_count() 的结果。"""
    out = TaskOut.model_validate(task)
    out.missed_count = missed.get(task.id, 0)
    out.running = scheduler.is_running(task.id)
    return out


# ---------- 任务 ----------


@router.get("/tasks", response_model=list[TaskOut])
def list_tasks(
    db: Session = Depends(get_db), user: User = Depends(active_user)
) -> list[TaskOut]:
    """任务列表，按创建的先后排列。"""
    tasks = db.scalars(select(ScheduledTask).order_by(ScheduledTask.created_at, ScheduledTask.id)).all()
    missed = scheduler.missed_count(db)
    return [task_out(task, missed) for task in tasks]


# 下面两个地址要写在 /tasks/{task_id} 前面，不然 "missed" 会被当成任务 id
@router.get("/tasks/missed", response_model=list[MissedRunOut])
def list_missed(
    db: Session = Depends(get_db), user: User = Depends(active_user)
) -> list[MissedRunOut]:
    """到点时工作台没在运行、还没被用户确认的“未执行”记录。按原定时间从早到晚。"""
    rows = db.execute(
        select(TaskRun, ScheduledTask)
        .join(ScheduledTask, ScheduledTask.id == TaskRun.task_id)
        .where(TaskRun.status == "missed", TaskRun.acknowledged.is_(False))
        .order_by(TaskRun.scheduled_for)
        .limit(100)
    ).all()
    return [
        MissedRunOut(
            **TaskRunBrief.model_validate(run).model_dump(),
            task_name=task.name,
            target=task.target,
            host_name=task.host_name,
        )
        for run, task in rows
    ]


@router.post("/tasks/missed/ack", response_model=Message)
def ack_missed(
    body: MissedAckRequest | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(active_user),
) -> Message:
    """把“未执行”记录标记为已看。不指定记录就是全部。"""
    stmt = update(TaskRun).where(TaskRun.status == "missed", TaskRun.acknowledged.is_(False))
    if body and body.run_ids:
        stmt = stmt.where(TaskRun.id.in_(body.run_ids))
    db.execute(stmt.values(acknowledged=True))
    db.commit()
    return Message(message="已标记为已看")


@router.post("/tasks", response_model=TaskOut, status_code=201)
def create_task(
    body: TaskCreate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(active_user),
) -> TaskOut:
    fields = _check(body.model_dump(), db)
    task = ScheduledTask(
        name=body.name.strip(),
        target=body.target,
        host_id=body.host_id if body.target == "host" else None,
        command=body.command.strip(),
        timeout_seconds=body.timeout_seconds,
        enabled=body.enabled,
        next_run_at=None,
        **fields,
    )
    if task.enabled:
        task.next_run_at = _first_run(task)
    db.add(task)
    db.flush()  # 先拿到自增的 id，写日志时要用
    record_log(
        db,
        user=user,
        action="task.create",
        target_type="task",
        target_id=task.id,
        detail={"name": task.name, "target": _target_text(task)},
        ip=client_ip(request),
    )
    db.commit()
    db.refresh(task)
    return task_out(task, scheduler.missed_count(db))


@router.get("/tasks/{task_id}", response_model=TaskOut)
def get_task(
    task_id: int, db: Session = Depends(get_db), user: User = Depends(active_user)
) -> TaskOut:
    return task_out(_get_task(db, task_id), scheduler.missed_count(db))


@router.put("/tasks/{task_id}", response_model=TaskOut)
def update_task(
    task_id: int,
    body: TaskUpdate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(active_user),
) -> TaskOut:
    task = _get_task(db, task_id)
    # 没写的项保持原样
    values = {field: getattr(task, field) for field in TASK_FIELDS}
    values.update(body.model_dump(exclude_unset=True))
    fields = _check(values, db)

    was_enabled = task.enabled
    schedule_changed = any(values[field] != getattr(task, field) for field in SCHEDULE_FIELDS)
    task.name = values["name"].strip()
    task.target = values["target"]
    task.command = values["command"].strip()
    task.timeout_seconds = values["timeout_seconds"]
    task.host_id = values["host_id"] if values["target"] == "host" else None
    task.enabled = values["enabled"]
    for field, value in fields.items():
        setattr(task, field, value)

    if not task.enabled:
        task.next_run_at = None
    elif not was_enabled or schedule_changed or task.next_run_at is None:
        # 刚启用，或者改了周期：从现在开始重新算下一次
        task.next_run_at = _first_run(task)

    record_log(
        db,
        user=user,
        action="task.update",
        target_type="task",
        target_id=task.id,
        detail={"name": task.name, "target": _target_text(task), "enabled": task.enabled},
        ip=client_ip(request),
    )
    db.commit()
    db.refresh(task)
    return task_out(task, scheduler.missed_count(db))


@router.delete("/tasks/{task_id}", response_model=Message)
def delete_task(
    task_id: int,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(active_user),
) -> Message:
    """删除任务，它的执行记录也跟着删。"""
    task = _get_task(db, task_id)
    record_log(
        db,
        user=user,
        action="task.delete",
        target_type="task",
        target_id=task.id,
        detail={"name": task.name, "target": _target_text(task)},
        ip=client_ip(request),
    )
    db.delete(task)
    db.commit()
    return Message(message="任务已删除")


# ---------- 执行与记录 ----------


@router.post("/tasks/{task_id}/run", response_model=TaskRunOut)
async def run_task(
    task_id: int,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(active_user),
) -> TaskRunOut:
    """不等原定的时间，现在就执行一次，等命令跑完返回这一次的结果。"""
    task = _get_task(db, task_id)
    if scheduler.is_running(task.id):
        raise HTTPException(status_code=409, detail="这个任务正在执行中，等它结束再试")

    run = await scheduler.execute_task(request.app, task.id, "manual")
    if run is None:
        raise HTTPException(status_code=409, detail="这个任务正在执行中，等它结束再试")

    record_log(
        db,
        user=user,
        action="task.run",
        target_type="task",
        target_id=task.id,
        detail={"name": task.name, "target": _target_text(task), "ok": run.status == "success", "message": run.message},
        ip=client_ip(request),
    )
    db.commit()
    return TaskRunOut.model_validate(run)


@router.get("/tasks/{task_id}/runs", response_model=RunPage)
def list_runs(
    task_id: int,
    page: int = 1,
    page_size: int = 20,
    db: Session = Depends(get_db),
    user: User = Depends(active_user),
) -> RunPage:
    """某个任务的执行记录，最新的一条在前。不带头命令输出，要看输出再按记录 id 取。"""
    _get_task(db, task_id)
    total = db.scalar(select(func.count()).select_from(TaskRun).where(TaskRun.task_id == task_id)) or 0
    rows = db.scalars(
        select(TaskRun)
        .where(TaskRun.task_id == task_id)
        .order_by(TaskRun.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return RunPage(items=[TaskRunBrief.model_validate(row) for row in rows], total=total, page=page, page_size=page_size)


@router.get("/task-runs/{run_id}", response_model=TaskRunOut)
def get_run(
    run_id: int, db: Session = Depends(get_db), user: User = Depends(active_user)
) -> TaskRunOut:
    """一条执行记录的完整内容，包括命令输出。"""
    run = db.get(TaskRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="执行记录不存在")
    return TaskRunOut.model_validate(run)


@router.get("/schedule/preview", response_model=list[datetime])
def preview_schedule(
    schedule_kind: str,
    interval_minutes: int | None = None,
    at_time: str | None = None,
    weekday: int | None = None,
    cron: str | None = None,
    user: User = Depends(active_user),
) -> list[datetime]:
    """按填写的周期，接下来会执行的时间。给表单做实时预览。

    返回的是带时区标记的 UTC 时间，浏览器会自动换算成本地时间。
    """
    schedule = normalized(
        Schedule(
            kind=schedule_kind,
            interval_minutes=interval_minutes,
            at_time=at_time,
            weekday=weekday,
            cron=cron,
        )
    )
    problem = validate(schedule)
    if problem:
        raise HTTPException(status_code=400, detail=problem)
    return [to_utc(moment).replace(tzinfo=timezone.utc) for moment in upcoming(schedule)]
