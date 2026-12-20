"""接口共用的依赖：数据库会话、当前登录用户、主密钥。"""

from collections.abc import Iterator
from datetime import timedelta

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import database
from .config import get_settings
from .models import LoginSession, User, utcnow
from .security import hash_token


def get_db() -> Iterator[Session]:
    """每个请求一个数据库会话，请求结束时自动关闭。"""
    with Session(database.engine) as db:
        yield db


def get_master_key(request: Request) -> bytes:
    return request.app.state.master_key


def client_ip(request: Request | None) -> str:
    return request.client.host if request and request.client else ""


def origin_is_allowed(origin: str | None, host: str) -> bool:
    """请求是不是从本站或明确允许的来源发出来的。"""
    if not origin:
        return True
    if origin in get_settings().allowed_origins:
        return True
    # 同源请求：来源的“协议 + 主机名”和请求头里的 Host 对得上
    return origin in (f"http://{host}", f"https://{host}")


def authenticate(db: Session, token: str | None) -> User | None:
    """根据登录令牌找到用户；没有登录或已过期时返回 None。"""
    if not token:
        return None
    session = db.execute(
        select(LoginSession).where(LoginSession.token_hash == hash_token(token))
    ).scalar_one_or_none()
    if session is None:
        return None

    now = utcnow()
    if session.expires_at < now:
        return None
    if session.expires_at < now + timedelta(days=1):
        # 快过期了就自动续期：只要一直在用，就不用重新登录
        session.expires_at = now + timedelta(days=get_settings().session_days)
        db.commit()
    return db.get(User, session.user_id)


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    user = authenticate(db, request.cookies.get(get_settings().cookie_name))
    if user is None:
        raise HTTPException(status_code=401, detail="未登录或登录已过期")
    return user


def active_user(user: User = Depends(current_user)) -> User:
    """还在使用初始密码的用户，只能访问改密码的接口。"""
    if user.must_change_password:
        raise HTTPException(
            status_code=403,
            detail={"code": "must_change_password", "message": "请先修改初始密码"},
        )
    return user
