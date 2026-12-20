"""数据库表结构。"""

import json
from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base
from .schedule import Schedule, describe


def utcnow() -> datetime:
    """当前的 UTC 时间。数据库里统一存不带时区的 UTC。"""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(256))
    # 首次启动生成的默认账号，必须先改密码才能使用其他功能
    must_change_password: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class HostGroup(Base):
    __tablename__ = "host_groups"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    hosts: Mapped[list["Host"]] = relationship(back_populates="group")


class Host(Base):
    __tablename__ = "hosts"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), index=True)
    # 分组被删除后，主机变成“未分组”，而不是跟着被删
    group_id: Mapped[int | None] = mapped_column(
        ForeignKey("host_groups.id", ondelete="SET NULL"), nullable=True
    )
    address: Mapped[str] = mapped_column(String(255))
    port: Mapped[int] = mapped_column(default=22)
    username: Mapped[str] = mapped_column(String(100))
    # 认证方式：password（密码）或 key（私钥）
    auth_type: Mapped[str] = mapped_column(String(16), default="password")
    # 主机密码或私钥，加密后存放；接口永远不会把它返回给前端
    secret_enc: Mapped[str | None] = mapped_column(Text, nullable=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    group: Mapped[HostGroup | None] = relationship(back_populates="hosts", lazy="joined")

    @property
    def group_name(self) -> str | None:
        return self.group.name if self.group else None

    @property
    def has_secret(self) -> bool:
        return bool(self.secret_enc)


class LoginSession(Base):
    __tablename__ = "login_sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    # 只存令牌的哈希值：数据库即使泄露，也拿不到能直接用的登录凭证
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    ip: Mapped[str] = mapped_column(String(64), default="")
    user_agent: Mapped[str] = mapped_column(String(255), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    expires_at: Mapped[datetime]


class OperationLog(Base):
    __tablename__ = "operation_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    # 用户名留一份快照：用户以后被删除了，日志还能看懂
    username: Mapped[str] = mapped_column(String(64), default="")
    action: Mapped[str] = mapped_column(String(32), index=True)
    target_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    target_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    detail_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    ip: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)

    @property
    def detail(self) -> dict | None:
        if not self.detail_json:
            return None
        try:
            return json.loads(self.detail_json)
        except ValueError:
            return None


class HostKey(Base):
    """第一次连接某台主机时记下它的公钥，之后每次连接都核对，防止连到假冒的机器。"""

    __tablename__ = "host_keys"
    __table_args__ = (UniqueConstraint("address", "port", name="uq_host_keys_address_port"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    address: Mapped[str] = mapped_column(String(255))
    port: Mapped[int] = mapped_column(default=22)
    public_key: Mapped[str] = mapped_column(Text)
    first_seen: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    last_seen: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class ScheduledTask(Base):
    """定时任务：到点在一台远程主机（或运行工作台的这台电脑）上执行一条命令。"""

    __tablename__ = "scheduled_tasks"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    # 在哪里执行：host（远程主机）或 local（运行工作台的这台电脑）
    target: Mapped[str] = mapped_column(String(16), default="host")
    # 主机被删除后，任务保留下来但会被停用，等用户重新选一台主机
    host_id: Mapped[int | None] = mapped_column(
        ForeignKey("hosts.id", ondelete="SET NULL"), nullable=True
    )
    command: Mapped[str] = mapped_column(Text)
    # 周期类型：interval（每隔 N 分钟）、daily（每天固定时间）、weekly（每周固定时间）、cron（Cron 表达式）
    schedule_kind: Mapped[str] = mapped_column(String(16), default="interval")
    interval_minutes: Mapped[int | None] = mapped_column(nullable=True)
    # 每天或每周的“几点几分”，格式 HH:MM，按本机时区
    at_time: Mapped[str | None] = mapped_column(String(5), nullable=True)
    # 每周的星期几，1 到 7 表示周一到周日
    weekday: Mapped[int | None] = mapped_column(nullable=True)
    cron: Mapped[str | None] = mapped_column(String(64), nullable=True)
    timeout_seconds: Mapped[int] = mapped_column(default=60)
    enabled: Mapped[bool] = mapped_column(default=True)
    # 停用后为空
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # 最近一次执行的结果：success / failed / error / timeout
    last_status: Mapped[str | None] = mapped_column(String(16), nullable=True)
    last_message: Mapped[str] = mapped_column(String(255), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    host: Mapped[Host | None] = relationship(lazy="joined")

    @property
    def host_name(self) -> str | None:
        return self.host.name if self.host else None

    @property
    def host_address(self) -> str | None:
        return self.host.address if self.host else None

    @property
    def schedule_text(self) -> str:
        return describe(Schedule.of(self))


class TaskRun(Base):
    """定时任务的一次执行。"""

    __tablename__ = "task_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    # 任务被删除时，它的执行记录也跟着删
    task_id: Mapped[int] = mapped_column(
        ForeignKey("scheduled_tasks.id", ondelete="CASCADE"), index=True
    )
    # 怎么触发的：schedule（到点自动执行）或 manual（手动点了执行）
    trigger: Mapped[str] = mapped_column(String(16))
    # running（执行中）、success、failed（退出码不是 0）、error（没能执行）、timeout、missed（到点时工作台没在运行）
    status: Mapped[str] = mapped_column(String(16), default="running", index=True)
    # 定时执行时原定的时间。错过时指错过的那个时间
    scheduled_for: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # 错过的执行没有开始时间
    started_at: Mapped[datetime | None] = mapped_column(DateTime, default=utcnow, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(nullable=True)
    exit_code: Mapped[int | None] = mapped_column(nullable=True)
    output: Mapped[str] = mapped_column(Text, default="")
    # 没执行成功的原因，比如连不上主机、执行超时
    message: Mapped[str] = mapped_column(String(255), default="")
    # “未执行”的记录，用户点过“知道了”或补跑之后记为已确认，不再弹窗提醒
    acknowledged: Mapped[bool] = mapped_column(default=False)

    @property
    def has_output(self) -> bool:
        return bool(self.output)


class NetMonitor(Base):
    """网络监测项：定期去 ping 一个地址，看它通不通、延迟多少。"""

    __tablename__ = "net_monitors"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    # 监测类型。目前只有 ping，以后会加 tcp（端口）、http（网址）
    kind: Mapped[str] = mapped_column(String(16), default="ping")
    # 要监测的地址：IP 或域名
    target: Mapped[str] = mapped_column(String(255))
    # 每隔多少秒检测一次
    interval_seconds: Mapped[int] = mapped_column(default=60)
    # 一次检测最多等多少秒
    timeout_seconds: Mapped[int] = mapped_column(default=3)
    enabled: Mapped[bool] = mapped_column(default=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    # 当前状态：unknown（还没测过）、up（正常）、down（连续失败到次数了，不通）
    status: Mapped[str] = mapped_column(String(16), default="unknown", index=True)
    # 连续失败了几次。满 3 次才把状态改成 down，避免网络抖动误报
    consecutive_failures: Mapped[int] = mapped_column(default=0)
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_ok_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_latency_ms: Mapped[int | None] = mapped_column(nullable=True)
    last_message: Mapped[str] = mapped_column(String(255), default="")
    # 停用后为空
    next_check_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class NetCheck(Base):
    """网络监测的一次检测结果。只保留最近 7 天。"""

    __tablename__ = "net_checks"

    id: Mapped[int] = mapped_column(primary_key=True)
    monitor_id: Mapped[int] = mapped_column(
        ForeignKey("net_monitors.id", ondelete="CASCADE"), index=True
    )
    checked_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    ok: Mapped[bool] = mapped_column(default=False)
    # 通的时候才有延迟
    latency_ms: Mapped[int | None] = mapped_column(nullable=True)
    # 不通的原因
    message: Mapped[str] = mapped_column(String(255), default="")


class AppState(Base):
    """零碎的全局状态，一行一个键值。目前只用来记调度器的上次检测时间。"""

    __tablename__ = "app_state"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(String(255))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
