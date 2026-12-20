"""测试公用的准备。"""

import os
import shutil
import tempfile

# 必须在导入 app 之前设置：让所有测试使用临时的数据目录，不碰真实的数据库和密钥
_TEST_DATA_DIR = tempfile.mkdtemp(prefix="ops-workbench-test-")
os.environ["OPS_DATA_DIR"] = _TEST_DATA_DIR


def pytest_sessionfinish(session, exitstatus):
    shutil.rmtree(_TEST_DATA_DIR, ignore_errors=True)
