"""全局配置。

大部分值可以用环境变量覆盖，方便测试和以后部署：

  OPS_DATA_DIR          数据目录（数据库、密钥文件都放在这里）
  OPS_COOKIE_SECURE     设为 1 时，登录 Cookie 只通过 HTTPS 发送（部署到公网时用）
  OPS_ALLOWED_ORIGINS   允许跨域访问的来源，多个用逗号分隔
  OPS_SECRET_KEY        加密主机凭据的主密钥（base64）；不设则自动生成并保存到数据目录
  OPS_DISABLE_SCHEDULER 设为 1 时不启动定时任务的后台调度（测试、排错时用）
  OPS_DISABLE_MONITOR   设为 1 时不启动网络监测的后台循环（测试、排错时用）
"""

import os
from dataclasses import dataclass
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent


def _truthy(value: str | None) -> bool:
    return (value or "").strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    static_dir: Path
    cookie_name: str = "ops_session"
    cookie_secure: bool = False
    session_days: int = 7
    allowed_origins: tuple[str, ...] = ()
    login_max_failures: int = 5
    login_lock_minutes: int = 5
    scheduler_enabled: bool = True
    monitor_enabled: bool = True

    @property
    def database_path(self) -> Path:
        return self.data_dir / "ops.db"

    @property
    def secret_key_file(self) -> Path:
        return self.data_dir / "secret.key"


def build_settings() -> Settings:
    env = os.environ
    data_env = env.get("OPS_DATA_DIR")
    origins = tuple(
        origin.strip()
        for origin in (
            env.get("OPS_ALLOWED_ORIGINS") or "http://localhost:5173,http://127.0.0.1:5173"
        ).split(",")
        if origin.strip()
    )
    return Settings(
        data_dir=Path(data_env).resolve() if data_env else BACKEND_DIR / "data",
        static_dir=BACKEND_DIR.parent / "frontend" / "dist",
        cookie_secure=_truthy(env.get("OPS_COOKIE_SECURE")),
        allowed_origins=origins,
        scheduler_enabled=not _truthy(env.get("OPS_DISABLE_SCHEDULER")),
        monitor_enabled=not _truthy(env.get("OPS_DISABLE_MONITOR")),
    )


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = build_settings()
    return _settings


def reset_settings() -> None:
    """丢掉缓存的配置，下次读取时重新从环境变量取值。测试切换数据目录时用。"""
    global _settings
    _settings = None
