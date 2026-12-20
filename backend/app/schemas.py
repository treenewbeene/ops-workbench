"""接口的请求和响应数据格式。"""

from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_serializer

from .audit import action_label
from .models import OperationLog


class OutModel(BaseModel):
    """响应模型的基类：时间统一按 UTC 输出，并带上时区标记。"""

    @field_serializer("created_at", "updated_at", check_fields=False)
    def _as_utc(self, value: datetime | None) -> datetime | None:
        return value.replace(tzinfo=timezone.utc) if value else value


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class PasswordChangeRequest(BaseModel):
    old_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=8, max_length=128)


class UserOut(OutModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    must_change_password: bool


class Message(BaseModel):
    ok: bool = True
    message: str


class HostCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    address: str = Field(min_length=1, max_length=255)
    port: int = Field(default=22, ge=1, le=65535)
    username: str = Field(min_length=1, max_length=100)
    # 0 表示不分组
    group_id: int | None = None
    auth_type: str = Field(default="password", pattern="^(password|key)$")
    password: str | None = Field(default=None, max_length=4096)
    private_key: str | None = Field(default=None, max_length=65536)
    passphrase: str | None = Field(default=None, max_length=1024)
    notes: str = Field(default="", max_length=2000)


class HostUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    address: str | None = Field(default=None, min_length=1, max_length=255)
    port: int | None = Field(default=None, ge=1, le=65535)
    username: str | None = Field(default=None, min_length=1, max_length=100)
    group_id: int | None = None
    auth_type: str | None = Field(default=None, pattern="^(password|key)$")
    password: str | None = Field(default=None, max_length=4096)
    private_key: str | None = Field(default=None, max_length=65536)
    passphrase: str | None = Field(default=None, max_length=1024)
    notes: str | None = Field(default=None, max_length=2000)


class HostOut(OutModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    group_id: int | None
    group_name: str | None
    address: str
    port: int
    username: str
    auth_type: str
    # 只告诉前端“有没有保存凭据”，凭据本身永远不出后端
    has_secret: bool
    notes: str
    created_at: datetime
    updated_at: datetime


class HostTestResult(BaseModel):
    ok: bool
    seconds: float
    message: str


class GroupCreate(BaseModel):
    name: str = Field(min_length=1, max_length=64)


class GroupUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=64)


class GroupOut(OutModel):
    id: int
    name: str
    host_count: int
    created_at: datetime


class LogOut(OutModel):
    id: int
    username: str
    action: str
    label: str
    target_type: str | None
    target_id: str | None
    detail: Any | None
    ip: str
    created_at: datetime

    @classmethod
    def from_row(cls, log: OperationLog) -> "LogOut":
        return cls(
            id=log.id,
            username=log.username,
            action=log.action,
            label=action_label(log.action),
            target_type=log.target_type,
            target_id=log.target_id,
            detail=log.detail,
            ip=log.ip,
            created_at=log.created_at,
        )


class LogPage(BaseModel):
    items: list[LogOut]
    total: int
    page: int
    page_size: int


class Overview(OutModel):
    host_count: int
    group_count: int
    hosts: list[HostOut]
    logs: list[LogOut]
