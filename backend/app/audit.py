"""操作审计：把“谁、什么时候、对什么、做了什么”写进 operation_logs 表。"""

import json
from typing import Any

from sqlalchemy.orm import Session

from .models import OperationLog, User

ACTION_LABELS = {
    "login.success": "登录成功",
    "login.fail": "登录失败",
    "logout": "退出登录",
    "password.change": "修改密码",
    "host.create": "新增主机",
    "host.update": "修改主机",
    "host.delete": "删除主机",
    "host.test": "测试连接",
    "host.forget_key": "清除主机密钥",
    "terminal.open": "打开终端",
    "terminal.close": "关闭终端",
    "group.create": "新增分组",
    "group.update": "修改分组",
    "group.delete": "删除分组",
    "task.create": "新增定时任务",
    "task.update": "修改定时任务",
    "task.delete": "删除定时任务",
    "task.run": "手动执行任务",
    "monitor.create": "新增监测项",
    "monitor.update": "修改监测项",
    "monitor.delete": "删除监测项",
    "monitor.check": "手动检测",
    "host.log_view": "查看主机日志",
}


def action_label(action: str) -> str:
    return ACTION_LABELS.get(action, action)


def record_log(
    db: Session,
    *,
    action: str,
    user: User | None = None,
    username: str | None = None,
    target_type: str | None = None,
    target_id: Any | None = None,
    detail: Any | None = None,
    ip: str | None = None,
) -> None:
    """往审计日志里加一条。只负责加入，由调用方决定什么时候提交。"""
    db.add(
        OperationLog(
            user_id=user.id if user else None,
            username=user.username if user else (username or ""),
            action=action,
            target_type=target_type,
            target_id=None if target_id is None else str(target_id),
            detail_json=(
                json.dumps(detail, ensure_ascii=False) if detail is not None else None
            ),
            ip=ip or "",
        )
    )
