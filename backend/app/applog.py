"""工作台自己的运行日志：除了打到控制台，也写到数据目录下的 logs/app.log。

日志文件按大小轮转：单个文件最多 1MB，最多保留 3 个旧的（app.log.1 ~ app.log.3）。
每次请求的访问日志（uvicorn.access）不写进去，免得页面自动刷新把日志刷满。
"""

import logging
from logging.handlers import RotatingFileHandler

from .config import get_settings

APP_LOG_NAME = "ops_workbench"
FILE_LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"
FILE_LOG_DATEFMT = "%Y-%m-%d %H:%M:%S"
MAX_BYTES = 1_000_000
BACKUP_COUNT = 3


def app_log_path():
    """运行日志文件的路径：数据目录/logs/app.log"""
    return get_settings().data_dir / "logs" / "app.log"


# 这些 logger 的日志会写进文件：我们自己的，加上 uvicorn 的启动和报错
# （访问日志 uvicorn.access 不会传给 uvicorn 这个父 logger，所以不会被写进去）
_FILE_LOGGERS = ("uvicorn", APP_LOG_NAME)


def setup_file_logging() -> RotatingFileHandler:
    """挂上写文件的日志处理器，返回它（关闭时要用它摘下来）。"""
    path = app_log_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(
        path, maxBytes=MAX_BYTES, backupCount=BACKUP_COUNT, encoding="utf-8"
    )
    handler.setFormatter(logging.Formatter(FILE_LOG_FORMAT, FILE_LOG_DATEFMT))
    handler.setLevel(logging.INFO)
    # 我们自己的 logger 默认跟着根 logger 是 WARNING，调到 INFO，启动、恢复这类记录才能写下来
    logging.getLogger(APP_LOG_NAME).setLevel(logging.INFO)
    for name in _FILE_LOGGERS:
        logging.getLogger(name).addHandler(handler)
    return handler


def remove_file_logging(handler: RotatingFileHandler | None) -> None:
    if handler is None:
        return
    for name in _FILE_LOGGERS:
        logging.getLogger(name).removeHandler(handler)
    handler.close()
