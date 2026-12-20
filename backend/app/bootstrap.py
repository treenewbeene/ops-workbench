"""服务首次启动时的初始化。"""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import User
from .security import hash_password

DEFAULT_USERNAME = "admin"
DEFAULT_PASSWORD = "admin123"


def ensure_default_admin(db: Session) -> bool:
    """一个用户都没有时创建默认账号，返回是否新建了。默认账号必须先改密码才能使用。"""
    if db.scalar(select(func.count()).select_from(User)):
        return False
    db.add(
        User(
            username=DEFAULT_USERNAME,
            password_hash=hash_password(DEFAULT_PASSWORD),
            must_change_password=True,
        )
    )
    db.commit()
    return True
