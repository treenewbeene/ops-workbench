"""接口的端到端测试：用 TestClient 模拟浏览器，用模拟 SSH 服务充当远程主机。"""

import time

import asyncssh
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.websockets import WebSocketDisconnect

from app import config, database
from app.main import create_app
from app.models import Host, HostKey, OperationLog
from mock_ssh_server import MockServerThread

INITIAL_PASSWORD = "admin123"
NEW_PASSWORD = "new-password-1"


@pytest.fixture(scope="module")
def ssh_server():
    server = MockServerThread().start_and_wait()
    yield server
    server.stop()


@pytest.fixture()
def client(tmp_path, monkeypatch):
    """每个测试一套全新的数据目录：干净的数据库、新的密钥、默认账号。"""
    monkeypatch.setenv("OPS_DATA_DIR", str(tmp_path / "data"))
    config.reset_settings()
    database.reset_engine()
    with TestClient(create_app()) as test_client:
        yield test_client
    database.engine.dispose()


# ---------- 辅助函数 ----------


def login(client, username="admin", password=INITIAL_PASSWORD):
    return client.post("/api/auth/login", json={"username": username, "password": password})


def ready_client(client):
    """登录默认账号并改掉初始密码。改完之后才能使用其他功能。"""
    assert login(client).status_code == 200
    response = client.post(
        "/api/auth/password",
        json={"old_password": INITIAL_PASSWORD, "new_password": NEW_PASSWORD},
    )
    assert response.status_code == 200, response.text


