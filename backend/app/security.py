"""安全相关的工具：密码哈希、主机凭据加解密、登录令牌、登录失败限流。"""

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from functools import lru_cache
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

# scrypt 参数：N=2^14、r=8 时大约占用 16MB 内存，是 OWASP 推荐的最低强度
_SCRYPT_N = 2**14
_SCRYPT_R = 8
_SCRYPT_P = 1
_KEY_BYTES = 32
# 加密时绑定的附加数据：密文即使被挪到别的地方也解不出来
_SECRET_AAD = b"ops-workbench:host-secret:v1"


def _b64encode(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def _b64decode(text: str) -> bytes:
    return base64.b64decode(text.encode("ascii"))


# ---------- 用户登录密码 ----------


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int, length: int) -> bytes:
    return hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=n, r=r, p=p, dklen=length
    )


def hash_password(password: str) -> str:
    """生成密码哈希。格式：scrypt$N$r$p$盐$哈希值。"""
    salt = secrets.token_bytes(16)
    digest = _scrypt(password, salt, _SCRYPT_N, _SCRYPT_R, _SCRYPT_P, _KEY_BYTES)
    return (
        f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}"
        f"${_b64encode(salt)}${_b64encode(digest)}"
    )


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, n, r, p, salt_b64, digest_b64 = stored.split("$")
        if algo != "scrypt":
            return False
        expected = _b64decode(digest_b64)
        actual = _scrypt(password, _b64decode(salt_b64), int(n), int(r), int(p), len(expected))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(expected, actual)


@lru_cache(maxsize=1)
def dummy_password_hash() -> str:
    """用户名不存在时也做一次同样耗时的计算，让外面看不出是用户名错还是密码错。"""
    return hash_password("not-the-real-password")


# ---------- 主机凭据加密（AES-256-GCM） ----------


def load_or_create_master_key(path: Path) -> bytes:
    """读取主密钥；没有就生成一个并保存。丢了主密钥，已保存的主机密码就都解不开了。"""
    env_value = os.environ.get("OPS_SECRET_KEY", "").strip()
    if env_value:
        return _check_key(_b64decode(env_value))
    if path.exists():
        return _check_key(_b64decode(path.read_text(encoding="ascii").strip()))

    key = AESGCM.generate_key(bit_length=256)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_b64encode(key), encoding="ascii")
    return key


def _check_key(key: bytes) -> bytes:
    if len(key) != _KEY_BYTES:
        raise ValueError("主密钥必须是 32 字节")
    return key


def encode_secret(
    master_key: bytes,
    *,
    auth_type: str,
    password: str | None = None,
    private_key: str | None = None,
    passphrase: str | None = None,
) -> str:
    """把主机凭据加密成一段文本，用来存进数据库。"""
    payload = {
        "auth_type": auth_type,
        "password": password,
        "private_key": private_key,
        "passphrase": passphrase,
    }
    nonce = os.urandom(12)
    ciphertext = AESGCM(master_key).encrypt(
        nonce, json.dumps(payload, ensure_ascii=False).encode("utf-8"), _SECRET_AAD
    )
    return _b64encode(nonce + ciphertext)


def decode_secret(master_key: bytes, token: str) -> dict:
    raw = _b64decode(token)
    plaintext = AESGCM(master_key).decrypt(raw[:12], raw[12:], _SECRET_AAD)
    return json.loads(plaintext.decode("utf-8"))


# ---------- 登录令牌 ----------


def new_session_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


# ---------- 登录失败限流 ----------


class LoginThrottle:
    """记录登录失败次数，超过上限后锁定一段时间。数据只在内存里，服务重启会清零。"""

    def __init__(self, max_failures: int = 5, lock_seconds: int = 300) -> None:
        self.max_failures = max_failures
        self.lock_seconds = lock_seconds
        self._failures: dict[str, list[float]] = {}

    def _recent(self, key: str) -> list[float]:
        now = time.monotonic()
        recent = [t for t in self._failures.get(key, []) if now - t < self.lock_seconds]
        if recent:
            self._failures[key] = recent
        else:
            self._failures.pop(key, None)
        return recent

    def locked_for(self, key: str) -> int:
        """处于锁定状态时返回剩余的锁定秒数，否则返回 0。"""
        recent = self._recent(key)
        if len(recent) < self.max_failures:
            return 0
        return max(1, int(self.lock_seconds - (time.monotonic() - recent[-1])) + 1)

    def record_failure(self, key: str) -> None:
        self._failures.setdefault(key, []).append(time.monotonic())

    def reset(self, key: str) -> None:
        self._failures.pop(key, None)
