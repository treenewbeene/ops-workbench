"""日志管理的测试：远程主机日志的目录浏览和读取（模拟 SSH 的只读 SFTP）、工作台运行日志。"""

import asyncio
import logging

import asyncssh
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import database, logfiles, netmon, scheduler
from app.logfiles import LogFileError, normalize_path, parent_path, tail_app_log
from app.models import OperationLog
from app.ssh import CommandResult
from test_api import add_host, log_actions, login, ready_client

READ_LIMIT = logfiles.READ_LIMIT


def host_for_mock(client, ssh_server):
    return add_host(
        client, port=ssh_server.port, username=ssh_server.username, password=ssh_server.password
    )


def browse(client, host_id, path):
    return client.get("/api/host-logs/browse", params={"host_id": host_id, "path": path})


def tail(client, host_id, path, **params):
    return client.get("/api/host-logs/tail", params={"host_id": host_id, "path": path, **params})


def app_logs(client, **params):
    return client.get("/api/app-logs", params=params)


# ---------- 路径处理（纯函数） ----------


def test_normalize_and_parent_path():
    assert normalize_path("/var/log/") == "/var/log"
    assert normalize_path("/var//log") == "/var/log"
    assert normalize_path("\\var\\log") == "/var/log"
    assert normalize_path("C:\\Windows\\Logs") == "C:/Windows/Logs"
    assert normalize_path("C:") == "C:/"
    assert normalize_path("/") == "/"
    assert parent_path("/var/log") == "/var"
    assert parent_path("/var") == "/"
    assert parent_path("/") is None
    assert parent_path("C:/Users/admin") == "C:/Users"
    assert parent_path("C:/Users") == "C:/"
    assert parent_path("C:/") is None

    for bad in ("", "   ", "var/log", "logs/app.log", "./app.log"):
        with pytest.raises(LogFileError):
            normalize_path(bad)


# ---------- 登录与权限 ----------


def test_log_files_require_login(client, ssh_server):
    assert client.get("/api/app-logs").status_code == 401
    assert browse(client, 1, "/var/log").status_code == 401
    assert login(client).status_code == 200
    # 还在用初始密码时不让看
    assert client.get("/api/app-logs").status_code == 403
    assert browse(client, 1, "/var/log").status_code == 403


# ---------- 模拟主机的 SFTP 只能读 ----------


def test_mock_sftp_is_read_only(ssh_server, tmp_path):
    existing = tmp_path / "keep.txt"
    existing.write_text("hello", encoding="utf-8")

    async def attempt():
        conn = await asyncssh.connect(
            "127.0.0.1", ssh_server.port, username=ssh_server.username, password=ssh_server.password,
            known_hosts=None,
        )
        try:
            async with conn.start_sftp_client() as sftp:
                # 新建文件 / 写入
                with pytest.raises(asyncssh.SFTPPermissionDenied):
                    async with sftp.open((tmp_path / "new.txt").as_posix(), "wb") as handle:
                        await handle.write(b"x")
                # 追加写入已有文件
                with pytest.raises(asyncssh.SFTPPermissionDenied):
                    async with sftp.open(existing.as_posix(), "ab") as handle:
                        await handle.write(b"x")
                # 删除、建目录也不行
                with pytest.raises(asyncssh.SFTPPermissionDenied):
                    await sftp.remove(existing.as_posix())
                with pytest.raises(asyncssh.SFTPPermissionDenied):
                    await sftp.mkdir((tmp_path / "dir").as_posix())
        finally:
            conn.close()
            await conn.wait_closed()

    asyncio.run(attempt())
    assert existing.read_text(encoding="utf-8") == "hello"


# ---------- 浏览目录 ----------


def test_browse_directories(client, ssh_server, tmp_path):
    ready_client(client)
    host = host_for_mock(client, ssh_server)
    # 单独建一个目录，免得和测试数据目录（tmp_path/data）混在一起
    base_dir = tmp_path / "logs"
    base_dir.mkdir()
    (base_dir / "nginx").mkdir()
    (base_dir / "app.log").write_text("hello\n", encoding="utf-8")
    (base_dir / "old.txt").write_text("old\n", encoding="utf-8")
    base = base_dir.as_posix()

    response = browse(client, host["id"], base)
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["path"] == base
    assert data["parent"] == parent_path(base)
    assert data["truncated"] is False and data["total"] == 3
    names = [(entry["name"], entry["is_dir"]) for entry in data["entries"]]
    # 文件夹排在前面，文件按名字排序
    assert names == [("nginx", True), ("app.log", False), ("old.txt", False)]
    assert data["entries"][0]["path"] == f"{base}/nginx"

    # 进入子目录：空的，上一级是原来的目录
    sub = browse(client, host["id"], data["entries"][0]["path"]).json()
    assert sub["entries"] == [] and sub["parent"] == base

    # 各种不对的情况
    relative = browse(client, host["id"], "var/log")
    assert relative.status_code == 400 and "完整路径" in relative.json()["detail"]
    missing = browse(client, host["id"], base + "/no-such-dir")
    assert missing.status_code == 400 and "不存在" in missing.json()["detail"]
    not_dir = browse(client, host["id"], base + "/app.log")
    assert not_dir.status_code == 400 and "不是一个目录" in not_dir.json()["detail"]
    assert browse(client, 999, base).status_code == 404


