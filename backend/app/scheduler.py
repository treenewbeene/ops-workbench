"""定时任务的调度：到点执行命令，把结果记下来。

规则：
  - 后端每 30 秒检查一次有没有到期的任务，同一个任务不会同时跑两次
  - 比原定时间晚 15 分钟以内的，照常执行；超过的算“错过”，只记一笔“未执行”，不自动补跑，
    等用户在弹窗里决定要不要补跑
"""

import asyncio
import contextlib
import logging
import os
import signal
import subprocess
import sys
import time
from datetime import datetime

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from . import database
from .models import AppState, ScheduledTask, TaskRun, utcnow
from .schedule import Schedule, next_run_time, to_local, to_utc
from .ssh import CommandResult, command_output, run_remote_command

logger = logging.getLogger("ops_workbench")

CHECK_INTERVAL = 30  # 每隔多少秒检查一次有没有到期的任务
GRACE_SECONDS = 15 * 60  # 比原定时间晚了这么久还没执行，就算错过
SUSPEND_SECONDS = 90  # 两次检测之间隔了这么久，说明工作台中途没在运行（关机、休眠或被关闭）
RUN_KEEP = 200  # 每个任务最多保留多少条执行记录
OUTPUT_LIMIT = 20_000  # 每次执行最多保存多少字的输出，超出只留末尾
HEARTBEAT_KEY = "scheduler_last_tick"
MAX_CATCH_UP_STEPS = 1000  # 把下次执行时间往后推时最多推多少轮（每分钟一次的任务也够推 16 个小时）

# 需要用户留意的执行结果
BAD_STATUSES = ("failed", "error", "timeout")
# 写进运行日志时用的说法
_FAILURE_TEXT = {"failed": "执行失败", "error": "执行出错", "timeout": "执行超时"}

# 正在执行的任务 id
_running: set[int] = set()


# ---------- 本机执行 ----------


def _kill_process_tree(process: subprocess.Popen) -> None:
    """结束命令，连同它带起来的子进程。脚本里又启动了别的程序时，只结束脚本本身是不够的。"""
    with contextlib.suppress(Exception):
        if sys.platform == "win32":
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(process.pid)],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=10,
            )
        else:
            os.killpg(process.pid, signal.SIGKILL)
    with contextlib.suppress(Exception):
        process.kill()


def _run_local(command: str, timeout: float) -> CommandResult:
    """在运行工作台的这台电脑上执行一条命令。

    这是同步函数，由 run_local_command 放到工作线程里去跑。
    Windows 上命令由 cmd 执行，其他系统由 /bin/sh 执行。
    """
    if sys.platform == "win32":
        # 不弹出黑色的命令行窗口
        options = {"creationflags": subprocess.CREATE_NO_WINDOW}
    else:
        # 让命令自成一组进程，超时的时候可以把整组一起结束
        options = {"start_new_session": True}
    try:
        process = subprocess.Popen(
            command,
            shell=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            **options,
        )
    except OSError as exc:
        return CommandResult("error", message=f"命令没能启动：{exc}")

    try:
        stdout, stderr = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        _kill_process_tree(process)
        with contextlib.suppress(Exception):
            process.wait(timeout=5)
        return CommandResult(
            "timeout",
            command_output(exc.stdout, exc.stderr),
            message=f"命令执行超过 {int(timeout)} 秒，已停止等待",
        )

    output = command_output(stdout, stderr)
    if process.returncode == 0:
        return CommandResult("success", output, exit_code=0)
    return CommandResult(
        "failed", output, exit_code=process.returncode, message=f"命令以退出码 {process.returncode} 结束"
    )


async def run_local_command(command: str, timeout: float) -> CommandResult:
    # 放到工作线程里执行：这样不要求事件循环支持子进程（Windows 上的后台服务常用不支持的事件循环）
    return await asyncio.to_thread(_run_local, command, timeout)


# ---------- 工具函数 ----------


def is_running(task_id: int) -> bool:
    return task_id in _running


def truncate_output(text: str) -> str:
    """输出太长时只留末尾。最后的输出通常最有用。"""
    if len(text) <= OUTPUT_LIMIT:
        return text
    return f"……（前面的输出太长，已省略，完整输出共 {len(text)} 字）\n{text[-OUTPUT_LIMIT:]}"


def _format(moment_utc: datetime | None) -> str:
    return to_local(moment_utc).strftime("%m月%d日 %H:%M") if moment_utc else ""


