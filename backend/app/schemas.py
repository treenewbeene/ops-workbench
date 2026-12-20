"""接口的请求和响应数据格式。"""

from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_serializer

from .audit import action_label
from .models import OperationLog


class OutModel(BaseModel):
    """响应模型的基类：时间统一按 UTC 输出，并带上时区标记。"""

    @field_serializer(
        "created_at",
        "updated_at",
        "next_run_at",
        "last_run_at",
        "scheduled_for",
        "started_at",
        "finished_at",
        "last_checked_at",
        "last_ok_at",
        "next_check_at",
        "checked_at",
        check_fields=False,
    )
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
    task_count: int
    # 上次执行失败、出错、超时，或者有没确认的“未执行”的任务
    task_attention: list["TaskOut"]
    monitor_count: int
    # 状态是“不通”的监测项
    monitors_down: list["MonitorOut"]
    hosts: list[HostOut]
    logs: list[LogOut]


class TaskCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    # 在哪里执行：host（远程主机）或 local（运行工作台的这台电脑）
    target: str = Field(default="host", pattern="^(host|local)$")
    host_id: int | None = None
    command: str = Field(min_length=1, max_length=20000)
    # 周期类型：interval（每隔 N 分钟）、daily（每天固定时间）、weekly（每周固定时间）、cron（Cron 表达式）
    schedule_kind: str = Field(default="interval", pattern="^(interval|daily|weekly|cron)$")
    interval_minutes: int | None = Field(default=None, ge=1, le=1440)
    # 几点几分，格式 HH:MM，按本机时区
    at_time: str | None = Field(default=None, max_length=5)
    # 每周的星期几，1 到 7 表示周一到周日
    weekday: int | None = Field(default=None, ge=1, le=7)
    cron: str | None = Field(default=None, max_length=64)
    timeout_seconds: int = Field(default=60, ge=1, le=3600)
    enabled: bool = True


class TaskUpdate(BaseModel):
    """修改任务。没写的项保持原样。"""

    name: str | None = Field(default=None, min_length=1, max_length=100)
    target: str | None = Field(default=None, pattern="^(host|local)$")
    host_id: int | None = None
    command: str | None = Field(default=None, min_length=1, max_length=20000)
    schedule_kind: str | None = Field(default=None, pattern="^(interval|daily|weekly|cron)$")
    interval_minutes: int | None = Field(default=None, ge=1, le=1440)
    at_time: str | None = Field(default=None, max_length=5)
    weekday: int | None = Field(default=None, ge=1, le=7)
    cron: str | None = Field(default=None, max_length=64)
    timeout_seconds: int | None = Field(default=None, ge=1, le=3600)
    enabled: bool | None = None


class TaskOut(OutModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    target: str
    host_id: int | None
    host_name: str | None
    host_address: str | None
    command: str
    schedule_kind: str
    interval_minutes: int | None
    at_time: str | None
    weekday: int | None
    cron: str | None
    # 周期的中文说明，比如“每天 03:30”
    schedule_text: str
    timeout_seconds: int
    enabled: bool
    # 停用后为空
    next_run_at: datetime | None
    last_run_at: datetime | None
    last_status: str | None
    last_message: str
    # 还没被用户确认的“未执行”记录数
    missed_count: int = 0
    # 现在是不是正在执行
    running: bool = False
    created_at: datetime
    updated_at: datetime


class TaskRunBrief(OutModel):
    """一次执行的概况，不带命令输出（列表里用，免得一次传回太多内容）。"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    task_id: int
    # schedule（到点自动执行）或 manual（手动点击执行）
    trigger: str
    # running、success、failed、error、timeout、missed
    status: str
    # 定时执行时原定的时间。错过时指错过的那个时间
    scheduled_for: datetime | None
    started_at: datetime | None
    finished_at: datetime | None
    duration_ms: int | None
    exit_code: int | None
    message: str
    acknowledged: bool
    has_output: bool = False


class TaskRunOut(TaskRunBrief):
    output: str


class MissedRunOut(TaskRunBrief):
    """一条等用户确认的“未执行”记录，给启动后的弹窗用。"""

    task_name: str
    target: str
    host_name: str | None = None


class RunPage(BaseModel):
    items: list[TaskRunBrief]
    total: int
    page: int
    page_size: int


class MissedAckRequest(BaseModel):
    # 不传或者传空，表示全部标记为已看
    run_ids: list[int] | None = None


class MonitorCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    # 目前只支持 ping，以后加 tcp、http
    kind: str = Field(default="ping", pattern="^ping$")
    # IP 或域名
    target: str = Field(min_length=1, max_length=255)
    interval_seconds: int = Field(default=60, ge=10, le=86400)
    timeout_seconds: int = Field(default=3, ge=1, le=30)
    enabled: bool = True
    notes: str = Field(default="", max_length=1000)


class MonitorUpdate(BaseModel):
    """修改监测项。没写的项保持原样。"""

    name: str | None = Field(default=None, min_length=1, max_length=100)
    target: str | None = Field(default=None, min_length=1, max_length=255)
    interval_seconds: int | None = Field(default=None, ge=10, le=86400)
    timeout_seconds: int | None = Field(default=None, ge=1, le=30)
    enabled: bool | None = None
    notes: str | None = Field(default=None, max_length=1000)


class MonitorOut(OutModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    kind: str
    target: str
    interval_seconds: int
    timeout_seconds: int
    enabled: bool
    notes: str
    # unknown（还没测过）、up（正常）、down（不通）
    status: str
    # 连续失败了几次
    consecutive_failures: int
    last_checked_at: datetime | None
    # 最近一次正常是什么时候
    last_ok_at: datetime | None
    last_latency_ms: int | None
    # 最近一次失败的原因
    last_message: str
    # 停用后为空
    next_check_at: datetime | None
    # 现在是不是正在检测
    checking: bool = False
    created_at: datetime
    updated_at: datetime


class MonitorCheckOut(OutModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    ok: bool
    checked_at: datetime
    latency_ms: int | None
    message: str


class MonitorHistory(BaseModel):
    """一段时间的检测历史，给曲线和统计用。"""

    hours: int
    total: int
    ok_count: int
    fail_count: int
    avg_latency_ms: float | None
    max_latency_ms: int | None
    # 按时间从早到晚排列，点太多时做过抽样（失败的点都会保留）
    items: list[MonitorCheckOut]


class HostLogEntry(BaseModel):
    name: str
    path: str
    is_dir: bool


class HostLogBrowse(BaseModel):
    host_id: int
    path: str
    # 上一级目录，已经是根目录时为空
    parent: str | None
    entries: list[HostLogEntry]
    # 目录里一共有多少项（超过 500 项时 entries 只给前 500 个，truncated 为 true）
    total: int
    truncated: bool


class LogTail(BaseModel):
    """读到的日志内容。lines 按时间从早到晚排。"""

    lines: list[str]
    # 读取范围内一共有多少行
    total_lines: int
    # 关键字命中的行数（没填关键字时等于 total_lines）
    matched: int
    file_size: int
    # 文件比较大，只读取了末尾 512KB
    file_truncated: bool
    keyword: str


class HostLogTail(LogTail):
    path: str


class AppLogTail(LogTail):
    pass


Overview.model_rebuild()
