"""安全相关函数的测试：密码哈希、凭据加解密、登录限流。"""

import pytest
from cryptography.exceptions import InvalidTag

from app import security


def test_password_hash_roundtrip():
    stored = security.hash_password("s3cret-密码")
    assert "s3cret-密码" not in stored
    assert security.verify_password("s3cret-密码", stored)
    assert not security.verify_password("wrong", stored)


def test_password_hash_handles_garbage():
    assert not security.verify_password("x", "not-a-hash")
    assert not security.verify_password("x", "md5$1$2$3$a$b")


def test_password_hashes_are_random():
    # 同一个密码每次算出的哈希都不一样
    assert security.hash_password("same") != security.hash_password("same")


def test_secret_roundtrip():
    key = security.AESGCM.generate_key(bit_length=256)
    token = security.encode_secret(key, auth_type="password", password="p@ss")
    assert "p@ss" not in token
    assert security.decode_secret(key, token) == {
        "auth_type": "password",
        "password": "p@ss",
        "private_key": None,
        "passphrase": None,
    }


def test_secret_needs_the_same_key():
    token = security.encode_secret(
        security.AESGCM.generate_key(bit_length=256), auth_type="password", password="p"
    )
    with pytest.raises(InvalidTag):
        security.decode_secret(security.AESGCM.generate_key(bit_length=256), token)


def test_master_key_is_saved_and_reused(tmp_path, monkeypatch):
    monkeypatch.delenv("OPS_SECRET_KEY", raising=False)
    path = tmp_path / "secret.key"
    first = security.load_or_create_master_key(path)
    assert len(first) == 32
    assert security.load_or_create_master_key(path) == first


def test_master_key_can_come_from_env(tmp_path, monkeypatch):
    import base64

    key = security.AESGCM.generate_key(bit_length=256)
    monkeypatch.setenv("OPS_SECRET_KEY", base64.b64encode(key).decode())
    assert security.load_or_create_master_key(tmp_path / "unused.key") == key


def test_login_throttle():
    throttle = security.LoginThrottle(max_failures=3, lock_seconds=60)
    for _ in range(2):
        throttle.record_failure("k")
    assert throttle.locked_for("k") == 0
    throttle.record_failure("k")
    assert 1 <= throttle.locked_for("k") <= 60
    throttle.reset("k")
    assert throttle.locked_for("k") == 0
