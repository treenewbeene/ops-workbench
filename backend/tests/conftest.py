"""测试公用的准备。"""

import os
import shutil
import tempfile

import pytest
from fastapi.testclient import TestClient

from app import config, database
from app.main import create_app
from mock_ssh_server import MockServerThread

# 必须在导入 app 之前设置：让所有测试使用临时的数据目录，不碰真实的数据库和密钥
_TEST_DATA_DIR = tempfile.mkdtemp(prefix="ops-workbench-test-")
os.environ["OPS_DATA_DIR"] = _TEST_DATA_DIR
# 测试里由测试自己决定什么时候触发调度，不让后台循环插手
os.environ["OPS_DISABLE_SCHEDULER"] = "1"
# 网络监测的后台循环也一样，测试里自己调用 run_due / check_monitor
os.environ["OPS_DISABLE_MONITOR"] = "1"


def pytest_sessionfinish(session, exitstatus):
    shutil.rmtree(_TEST_DATA_DIR, ignore_errors=True)


@pytest.fixture(scope="module")
def ssh_server():
    """一个模拟的 SSH 服务，充当远程主机。同一个文件里的测试共用一个。"""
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
