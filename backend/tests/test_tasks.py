"""定时任务的端到端测试：本机和远程（模拟 SSH 服务）两种执行方式、调度、错过后的提醒与补跑。"""

import asyncio
import sys
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import database, scheduler
from app.models import AppState, ScheduledTask, TaskRun, utcnow
from app.schedule import to_local
from test_api import add_host, log_actions, login, ready_client

# 各平台都能跑的“睡四秒左右”命令：Windows 上用 ping 代替 sleep
SLEEP = "ping -n 5 127.0.0.1 >nul" if sys.platform == "win32" else "sleep 4"


# ---------- 辅助函数 ----------


def add_task(client, **overrides):
    """新建一个在本机执行的任务，默认每天 03:30 执行 echo local-ok。"""
    payload = {
        "name": "测试任务",
        "target": "local",
        "command": "echo local-ok",
        "schedule_kind": "daily",
        "at_time": "03:30",
    }
    payload.update(overrides)
    response = client.post("/api/tasks", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def run_now(client, task_id):
    response = client.post(f"/api/tasks/{task_id}/run")
    assert response.status_code == 200, response.text
    return response.json()


def tick(app):
    """在测试线程里跑一次调度器的“检查到期任务”，等它启动的执行都结束。"""
    return asyncio.run(scheduler.process_due(app, wait=True))


def set_next_run(task_id, moment):
    """直接改数据库里的“下次执行时间”，模拟到了或者错过了执行时间。"""
    with Session(database.engine) as db:
        db.get(ScheduledTask, task_id).next_run_at = moment
        db.commit()


def moment(value):
    """接口返回的时间（带时区的 UTC）→ 不带时区的 UTC，和数据库里的格式一致。"""
    return datetime.fromisoformat(value).astimezone(timezone.utc).replace(tzinfo=None)


# ---------- 登录与校验 ----------


def test_tasks_require_login(client):
    assert client.get("/api/tasks").status_code == 401
    assert login(client).status_code == 200
    # 还在用初始密码时不让用
    assert client.get("/api/tasks").status_code == 403


def test_task_validation(client):
    ready_client(client)
    base = {"name": "测试任务", "target": "local", "command": "echo hi"}

    def rejected(**changes):
        response = client.post("/api/tasks", json=dict(base, **changes))
        assert response.status_code in (400, 422), response.text
        return response.json()["detail"]

    # 默认的周期是“每隔 N 分钟”，但没填 N
    assert "每隔" in rejected()
    assert "几点几分" in rejected(schedule_kind="daily")
    assert "星期几" in rejected(schedule_kind="weekly", at_time="03:30")
    assert "Cron" in rejected(schedule_kind="cron", cron="not a cron")
    assert "Cron" in rejected(schedule_kind="cron", cron="0 0 0 * * *")
    assert "主机" in rejected(target="host")
    assert "主机" in rejected(target="host", host_id=999)
    assert "名称" in rejected(name="   ", schedule_kind="interval", interval_minutes=10)
    assert "命令" in rejected(command="   ", schedule_kind="interval", interval_minutes=10)

    # 选了主机但要在本机执行：主机一栏会被忽略
    task = add_task(client, target="local", host_id=123)
    assert task["host_id"] is None and task["host_name"] is None
    assert task["schedule_text"] == "每天 03:30"


# ---------- 立即执行 ----------


def test_local_task_run_now(client):
    ready_client(client)
    task = add_task(client, command="echo local-ok")
    run = run_now(client, task["id"])
    assert run["status"] == "success"
    assert run["exit_code"] == 0
    assert run["trigger"] == "manual"
    assert "local-ok" in run["output"]
    assert run["started_at"] and run["finished_at"]
    assert run["duration_ms"] >= 0

    # 退出码不是 0 算失败，并记下退出码
    failing = add_task(client, name="会失败", command="exit 3")
    run = run_now(client, failing["id"])
    assert run["status"] == "failed"
    assert run["exit_code"] == 3
    assert "退出码 3" in run["message"]

    # 超过限定的时间还没结束：不再等，记为超时
    started = time.monotonic()
    slow = add_task(client, name="很慢", command=SLEEP, timeout_seconds=2)
    run = run_now(client, slow["id"])
    assert run["status"] == "timeout"
    assert run["exit_code"] is None
    assert "超过 2 秒" in run["message"]
    assert time.monotonic() - started < 3.5

    # 任务列表里能看到最近一次的结果
    listed = {item["id"]: item for item in client.get("/api/tasks").json()}
    assert listed[task["id"]]["last_status"] == "success"
    assert listed[slow["id"]]["last_status"] == "timeout"


def test_remote_task_run_now(client, ssh_server):
    ready_client(client)
    host = add_host(
        client, port=ssh_server.port, username=ssh_server.username, password=ssh_server.password
    )
    remote = {"target": "host", "host_id": host["id"]}

    task = add_task(client, name="远程任务", command="echo remote-ok", **remote)
    run = run_now(client, task["id"])
    assert run["status"] == "success", run
    assert "remote-ok" in run["output"]

    failing = add_task(client, name="远程失败", command="exit 7", **remote)
    run = run_now(client, failing["id"])
    assert run["status"] == "failed"
    assert run["exit_code"] == 7

    slow = add_task(client, name="远程超时", command=SLEEP, timeout_seconds=2, **remote)
    run = run_now(client, slow["id"])
    assert run["status"] == "timeout"

    # 凭据不对：连都连不上，记为出错，原因要说清楚
    wrong = add_host(
        client, name="密码不对", port=ssh_server.port, username=ssh_server.username, password="wrong-password"
    )
    task = add_task(client, name="连不上", command="echo hi", target="host", host_id=wrong["id"])
    run = run_now(client, task["id"])
    assert run["status"] == "error"
    assert "用户名或密码" in run["message"]

    # 删除主机：它上面的任务被停用，再手动执行会得到明确的原因
    message = client.delete(f"/api/hosts/{host['id']}").json()["message"]
    assert message.endswith("3 个定时任务已停用")
    listed = {item["id"]: item for item in client.get("/api/tasks").json()}
    for item in (failing, slow):
        assert listed[item["id"]]["enabled"] is False
        assert listed[item["id"]]["next_run_at"] is None
        assert listed[item["id"]]["host_name"] is None
    run = run_now(client, failing["id"])
    assert run["status"] == "error"
    assert "主机已被删除" in run["message"]


def test_same_task_never_runs_twice(client):
    ready_client(client)
    task = add_task(client, command=SLEEP, timeout_seconds=30)

    async def scenario():
        first = asyncio.create_task(scheduler.execute_task(client.app, task["id"], "manual"))
        await asyncio.sleep(0.5)  # 等第一次开始执行
        second = await scheduler.execute_task(client.app, task["id"], "manual")
        return await first, second

    first, second = asyncio.run(scenario())
    assert first.status == "success"
    assert second is None
    assert client.get(f"/api/tasks/{task['id']}/runs").json()["total"] == 1


# ---------- 周期预览、启用停用、记录 ----------


def test_schedule_preview_and_next_run(client):
    ready_client(client)
    preview = client.get("/api/schedule/preview", params={"schedule_kind": "daily", "at_time": "03:30"})
    assert preview.status_code == 200, preview.text
    # 时间要带时区标记，浏览器才能正确换算成本地时间
    assert preview.json()[0].endswith(("Z", "+00:00")), preview.json()[0]
    local_times = [to_local(moment(value)) for value in preview.json()]
    assert len(local_times) == 5
    assert local_times == sorted(local_times)
    assert {(item.hour, item.minute) for item in local_times} == {(3, 30)}
    # 每天一次，依次差一天
    assert [later.date() - earlier.date() for earlier, later in zip(local_times, local_times[1:])] == [
        timedelta(days=1)
    ] * 4
    assert client.get("/api/schedule/preview", params={"schedule_kind": "cron", "cron": "bad"}).status_code == 400

    # 时间写成 3:5 也能存，存下来统一成 03:05
    task = add_task(client, at_time="3:5")
    assert task["at_time"] == "03:05"
    assert task["schedule_text"] == "每天 03:05"
    first = to_local(moment(task["next_run_at"]))
    assert (first.hour, first.minute) == (3, 5)
    assert first > datetime.now()

    # 停用后没有下次执行时间，重新启用时再算
    task = client.put(f"/api/tasks/{task['id']}", json={"enabled": False}).json()
    assert task["enabled"] is False
    assert task["next_run_at"] is None
    task = client.put(f"/api/tasks/{task['id']}", json={"enabled": True}).json()
    assert task["next_run_at"]

    # 只改名字不影响周期；改了周期才重新算
    renamed = client.put(f"/api/tasks/{task['id']}", json={"name": "新名字"}).json()
    assert renamed["name"] == "新名字"
    assert renamed["next_run_at"] == task["next_run_at"]
    changed = client.put(
        f"/api/tasks/{task['id']}", json={"schedule_kind": "interval", "interval_minutes": 10}
    ).json()
    assert changed["schedule_text"] == "每隔 10 分钟"
    assert changed["at_time"] is None
    assert changed["next_run_at"] != task["next_run_at"]


def test_run_history_output_and_audit(client):
    ready_client(client)
    task = add_task(client, command="echo history-line")
    first = run_now(client, task["id"])
    second = run_now(client, task["id"])

    page = client.get(f"/api/tasks/{task['id']}/runs").json()
    assert page["total"] == 2
    # 最新的在前；列表里不带输出，要看输出再按记录 id 取
    assert [item["id"] for item in page["items"]] == [second["id"], first["id"]]
    assert page["items"][0]["has_output"] is True
    assert "output" not in page["items"][0]
    assert "history-line" in client.get(f"/api/task-runs/{first['id']}").json()["output"]
    assert client.get("/api/task-runs/9999").status_code == 404

    assert {"task.create", "task.run"} <= set(log_actions(client))

    # 删除任务，它的执行记录也跟着删
    assert client.delete(f"/api/tasks/{task['id']}").status_code == 200
    assert client.get(f"/api/tasks/{task['id']}").status_code == 404
    with Session(database.engine) as db:
        left = db.scalar(select(func.count()).select_from(TaskRun).where(TaskRun.task_id == task["id"]))
    assert left == 0
    assert "task.delete" in log_actions(client)


def test_old_runs_are_pruned(client):
    ready_client(client)
    task = add_task(client)
    with Session(database.engine) as db:
        db.add_all(
            TaskRun(task_id=task["id"], trigger="manual", status="success", finished_at=utcnow())
            for _ in range(scheduler.RUN_KEEP + 5)
        )
        db.commit()
        scheduler._prune(db, task["id"])
        db.commit()
    assert client.get(f"/api/tasks/{task['id']}/runs").json()["total"] == scheduler.RUN_KEEP


# ---------- 调度 ----------


def test_scheduler_runs_due_task(client):
    ready_client(client)
    task = add_task(client, schedule_kind="interval", interval_minutes=30, command="echo scheduled-ok")
    # 把下次执行时间改到“五秒前”，模拟已经到了执行时间
    due = utcnow() - timedelta(seconds=5)
    set_next_run(task["id"], due)

    runs = tick(client.app)
    assert len(runs) == 1
    assert runs[0].status == "success"
    assert "scheduled-ok" in runs[0].output
    assert runs[0].scheduled_for == due

    listed = client.get(f"/api/tasks/{task['id']}").json()
    assert listed["last_status"] == "success"
    # 下一次是“原定时间 + 30 分钟”，不受实际晚了五秒才执行的影响
    assert moment(listed["next_run_at"]) - due == timedelta(minutes=30)
    # 定时触发的执行有执行记录，但不写进操作记录
    assert client.get(f"/api/tasks/{task['id']}/runs").json()["total"] == 1
    assert "task.run" not in log_actions(client)


def test_missed_run_is_recorded_then_caught_up(client):
    ready_client(client)
    task = add_task(client, command="echo catch-up-ok")
    # 假装工作台两天前最后一次检测，之后就关机了；任务的原定时间落在那之后
    now = utcnow()
    was_due = now - timedelta(hours=20)
    set_next_run(task["id"], was_due)
    with Session(database.engine) as db:
        db.add(AppState(key=scheduler.HEARTBEAT_KEY, value=(now - timedelta(days=2)).isoformat()))
        db.commit()

    # 服务启动时的检查：不执行，记一笔“未执行”
    assert asyncio.run(scheduler.reconcile(client.app)) == 1
    assert client.get(f"/api/tasks/{task['id']}/runs").json()["total"] == 1

    missed = client.get("/api/tasks/missed").json()
    assert len(missed) == 1
    item = missed[0]
    assert item["task_id"] == task["id"]
    assert item["task_name"] == "测试任务"
    assert item["target"] == "local"
    assert item["status"] == "missed"
    assert moment(item["scheduled_for"]) == was_due
    assert "工作台没有在运行" in item["message"]
    assert "上次检测" in item["message"]

    # 任务列表和首页都会提示它需要留意
    assert client.get(f"/api/tasks/{task['id']}").json()["missed_count"] == 1
    overview = client.get("/api/overview").json()
    assert overview["task_count"] == 1
    assert [entry["id"] for entry in overview["task_attention"]] == [task["id"]]

    # 用户选择“立即补跑”：这次执行了，错过的记录自动算已确认
    run = run_now(client, task["id"])
    assert run["status"] == "success"
    assert "catch-up-ok" in run["output"]
    assert client.get("/api/tasks/missed").json() == []
    listed = client.get(f"/api/tasks/{task['id']}").json()
    assert listed["missed_count"] == 0
    # 错过的那次没有补，下次执行时间已经推到了将来
    assert moment(listed["next_run_at"]) > datetime.now(timezone.utc).replace(tzinfo=None)

    # 再错过一次，这次用户选择“知道了”
    set_next_run(task["id"], utcnow() - timedelta(hours=1))
    assert asyncio.run(scheduler.reconcile(client.app)) == 1
    item = client.get("/api/tasks/missed").json()[0]
    assert "15 分钟" in item["message"]
    assert client.post("/api/tasks/missed/ack", json={"run_ids": [item["id"]]}).status_code == 200
    assert client.get("/api/tasks/missed").json() == []
    assert client.get(f"/api/tasks/{task['id']}").json()["missed_count"] == 0
    assert client.get("/api/overview").json()["task_attention"] == []


def test_stale_running_record_is_closed_at_startup(client):
    ready_client(client)
    task = add_task(client)
    # 上次执行到一半，工作台就被关掉了
    with Session(database.engine) as db:
        db.add(TaskRun(task_id=task["id"], trigger="schedule", status="running", scheduled_for=utcnow()))
        db.commit()

    asyncio.run(scheduler.reconcile(client.app))
    run = client.get(f"/api/tasks/{task['id']}/runs").json()["items"][0]
    assert run["status"] == "error"
    assert "工作台在执行过程中被关闭" in run["message"]


def test_overview_lists_failing_tasks(client):
    ready_client(client)
    failing = add_task(client, name="会失败", command="exit 1")
    assert client.get("/api/overview").json()["task_attention"] == []

    run_now(client, failing["id"])
    overview = client.get("/api/overview").json()
    assert overview["task_count"] == 1
    assert [task["id"] for task in overview["task_attention"]] == [failing["id"]]

    # 改好以后执行成功，就不再提示
    client.put(f"/api/tasks/{failing['id']}", json={"command": "echo fine"})
    assert run_now(client, failing["id"])["status"] == "success"
    assert client.get("/api/overview").json()["task_attention"] == []