# ---------- 读日志文件 ----------


def test_tail_lines_and_keyword_filter(client, ssh_server, tmp_path):
    ready_client(client)
    host = host_for_mock(client, ssh_server)
    content = "\n".join(
        [
            "first info line",
            "Second ERROR happened",
            "中文日志 警告一下",
            "error again here",
            "last ok line",
        ]
    ) + "\n"
    log_file = tmp_path / "app.log"
    log_file.write_text(content, encoding="utf-8", newline="\n")
    path = log_file.as_posix()

    # 不填关键字：返回最后 3 行
    data = tail(client, host["id"], path, lines=3).json()
    assert data["lines"] == ["中文日志 警告一下", "error again here", "last ok line"]
    assert data["total_lines"] == 5 and data["matched"] == 5
    assert data["file_size"] == log_file.stat().st_size
    assert data["file_truncated"] is False and data["keyword"] == ""

    # 默认不区分大小写
    data = tail(client, host["id"], path, keyword="error").json()
    assert data["matched"] == 2
    assert data["lines"] == ["Second ERROR happened", "error again here"]
    assert data["keyword"] == "error"

    # 关键字前后有空格也按去掉空格算
    data = tail(client, host["id"], path, keyword="  error  ").json()
    assert data["matched"] == 2

    # 区分大小写
    data = tail(client, host["id"], path, keyword="ERROR", ignore_case=False).json()
    assert data["lines"] == ["Second ERROR happened"]
    data = tail(client, host["id"], path, keyword="error", ignore_case=False).json()
    assert data["lines"] == ["error again here"]

    # 中文关键字
    data = tail(client, host["id"], path, keyword="中文").json()
    assert data["lines"] == ["中文日志 警告一下"] and data["matched"] == 1

    # 关键字有命中但 lines 只取最后几条：matched 是命中总数
    data = tail(client, host["id"], path, keyword="error", lines=1).json()
    assert data["matched"] == 2 and data["lines"] == ["error again here"]

    # 没命中的关键字
    data = tail(client, host["id"], path, keyword="不存在的词xyz").json()
    assert data["matched"] == 0 and data["lines"] == []

    # 查看记录写进了操作记录
    assert "host.log_view" in log_actions(client)
    with Session(database.engine) as db:
        views = db.scalars(
            select(OperationLog).where(OperationLog.action == "host.log_view").order_by(OperationLog.id)
        ).all()
    assert len(views) == 8
    assert all(view.detail["path"] == path for view in views)
    # 其中一次只取了 1 行
    assert any(view.detail["lines"] == 1 for view in views)


def test_tail_errors_and_limits(client, ssh_server, tmp_path):
    ready_client(client)
    host = host_for_mock(client, ssh_server)
    base = tmp_path.as_posix()
    (tmp_path / "app.log").write_text("hello\n", encoding="utf-8")
    (tmp_path / "binary.bin").write_bytes(b"\x00\x01\x02 binary data")
    (tmp_path / "gbk.log").write_bytes("中文日志一行\nsecond line\n".encode("gbk"))

    # 目录当文件
    response = tail(client, host["id"], base)
    assert response.status_code == 400 and "目录" in response.json()["detail"]
    # 不存在
    response = tail(client, host["id"], base + "/nope.log")
    assert response.status_code == 400 and "不存在" in response.json()["detail"]
    # 相对路径
    response = tail(client, host["id"], "app.log")
    assert response.status_code == 400 and "完整路径" in response.json()["detail"]
    # 二进制文件
    response = tail(client, host["id"], base + "/binary.bin")
    assert response.status_code == 400 and "不是文本文件" in response.json()["detail"]
    # GBK 编码的中文也能正常显示
    data = tail(client, host["id"], base + "/gbk.log").json()
    assert data["lines"] == ["中文日志一行", "second line"]

    # 参数范围
    assert tail(client, host["id"], base + "/app.log", lines=0).status_code == 422
    assert tail(client, host["id"], base + "/app.log", lines=1001).status_code == 422
    assert tail(client, host["id"], base + "/app.log", keyword="a" * 201).status_code == 422
    assert tail(client, 999, base + "/app.log").status_code == 404