def add_host(client, **overrides):
    payload = {
        "name": "测试主机",
        "address": "127.0.0.1",
        "port": 22,
        "username": "root",
        "password": "host-password",
    }
    payload.update(overrides)
    response = client.post("/api/hosts", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def log_actions(client):
    page = client.get("/api/logs", params={"page_size": 100}).json()
    return [item["action"] for item in page["items"]]


def wait_until(condition, timeout=5.0):
    """等某个条件成立。浏览器断开后，后端还要一小会儿才写完终端日志。"""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return
        time.sleep(0.05)
    assert condition(), "等待超时"


def read_output_until(ws, marker, limit=200):
    """一直读终端输出，直到出现 marker。"""
    output = ""
    for _ in range(limit):
        message = ws.receive_json()
        if message["type"] in {"closed", "error"}:
            raise AssertionError(f"会话提前结束：{message}")
        if message["type"] == "data":
            output += message["data"]
            if marker in output:
                return output
    raise AssertionError(f"没有等到输出 {marker!r}，实际收到：{output!r}")


def wait_message(ws, kind, limit=200):
    """跳过终端输出，等到指定类型的消息。"""
    for _ in range(limit):
        message = ws.receive_json()
        if message["type"] in {"closed", "error"} and kind != message["type"]:
            raise AssertionError(f"会话提前结束：{message}")
        if message["type"] == kind:
            return message
    raise AssertionError(f"没有等到 {kind!r} 消息")


# ---------- 登录与安全 ----------


def test_health_needs_no_login(client):
    assert client.get("/api/health").json() == {"ok": True, "message": "ok"}


def test_api_requires_login(client):
    assert client.get("/api/hosts").status_code == 401
    assert client.get("/api/auth/me").status_code == 401


def test_login_rejects_wrong_credentials(client):
    assert login(client, password="wrong").status_code == 401
    assert login(client, username="nobody").status_code == 401


def test_login_locks_after_too_many_failures(client):
    for _ in range(5):
        assert login(client, password="wrong").status_code == 401
    # 连续失败 5 次后，密码正确也要等一会儿
    assert login(client).status_code == 429


def test_default_password_must_be_changed(client):
    assert login(client).status_code == 200

    blocked = client.get("/api/hosts")
    assert blocked.status_code == 403
    assert blocked.json()["detail"]["code"] == "must_change_password"

    wrong_old = client.post(
        "/api/auth/password", json={"old_password": "wrong", "new_password": NEW_PASSWORD}
    )
    assert wrong_old.status_code == 400
    too_short = client.post(
        "/api/auth/password", json={"old_password": INITIAL_PASSWORD, "new_password": "short"}
    )
    assert too_short.status_code == 422

    changed = client.post(
        "/api/auth/password", json={"old_password": INITIAL_PASSWORD, "new_password": NEW_PASSWORD}
    )
    assert changed.status_code == 200
    assert client.get("/api/hosts").status_code == 200

    # 改完以后旧密码不能再用来登录
    assert login(client).status_code == 401
    assert login(client, password=NEW_PASSWORD).status_code == 200


def test_cross_site_write_is_rejected(client):
    body = {"username": "admin", "password": INITIAL_PASSWORD}
    evil = client.post("/api/auth/login", json=body, headers={"origin": "https://evil.example"})
    assert evil.status_code == 403
    same_origin = client.post("/api/auth/login", json=body, headers={"origin": "http://testserver"})
    assert same_origin.status_code == 200


def test_logout(client):
    ready_client(client)
    assert client.post("/api/auth/logout").status_code == 200
    assert client.get("/api/auth/me").status_code == 401

    # 退出后不能再调用日志接口，所以直接查数据库
    with Session(database.engine) as db:
        actions = db.scalars(select(OperationLog.action)).all()
    assert "logout" in actions


# ---------- 主机与分组 ----------


def test_host_and_group_crud(client):
    ready_client(client)

    group = client.post("/api/host-groups", json={"name": "测试环境"})
    assert group.status_code == 201, group.text
    group_id = group.json()["id"]
    assert client.post("/api/host-groups", json={"name": "测试环境"}).status_code == 400

    host = add_host(client, name="测试机", address="10.0.0.1", group_id=group_id)
    assert host["name"] == "测试机"
    assert host["group_name"] == "测试环境"
    assert host["has_secret"] is True

    assert [item["id"] for item in client.get("/api/hosts").json()] == [host["id"]]
    assert client.get("/api/hosts", params={"q": "nothing"}).json() == []
    assert client.get("/api/hosts", params={"q": "测试"}).json()[0]["id"] == host["id"]
    assert client.get("/api/hosts", params={"group_id": 0}).json() == []
    assert len(client.get("/api/hosts", params={"group_id": group_id}).json()) == 1

    updated = client.put(f"/api/hosts/{host['id']}", json={"name": "新名字", "port": 2222})
    assert updated.status_code == 200, updated.text
    # 没有重新填密码，原来保存的凭据应该还在
    assert updated.json()["name"] == "新名字"
    assert updated.json()["port"] == 2222
    assert updated.json()["has_secret"] is True

    renamed = client.put(f"/api/host-groups/{group_id}", json={"name": "生产环境"})
    assert renamed.json()["name"] == "生产环境"
    assert renamed.json()["host_count"] == 1

    assert client.delete(f"/api/host-groups/{group_id}").status_code == 200
    assert client.get(f"/api/hosts/{host['id']}").json()["group_name"] is None

    assert client.delete(f"/api/hosts/{host['id']}").status_code == 200
    assert client.get(f"/api/hosts/{host['id']}").status_code == 404


def test_host_validation(client):
    ready_client(client)
    base = {"name": "x", "address": "1.2.3.4", "username": "root"}

    # 密码认证却没填密码
    assert client.post("/api/hosts", json=base).status_code == 400
    # 私钥认证却填了一段不是私钥的内容
    bad_key = dict(base, auth_type="key", private_key="not a key")
    assert client.post("/api/hosts", json=bad_key).status_code == 400
    # 名称、端口超出允许范围
    assert client.post("/api/hosts", json=dict(base, name="")).status_code == 422
    assert client.post("/api/hosts", json=dict(base, port=70000, password="p")).status_code == 422
    # 分组不存在
    assert client.post("/api/hosts", json=dict(base, password="p", group_id=999)).status_code == 400


def test_host_secret_never_leaves_backend(client):
    ready_client(client)
    secret = "top-secret-host-pass"
    host = add_host(client, password=secret)

    for url in (f"/api/hosts/{host['id']}", "/api/hosts", "/api/overview", "/api/logs?page_size=100"):
        assert secret not in client.get(url).text, url

    # 数据库里存的也应该是密文
    with Session(database.engine) as db:
        stored = db.get(Host, host["id"]).secret_enc
    assert stored
    assert secret not in stored


# ---------- SSH 连接与终端 ----------


def test_connection_and_terminal(client, ssh_server):
    ready_client(client)
    host = add_host(
        client, port=ssh_server.port, username=ssh_server.username, password=ssh_server.password
    )

    probe = client.post(f"/api/hosts/{host['id']}/test").json()
    assert probe["ok"] is True, probe

    with client.websocket_connect(f"/api/terminals/{host['id']}?rows=24&cols=80") as ws:
        assert ws.receive_json()["type"] == "ready"

        ws.send_json({"type": "input", "data": "echo hello-ops\r\n"})
        read_output_until(ws, "hello-ops")

        ws.send_json({"type": "resize", "cols": 100, "rows": 30})
        ws.send_json({"type": "ping"})
        assert wait_message(ws, "pong") == {"type": "pong"}

        # 让远端的命令行退出，应该很快收到“会话正常结束”的消息，而不是连接超时之类的错误
        started = time.monotonic()
        ws.send_json({"type": "input", "data": "exit\r\n"})
        closed = wait_message(ws, "closed")
        assert closed["message"] == "远程会话已结束"
        assert time.monotonic() - started < 4

    wait_until(lambda: "terminal.close" in log_actions(client))
    actions = set(log_actions(client))
    assert {"host.test", "terminal.open", "terminal.close"} <= actions


def test_wrong_credentials(client, ssh_server):
    ready_client(client)
    host = add_host(
        client, port=ssh_server.port, username=ssh_server.username, password="wrong-password"
    )

    probe = client.post(f"/api/hosts/{host['id']}/test").json()
    assert probe["ok"] is False
    assert "用户名或密码" in probe["message"]

    with client.websocket_connect(f"/api/terminals/{host['id']}") as ws:
        message = ws.receive_json()
        assert message["type"] == "error"
        assert "用户名或密码" in message["message"]


def test_connection_refused(client):
    ready_client(client)
    # 找一个没人监听的端口
    import socket

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    host = add_host(client, port=port)

    probe = client.post(f"/api/hosts/{host['id']}/test").json()
    assert probe["ok"] is False
    assert "连接被拒绝" in probe["message"]


def test_terminal_requires_login(client, ssh_server):
    ready_client(client)
    host = add_host(
        client, port=ssh_server.port, username=ssh_server.username, password=ssh_server.password
    )
    client.post("/api/auth/logout")

    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(f"/api/terminals/{host['id']}") as ws:
            ws.receive_json()


def test_terminal_reports_missing_host(client):
    ready_client(client)
    with client.websocket_connect("/api/terminals/999") as ws:
        message = ws.receive_json()
        assert message["type"] == "error"
        assert message["message"] == "主机不存在"


def test_host_key_mismatch_is_detected(client, ssh_server):
    ready_client(client)
    host = add_host(
        client, port=ssh_server.port, username=ssh_server.username, password=ssh_server.password
    )

    # 假装这台主机“第一次连接时”记录的是另一个密钥
    with Session(database.engine) as db:
        db.add(HostKey(address="127.0.0.1", port=ssh_server.port, public_key="ssh-ed25519 AAAAFAKE"))
        db.commit()

    probe = client.post(f"/api/hosts/{host['id']}/test").json()
    assert probe["ok"] is False
    assert "密钥" in probe["message"]

    # 确认主机没问题后清除旧记录，就能连上了
    assert client.delete(f"/api/hosts/{host['id']}/host-key").status_code == 200
    assert client.post(f"/api/hosts/{host['id']}/test").json()["ok"] is True
    assert "host.forget_key" in log_actions(client)


def test_private_key_auth(client):
    ready_client(client)
    key = asyncssh.generate_private_key("ssh-ed25519")
    server = MockServerThread(public_key=key.convert_to_public()).start_and_wait()
    try:
        private_key = key.export_private_key("openssh").decode()
        host = add_host(
            client,
            port=server.port,
            username=server.username,
            auth_type="key",
            password=None,
            private_key=private_key,
        )
        assert client.post(f"/api/hosts/{host['id']}/test").json()["ok"] is True

        # 带口令的私钥：口令不对时保存就会被拒绝
        encrypted = key.export_private_key("openssh", passphrase="key-passphrase").decode()
        wrong = dict(port=server.port, auth_type="key", password=None, private_key=encrypted, passphrase="wrong")
        assert client.post("/api/hosts", json=dict({"name": "k", "address": "127.0.0.1", "username": "root"}, **wrong)).status_code == 400

        locked = add_host(client, name="带口令", port=server.port, username=server.username, auth_type="key", password=None, private_key=encrypted, passphrase="key-passphrase")
        assert client.post(f"/api/hosts/{locked['id']}/test").json()["ok"] is True
    finally:
        server.stop()


# ---------- 首页概览 ----------


def test_overview(client):
    ready_client(client)
    overview = client.get("/api/overview").json()
    assert overview["host_count"] == 0
    assert overview["group_count"] == 0
    assert overview["hosts"] == []
    assert [item["action"] for item in overview["logs"]][0] == "password.change"
