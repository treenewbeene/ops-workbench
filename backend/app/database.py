"""数据库连接。"""

from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.engine import URL, Engine
from sqlalchemy.orm import DeclarativeBase

from .config import get_settings


class Base(DeclarativeBase):
    """所有表模型的基类。"""


def make_engine(database_path: Path) -> Engine:
    engine = create_engine(
        URL.create("sqlite+pysqlite", database=str(database_path)),
        connect_args={"check_same_thread": False},
        pool_pre_ping=True,
    )

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record):
        # SQLite 默认不检查外键，这里打开；WAL 模式让读写同时进行时更顺畅
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.close()

    return engine


# 连接池是全局的。其他模块在使用时写 database.engine，这样测试里切换数据目录后也能拿到新的
engine = make_engine(get_settings().database_path)


def reset_engine() -> Engine:
    """按当前配置重新创建连接池。测试切换数据目录时用。"""
    global engine
    engine.dispose()
    engine = make_engine(get_settings().database_path)
    return engine


def init_db() -> None:
    """建表。已经存在的表不会被改动。"""
    from . import models  # noqa: F401  导入模型，表结构才会登记到 Base 上

    get_settings().data_dir.mkdir(parents=True, exist_ok=True)
    Base.metadata.create_all(engine)
