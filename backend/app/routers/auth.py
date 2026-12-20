"""登录、退出、修改密码。"""

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..audit import record_log
from ..config import get_settings
from ..deps import client_ip, current_user, get_db
from ..models import LoginSession, User, utcnow
from ..schemas import LoginRequest, Message, PasswordChangeRequest, UserOut
from ..security import (
    dummy_password_hash,
    hash_password,
    hash_token,
    new_session_token,
    verify_password,
)

router = APIRouter(prefix="/api/auth", tags=["登录"])


@router.post("/login", response_model=UserOut)
def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> User:
    settings = get_settings()
    username = body.username.strip()
    ip = client_ip(request)
    throttle = request.app.state.login_throttle
    key = f"{username}@{ip}"

    wait = throttle.locked_for(key)
    if wait:
        raise HTTPException(status_code=429, detail=f"登录失败次数过多，请 {wait} 秒后再试")

    user = db.execute(select(User).where(User.username == username)).scalar_one_or_none()
    # 用户名不存在时也做一次同样耗时的计算，让外面分不清是用户名错还是密码错
    password_ok = verify_password(body.password, user.password_hash if user else dummy_password_hash())
    if user is None or not password_ok:
        throttle.record_failure(key)
        record_log(db, username=username, action="login.fail", ip=ip)
        db.commit()
        raise HTTPException(status_code=401, detail="用户名或密码错误")

    throttle.reset(key)
    token = new_session_token()
    db.add(
        LoginSession(
            token_hash=hash_token(token),
            user_id=user.id,
            ip=ip,
            user_agent=(request.headers.get("user-agent") or "")[:255],
            expires_at=utcnow() + timedelta(days=settings.session_days),
        )
    )
    record_log(db, user=user, action="login.success", ip=ip)
    db.commit()

    response.set_cookie(
        key=settings.cookie_name,
        value=token,
        max_age=settings.session_days * 86400,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )
    return user


@router.post("/logout", response_model=Message)
def logout(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> Message:
    settings = get_settings()
    token = request.cookies.get(settings.cookie_name)
    if token:
        db.execute(delete(LoginSession).where(LoginSession.token_hash == hash_token(token)))
    record_log(db, user=user, action="logout", ip=client_ip(request))
    db.commit()
    response.delete_cookie(settings.cookie_name, path="/")
    return Message(message="已退出登录")


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(current_user)) -> User:
    return user


@router.post("/password", response_model=Message)
def change_password(
    body: PasswordChangeRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> Message:
    if not verify_password(body.old_password, user.password_hash):
        raise HTTPException(status_code=400, detail="原密码不正确")
    if body.new_password == body.old_password:
        raise HTTPException(status_code=400, detail="新密码不能和原密码相同")
    if body.new_password == user.username:
        raise HTTPException(status_code=400, detail="密码不能和用户名相同")

    user.password_hash = hash_password(body.new_password)
    user.must_change_password = False

    # 让其他设备上的登录失效，只保留当前这一次登录
    token = request.cookies.get(get_settings().cookie_name)
    current = hash_token(token) if token else ""
    db.execute(
        delete(LoginSession).where(
            LoginSession.user_id == user.id, LoginSession.token_hash != current
        )
    )
    record_log(db, user=user, action="password.change", ip=client_ip(request))
    db.commit()
    return Message(message="密码已修改")