def _read_heartbeat(db: Session) -> datetime | None:
    row = db.get(AppState, HEARTBEAT_KEY)
    if row is None:
        return None
    try:
        return datetime.fromisoformat(row.value)
    except ValueError:
        return None


def _write_heartbeat(db: Session, moment: datetime) -> None:
    row = db.get(AppState, HEARTBEAT_KEY)
    if row is None:
        db.add(AppState(key=HEARTBEAT_KEY, value=moment.isoformat()))
    else:
        row.value = moment.isoformat()


def _missed_reason(previous: datetime | None, now: datetime) -> str:
    """解释一次执行为什么被错过，给用户在弹窗里看。"""
    gap = (now - previous).total_seconds() if previous else None
    if gap is None or gap > SUSPEND_SECONDS:
        last = f"上次检测是 {_format(previous)}，" if previous else ""
        return (
            f"到点时工作台没有在运行（{last}恢复检测是 {_format(now)}）。"
            "这段时间电脑可能关机、休眠，或者后端被关闭。"
        )
    return "这次执行比原定时间晚了 15 分钟以上，按错过处理，没有补跑。"


def _upcoming(task: ScheduledTask, base: datetime, now: datetime) -> datetime:
    """从 base 之后开始算下一次执行时间，一直往后推到晚于 now 为止。中间错过的几轮不补。"""
    schedule = Schedule.of(task)
    cursor = base
    for _ in range(MAX_CATCH_UP_STEPS):
        candidate = to_utc(next_run_time(schedule, to_local(cursor)))
        if candidate > now:
            return candidate
        cursor = candidate
    return to_utc(next_run_time(schedule, datetime.now()))


def _prune(db: Session, task_id: int) -> None:
    """每个任务只保留最近 RUN_KEEP 条执行记录。"""
    kept = db.scalars(
        select(TaskRun.id).where(TaskRun.task_id == task_id).order_by(TaskRun.id.desc()).limit(RUN_KEEP)
    ).all()
    if len(kept) == RUN_KEEP:
        db.execute(delete(TaskRun).where(TaskRun.task_id == task_id, TaskRun.id < kept[-1]))


def missed_count(db: Session) -> dict[int, int]:
    """每个任务还有几条“未执行”没被用户确认。"""
    rows = db.execute(
        select(TaskRun.task_id, func.count())
        .where(TaskRun.status == "missed", TaskRun.acknowledged.is_(False))
        .group_by(TaskRun.task_id)
    ).all()
    return {task_id: count for task_id, count in rows}


def _log_failure(run: asyncio.Task) -> None:
    if not run.cancelled() and run.exception() is not None:
        logger.error("定时任务在后台执行时出错", exc_info=run.exception())


# ---------- 执行 ----------


async def _run_command(target: str, host, command: str, master_key: bytes, timeout: int) -> CommandResult:
    if target == "local":
        return await run_local_command(command, timeout)
    if host is None:
        return CommandResult("error", message="任务关联的主机已被删除，请编辑任务重新选择主机")
    return await run_remote_command(host, command, master_key, timeout)


