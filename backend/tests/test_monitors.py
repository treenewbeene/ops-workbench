"""网络监测的端到端测试：增删改查、立即检测、连续失败判定、到期调度、历史记录与清理。"""

import asyncio
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import database, netmon
from app.models import NetCheck, NetMonitor, utcnow
from app.netprobe import PingResult
from app.routers import monitors as monitors_router
from test_api import log_actions, login, ready_client

FAKE_OK = PingResult(True, latency_ms=7)
FAKE_FAIL = PingResult(False, message="请求超时，对方没有响应")


def add_monitor(client, **overrides):
    payload = {
        "name": "本机",
        "target": "127.0.0.1",
        "interval_seconds": 60,
        "timeout_seconds": 3,
    }
    payload.update(overrides)
    response = client.post("/api/monitors", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def fake_ping(result):
    """造一个假的 ping_once，返回固定的结果，记录被调用了几次。"""
    calls = []

    async def _ping(target, timeout):
        calls.append((target, timeout))
        return result

    _ping.calls = calls
    return _ping


def check_now(client, monitor_id):
    response = client.post(f"/api/monitors/{monitor_id}/check")
    assert response.status_code == 200, response.text
    return response.json()


def tick(app):
    return asyncio.run(netmon.run_due(app, wait=True))


def set_next_check(monitor_id, moment):
    with Session(database.engine) as db:
        db.get(NetMonitor, monitor_id).next_check_at = moment
        db.commit()


# ---------- 登录与校验 ----------


def test_monitors_require_login(client):
    assert client.get("/api/monitors").status_code == 401
    assert login(client).status_code == 200
    # 还在用初始密码时不让用
    assert client.get("/api/monitors").status_code == 403


def test_monitor_crud_and_validation(client):
    ready_client(client)
    monitor = add_monitor(client, name="  本机  ", target=" 127.0.0.1 ", notes="家里的电脑")
    assert monitor["name"] == "本机" and monitor["target"] == "127.0.0.1"
    assert monitor["kind"] == "ping"
    assert monitor["status"] == "unknown"
    assert monitor["consecutive_failures"] == 0
    assert monitor["enabled"] is True
    # 新建后会马上安排检测
    assert monitor["next_check_at"] is not None

    base = {"name": "测试", "target": "127.0.0.1"}

    def rejected(**changes):
        response = client.post("/api/monitors", json=dict(base, **changes))
        assert response.status_code in (400, 422), response.text
        return response.json()["detail"]

    assert "名称" in rejected(name="   ")
    assert "地址" in rejected(target="   ")
    assert "空格" in rejected(target="127.0.0.1 80")
    assert "格式" in rejected(target="-t")
    assert "格式" in rejected(target="192.168.1.1;rm")
    assert "格式" in rejected(target="192.168.1.1/24")
    # 间隔 10 秒到 24 小时，超时 1 到 30 秒
    rejected(interval_seconds=5)
    rejected(interval_seconds=90000)
    rejected(timeout_seconds=0)
    rejected(timeout_seconds=31)
    # 域名、带连字符的域名可以用
    assert add_monitor(client, name="域名", target="my-server.example.com")["target"] == "my-server.example.com"

    # 列表里有两条
    listed = client.get("/api/monitors").json()
    assert [item["name"] for item in listed] == ["本机", "域名"]

    # 改名、改间隔：马上按新的间隔重新安排
    updated = client.put(
        f"/api/monitors/{monitor['id']}", json={"name": "新名字", "interval_seconds": 300}
    ).json()
    assert updated["name"] == "新名字" and updated["interval_seconds"] == 300
    assert updated["next_check_at"] is not None

    # 停用后不再安排检测，重新启用时马上安排
    disabled = client.put(f"/api/monitors/{monitor['id']}", json={"enabled": False}).json()
    assert disabled["enabled"] is False and disabled["next_check_at"] is None
    enabled = client.put(f"/api/monitors/{monitor['id']}", json={"enabled": True}).json()
    assert enabled["enabled"] is True and enabled["next_check_at"] is not None

    assert client.put("/api/monitors/999", json={"name": "x"}).status_code == 404
    assert {"monitor.create", "monitor.update"} <= set(log_actions(client))
    assert client.delete(f"/api/monitors/{monitor['id']}").status_code == 200
    assert client.get(f"/api/monitors/{monitor['id']}").status_code == 404
    assert "monitor.delete" in log_actions(client)


# ---------- 立即检测与状态判定 ----------


def test_check_up_then_three_failures_then_recover(client, monkeypatch):
    ready_client(client)
    monitor = add_monitor(client)

    # 真的 ping 一次 127.0.0.1，应该通
    result = check_now(client, monitor["id"])
    assert result["ok"] is True
    assert result["latency_ms"] is None or result["latency_ms"] >= 1
    assert result["message"] == ""
    current = client.get(f"/api/monitors/{monitor['id']}").json()
    assert current["status"] == "up"
    assert current["consecutive_failures"] == 0
    assert current["last_ok_at"] is not None
    assert current["last_checked_at"] is not None

    # 接下来网络出问题了：失败 1 次、2 次时还不算“不通”，第 3 次才算
    failing = fake_ping(FAKE_FAIL)
    monkeypatch.setattr(netmon, "ping_once", failing)
    for attempt in (1, 2):
        result = check_now(client, monitor["id"])
        assert result["ok"] is False and result["message"] == "请求超时，对方没有响应"
        current = client.get(f"/api/monitors/{monitor['id']}").json()
        assert current["status"] == "up"
        assert current["consecutive_failures"] == attempt
        assert current["last_message"] == "请求超时，对方没有响应"
        assert current["last_latency_ms"] is None
        # 首页还不算“不通”
        assert client.get("/api/overview").json()["monitors_down"] == []

    check_now(client, monitor["id"])
    current = client.get(f"/api/monitors/{monitor['id']}").json()
    assert current["status"] == "down"
    assert current["consecutive_failures"] == 3
    overview = client.get("/api/overview").json()
    assert overview["monitor_count"] == 1
    assert [item["id"] for item in overview["monitors_down"]] == [monitor["id"]]

    # 成功一次就马上恢复
    monkeypatch.setattr(netmon, "ping_once", fake_ping(FAKE_OK))
    result = check_now(client, monitor["id"])
    assert result["ok"] is True and result["latency_ms"] == 7
    current = client.get(f"/api/monitors/{monitor['id']}").json()
    assert current["status"] == "up"
    assert current["consecutive_failures"] == 0
    assert current["last_latency_ms"] == 7
    assert current["last_message"] == ""
    assert client.get("/api/overview").json()["monitors_down"] == []

    assert "monitor.check" in log_actions(client)


def test_new_monitor_stays_unknown_until_three_failures(client, monkeypatch):
    ready_client(client)
    failing = fake_ping(FAKE_FAIL)
    monkeypatch.setattr(netmon, "ping_once", failing)
    monitor = add_monitor(client, name="坏地址", target="192.0.2.1")

    for attempt in (1, 2):
        check_now(client, monitor["id"])
        current = client.get(f"/api/monitors/{monitor['id']}").json()
        # 还没确定到底是自己配置错了还是偶然抖动，先保持“未检测”
        assert current["status"] == "unknown"
        assert current["consecutive_failures"] == attempt

    check_now(client, monitor["id"])
    assert client.get(f"/api/monitors/{monitor['id']}").json()["status"] == "down"
    # 确实是用目标地址和超时时间调的 ping
    assert failing.calls[0] == ("192.0.2.1", 3)


# ---------- 到期调度 ----------


def test_run_due_checks_and_advances(client, monkeypatch):
    ready_client(client)
    fake = fake_ping(FAKE_OK)
    monkeypatch.setattr(netmon, "ping_once", fake)
    monitor = add_monitor(client, interval_seconds=60)

    # 新建时安排的是“现在”，一次调度就会检测
    checks = tick(client.app)
    assert len(checks) == 1 and checks[0].ok is True
    current = client.get(f"/api/monitors/{monitor['id']}").json()
    assert current["status"] == "up" and current["last_latency_ms"] == 7
    # 下次时间推到了 60 秒后，紧接着再调度一次不会重复检测
    assert current["next_check_at"] is not None
    assert tick(client.app) == []
    assert len(fake.calls) == 1

    # 时间到了（把下次检测时间改到过去）才会再测
    set_next_check(monitor["id"], utcnow() - timedelta(seconds=1))
    checks = tick(client.app)
    assert len(checks) == 1
    assert len(fake.calls) == 2

    # 没到期的不测
    set_next_check(monitor["id"], utcnow() + timedelta(seconds=300))
    assert tick(client.app) == []
    assert len(fake.calls) == 2


def test_disabled_monitor_is_never_checked(client, monkeypatch):
    ready_client(client)
    fake = fake_ping(FAKE_OK)
    monkeypatch.setattr(netmon, "ping_once", fake)
    monitor = add_monitor(client, enabled=False)
    assert monitor["next_check_at"] is None

    # 就算数据库里有个过去的时间，停用的也不测
    set_next_check(monitor["id"], utcnow() - timedelta(minutes=5))
    assert tick(client.app) == []
    assert len(fake.calls) == 0
    with Session(database.engine) as db:
        count = db.scalar(select(func.count()).select_from(NetCheck).where(NetCheck.monitor_id == monitor["id"]))
    assert count == 0


# ---------- 历史记录 ----------


def test_history_statistics_and_time_range(client):
    ready_client(client)
    monitor = add_monitor(client)
    now = utcnow()
    with Session(database.engine) as db:
        db.add_all(
            [
                NetCheck(monitor_id=monitor["id"], checked_at=now - timedelta(hours=3), ok=True, latency_ms=10),
                NetCheck(monitor_id=monitor["id"], checked_at=now - timedelta(hours=2), ok=False, message="请求超时，对方没有响应"),
                NetCheck(monitor_id=monitor["id"], checked_at=now - timedelta(hours=1), ok=True, latency_ms=30),
                NetCheck(monitor_id=monitor["id"], checked_at=now - timedelta(minutes=10), ok=True, latency_ms=None),
            ]
        )
        db.commit()

    history = client.get(f"/api/monitors/{monitor['id']}/checks", params={"hours": 24}).json()
    assert history["hours"] == 24
    assert history["total"] == 4
    assert history["ok_count"] == 3 and history["fail_count"] == 1
    assert history["avg_latency_ms"] == 20.0
    assert history["max_latency_ms"] == 30
    # 按时间从早到晚
    times = [item["checked_at"] for item in history["items"]]
    assert times == sorted(times)
    assert [item["ok"] for item in history["items"]] == [True, False, True, True]
    assert history["items"][1]["message"] == "请求超时，对方没有响应"
    assert history["items"][3]["latency_ms"] is None

    # 只看最近 1 小时：只有 10 分钟前那一条
    recent = client.get(f"/api/monitors/{monitor['id']}/checks", params={"hours": 1}).json()
    assert recent["total"] == 1 and recent["items"][0]["latency_ms"] is None
    assert recent["avg_latency_ms"] is None and recent["max_latency_ms"] is None

    # 没有记录时
    empty = add_monitor(client, name="空的", target="10.0.0.1")
    history = client.get(f"/api/monitors/{empty['id']}/checks").json()
    assert history["hours"] == 24 and history["total"] == 0 and history["items"] == []
    assert history["avg_latency_ms"] is None

    # 参数范围和不存在监测项
    assert client.get(f"/api/monitors/{monitor['id']}/checks", params={"hours": 0}).status_code == 422
    assert client.get(f"/api/monitors/{monitor['id']}/checks", params={"hours": 169}).status_code == 422
    assert client.get("/api/monitors/999/checks").status_code == 404


def test_history_downsampling_keeps_failures(client, monkeypatch):
    ready_client(client)
    monkeypatch.setattr(monitors_router, "MAX_POINTS", 10)
    monitor = add_monitor(client)
    now = utcnow()
    with Session(database.engine) as db:
        for index in range(40):
            ok = index % 8 != 0  # 第 0、8、16、24、32 条是失败的，共 5 条
            db.add(
                NetCheck(
                    monitor_id=monitor["id"],
                    checked_at=now - timedelta(minutes=50 - index),
                    ok=ok,
                    latency_ms=5 if ok else None,
                    message="" if ok else "请求超时，对方没有响应",
                )
            )
        db.commit()

    history = client.get(f"/api/monitors/{monitor['id']}/checks", params={"hours": 24}).json()
    # 统计数字还是用全部 40 条算的
    assert history["total"] == 40 and history["ok_count"] == 35 and history["fail_count"] == 5
    # 画图的点做了抽样，但失败的点一个不少
    items = history["items"]
    assert len(items) < 40
    assert sum(1 for item in items if not item["ok"]) == 5
    times = [item["checked_at"] for item in items]
    assert times == sorted(times)


def test_old_checks_are_pruned_and_delete_cascades(client, monkeypatch):
    ready_client(client)
    monkeypatch.setattr(netmon, "ping_once", fake_ping(FAKE_OK))
    monitor = add_monitor(client)
    now = utcnow()
    with Session(database.engine) as db:
        db.add(NetCheck(monitor_id=monitor["id"], checked_at=now - timedelta(days=8), ok=True, latency_ms=5))
        db.add(NetCheck(monitor_id=monitor["id"], checked_at=now - timedelta(days=6), ok=True, latency_ms=6))
        db.commit()

    # 检测一次会顺手删掉 7 天前的记录
    assert asyncio.run(netmon.check_monitor(client.app, monitor["id"])) is not None
    history = client.get(f"/api/monitors/{monitor['id']}/checks", params={"hours": 168}).json()
    assert history["total"] == 2  # 6 天前那条 + 刚检测的
    assert all(item["latency_ms"] in (6, 7) for item in history["items"])

    # 记录太多时只留最近的
    monkeypatch.setattr(netmon, "MAX_CHECKS_PER_MONITOR", 5)
    with Session(database.engine) as db:
        db.add_all(NetCheck(monitor_id=monitor["id"], checked_at=now, ok=True, latency_ms=1) for _ in range(10))
        db.commit()
    asyncio.run(netmon.check_monitor(client.app, monitor["id"]))
    with Session(database.engine) as db:
        count = db.scalar(select(func.count()).select_from(NetCheck).where(NetCheck.monitor_id == monitor["id"]))
    assert count == 5

    # 定时清理所有 7 天前的记录
    with Session(database.engine) as db:
        db.add(NetCheck(monitor_id=monitor["id"], checked_at=now - timedelta(days=9), ok=True, latency_ms=9))
        db.commit()
        netmon.prune_all_checks(db)
        db.commit()
        old = db.scalar(
            select(func.count()).select_from(NetCheck).where(
                NetCheck.monitor_id == monitor["id"], NetCheck.checked_at < now - timedelta(days=7)
            )
        )
    assert old == 0

    # 删除监测项，它的检测记录跟着删
    assert client.delete(f"/api/monitors/{monitor['id']}").status_code == 200
    with Session(database.engine) as db:
        left = db.scalar(select(func.count()).select_from(NetCheck).where(NetCheck.monitor_id == monitor["id"]))
    assert left == 0