def test_tail_large_file_reads_only_the_end(client, ssh_server, tmp_path):
    ready_client(client)
    host = host_for_mock(client, ssh_server)
    filler = "2026-12-20 10:00:00 INFO padding line for size " + "x" * 60 + "\n"
    count = (READ_LIMIT + 80_000) // len(filler) + 1
    content = "THE-FIRST-LINE\n" + filler * count + "THE-SECOND-LAST\nTHE-LAST-LINE\n"
    log_file = tmp_path / "big.log"
    log_file.write_text(content, encoding="utf-8")
    size = log_file.stat().st_size
    assert size > READ_LIMIT

    data = tail(client, host["id"], log_file.as_posix(), lines=2).json()
    assert data["file_size"] == size
    assert data["file_truncated"] is True
    assert data["lines"] == ["THE-SECOND-LAST", "THE-LAST-LINE"]
    # 只读了末尾，前面的内容不在里面；开头被截断的半行也丢掉了
    everything = "\n".join(data["lines"])
    assert "THE-FIRST-LINE" not in everything
    assert all(len(line) < 200 for line in data["lines"])
    assert data["total_lines"] > 0


# ---------- 工作台运行日志 ----------


def test_app_logs_endpoint_and_file(client, tmp_path):
    assert app_logs(client).status_code == 401
    ready_client(client)

    # 每个测试应用只挂一个写文件的处理器，上一个测试的已经摘掉
    assert len(logging.getLogger("ops_workbench").handlers) == 1
    # 启动时写下了第一行，文件在数据目录的 logs 下
    log_file = tmp_path / "data" / "logs" / "app.log"
    assert log_file.is_file()
    assert "运维工作台启动" in log_file.read_text(encoding="utf-8")

    data = app_logs(client).json()
    assert any("运维工作台启动" in line for line in data["lines"])
    assert data["file_size"] > 0 and data["file_truncated"] is False

    found = app_logs(client, keyword="启动").json()
    assert found["matched"] >= 1 and any("运维工作台启动" in line for line in found["lines"])
    nothing = app_logs(client, keyword="根本不存在的内容xyz").json()
    assert nothing["matched"] == 0 and nothing["lines"] == []

    assert app_logs(client, lines=0).status_code == 422
    assert app_logs(client, lines=1001).status_code == 422
    assert app_logs(client, keyword="a" * 201).status_code == 422


def test_app_log_tail_missing_file(tmp_path, monkeypatch):
    monkeypatch.setattr(logfiles, "app_log_path", lambda: tmp_path / "nope.log")
    data = tail_app_log(lines=50, keyword="", ignore_case=True)
    assert data == {
        "lines": [],
        "total_lines": 0,
        "matched": 0,
        "file_size": 0,
        "file_truncated": False,
        "keyword": "",
    }


def test_monitor_changes_are_logged_to_app_log(client, monkeypatch):
    ready_client(client)
    failing = netmon.PingResult(False, message="请求超时，对方没有响应")
    ok = netmon.PingResult(True, latency_ms=4)

    async def always_fail(target, timeout):
        return failing

    async def always_ok(target, timeout):
        return ok

    monitor = client.post(
        "/api/monitors", json={"name": "官网", "target": "192.0.2.1", "interval_seconds": 60}
    ).json()
    monkeypatch.setattr(netmon, "ping_once", always_fail)
    for _ in range(netmon.FAILURE_THRESHOLD):
        assert client.post(f"/api/monitors/{monitor['id']}/check").status_code == 200

    data = app_logs(client, keyword="网络监测").json()
    assert any("不通" in line and "官网" in line and "192.0.2.1" in line for line in data["lines"])
    assert any("WARNING" in line for line in data["lines"])

    # 恢复后写一条 INFO 的正常日志
    monkeypatch.setattr(netmon, "ping_once", always_ok)
    assert client.post(f"/api/monitors/{monitor['id']}/check").status_code == 200
    data = app_logs(client, keyword="恢复正常").json()
    assert any("官网" in line and "4 毫秒" in line for line in data["lines"])
    assert any("INFO" in line for line in data["lines"])


def test_task_failure_is_logged_to_app_log(client, monkeypatch):
    ready_client(client)
    task = client.post(
        "/api/tasks",
        json={
            "name": "备份任务",
            "target": "local",
            "command": "exit 1",
            "schedule_kind": "interval",
            "interval_minutes": 30,
        },
    ).json()

    async def fake_run(target, host, command, master_key, timeout):
        return CommandResult("failed", exit_code=1, message="命令以退出码 1 结束")

    monkeypatch.setattr(scheduler, "_run_command", fake_run)
    assert client.post(f"/api/tasks/{task['id']}/run").status_code == 200

    data = app_logs(client, keyword="定时任务").json()
    assert any("备份任务" in line and "执行失败" in line and "退出码 1" in line for line in data["lines"])

    # 成功的结果不写运行日志（避免每分钟一次的任务刷屏）
    async def fake_ok(target, host, command, master_key, timeout):
        return CommandResult("success", output="ok", exit_code=0)

    monkeypatch.setattr(scheduler, "_run_command", fake_ok)
    assert client.post(f"/api/tasks/{task['id']}/run").status_code == 200
    data = app_logs(client, keyword="定时任务").json()
    assert len([line for line in data["lines"] if "备份任务" in line]) == 1