async def execute_task(
    app, task_id: int, trigger: str, scheduled_for: datetime | None = None
) -> TaskRun | None:
    """执行一次任务并把结果记下来。任务不存在或正在执行时返回 None。

    trigger 是 schedule（到点自动执行）或 manual（手动点击执行）。
    """
    if task_id in _running:
        return None
    _running.add(task_id)
    try:
        with Session(database.engine) as db:
            task = db.get(ScheduledTask, task_id)
            if task is None:
                return None
            run = TaskRun(
                task_id=task.id, trigger=trigger, status="running", scheduled_for=scheduled_for
            )
            db.add(run)
            db.commit()
            run_id = run.id
            # 会话关闭以后还要用这些值去执行命令，所以先读出来
            target, command, timeout = task.target, task.command, task.timeout_seconds
            task_name = task.name
            host = task.host

        started = time.monotonic()
        try:
            result = await _run_command(target, host, command, app.state.master_key, timeout)
        except Exception as exc:
            # 保险：不管执行时出什么错，都要把这次记录写完
            logger.exception("定时任务 %s 执行时出错", task_id)
            result = CommandResult("error", message=f"执行时出错：{exc}")
        finished = utcnow()

        with Session(database.engine) as db:
            run = db.get(TaskRun, run_id)
            if run is not None:
                run.status = result.status
                run.finished_at = finished
                run.duration_ms = int((time.monotonic() - started) * 1000)
                run.exit_code = result.exit_code
                run.output = truncate_output(result.output)
                run.message = result.message[:255]
            task = db.get(ScheduledTask, task_id)
            if task is not None:
                task.last_run_at = finished
                task.last_status = result.status
                task.last_message = result.message[:255]
                if trigger == "manual":
                    # 用户手动执行过，之前错过的记录就不用再提醒了
                    db.execute(
                        update(TaskRun)
                        .where(
                            TaskRun.task_id == task.id,
                            TaskRun.status == "missed",
                            TaskRun.acknowledged.is_(False),
                        )
                        .values(acknowledged=True)
                    )
                _prune(db, task.id)
            db.commit()
            # 失败的结果也写一份到工作台运行日志（成功的不写，免得每分钟跑的任务刷屏）
            if result.status in BAD_STATUSES:
                logger.warning(
                    "定时任务「%s」%s：%s",
                    task_name,
                    _FAILURE_TEXT.get(result.status, "执行失败"),
                    result.message or "没有更多说明",
                )
            if run is None:
                return None
            db.refresh(run)
            return run
    finally:
        _running.discard(task_id)


# ---------- 检查到期任务 ----------


async def process_due(app, *, wait: bool = False) -> list[TaskRun | None]:
    """检查到期的任务：错过太久的记一笔“未执行”，其余的开始执行。

    wait=True 时等这些任务都执行完再返回（测试用）；平时不等，让它们在后台跑。
    """
    now = utcnow()
    plan: list[tuple[int, datetime]] = []
    with Session(database.engine) as db:
        previous = _read_heartbeat(db)
        due = db.scalars(
            select(ScheduledTask)
            .where(
                ScheduledTask.enabled.is_(True),
                ScheduledTask.next_run_at.is_not(None),
                ScheduledTask.next_run_at <= now,
            )
            .order_by(ScheduledTask.next_run_at)
        ).all()
        for task in due:
            scheduled_for = task.next_run_at
            # 先把下次执行时间往后推，免得执行期间又被检查到、重复触发
            task.next_run_at = _upcoming(task, scheduled_for, now)
            if (now - scheduled_for).total_seconds() > GRACE_SECONDS:
                db.add(
                    TaskRun(
                        task_id=task.id,
                        trigger="schedule",
                        status="missed",
                        scheduled_for=scheduled_for,
                        # 错过的执行从来没有开始过
                        started_at=None,
                        finished_at=now,
                        message=_missed_reason(previous, now),
                    )
                )
            else:
                plan.append((task.id, scheduled_for))
        _write_heartbeat(db, now)
        db.commit()

    runs = [asyncio.create_task(execute_task(app, task_id, "schedule", when)) for task_id, when in plan]
    if wait:
        return list(await asyncio.gather(*runs))
    for run in runs:
        run.add_done_callback(_log_failure)
    return []


async def reconcile(app) -> int:
    """服务启动时调用：处理上次留下的记录，返回有几条“未执行”还等用户确认。"""
    now = utcnow()
    with Session(database.engine) as db:
        # 上次执行到一半工作台就被关掉的记录：结果已经无从得知，标成出错
        db.execute(
            update(TaskRun)
            .where(TaskRun.status == "running")
            .values(status="error", finished_at=now, message="工作台在执行过程中被关闭，这次的结果未知")
        )
        db.commit()
    await process_due(app)
    with Session(database.engine) as db:
        count = db.scalar(
            select(func.count()).select_from(TaskRun).where(
                TaskRun.status == "missed", TaskRun.acknowledged.is_(False)
            )
        )
    if count:
        logger.warning("有 %s 次定时任务到点时工作台没有运行，登录后会弹窗提醒", count)
    return count or 0


async def _loop(app) -> None:
    while True:
        try:
            await process_due(app)
        except Exception:
            logger.exception("检查到期的定时任务时出错")
        await asyncio.sleep(CHECK_INTERVAL)


async def start(app) -> asyncio.Task:
    """启动调度：先处理上次留下的记录，然后在后台定期检查。"""
    await reconcile(app)
    return asyncio.create_task(_loop(app))


async def stop(task: asyncio.Task | None) -> None:
    if task is None:
        return
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task
