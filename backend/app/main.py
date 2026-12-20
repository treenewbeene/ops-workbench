"""后端入口。

开发时启动：  .venv\\Scripts\\uvicorn app.main:app --reload --port 8000
"""

import logging
from contextlib import asynccontextmanager
from typing import Awaitable, Callable

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import Response
from starlette.types import Scope

from . import database, netmon, scheduler
from .applog import remove_file_logging, setup_file_logging
from .bootstrap import DEFAULT_PASSWORD, DEFAULT_USERNAME, ensure_default_admin
from .config import get_settings
from .deps import origin_is_allowed
from .routers import auth, hosts, logfiles, logs, monitors, system, tasks, terminals
from .security import LoginThrottle, load_or_create_master_key

logger = logging.getLogger("ops_workbench")

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


class SPAStaticFiles(StaticFiles):
    """托管前端打包出来的页面。

    刷新 /hosts 这类由前端控制的地址时，磁盘上并没有对应的文件，
    这时返回首页，由前端决定显示哪个页面。
    """

    async def get_response(self, path: str, scope: Scope) -> Response:
        try:
            return await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            if exc.status_code != 404:
                raise
            return await super().get_response("index.html", scope)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    database.init_db()
    # 工作台自己的运行日志：同时写到 data/logs/app.log，在「日志管理」里能看
    app.state.applog_handler = setup_file_logging()
    logger.info("运维工作台启动")
    app.state.master_key = load_or_create_master_key(settings.secret_key_file)
    with Session(database.engine) as db:
        if ensure_default_admin(db):
            logger.warning(
                "已创建默认账号 %s，初始密码 %s，登录后请立即修改",
                DEFAULT_USERNAME,
                DEFAULT_PASSWORD,
            )
    # 定时任务的后台调度。测试或排错时用 OPS_DISABLE_SCHEDULER 关掉
    app.state.scheduler_task = await scheduler.start(app) if settings.scheduler_enabled else None
    # 网络监测的后台循环。测试或排错时用 OPS_DISABLE_MONITOR 关掉
    app.state.monitor_task = await netmon.start(app) if settings.monitor_enabled else None
    yield
    await netmon.stop(app.state.monitor_task)
    await scheduler.stop(app.state.scheduler_task)
    logger.info("运维工作台已停止")
    remove_file_logging(app.state.applog_handler)


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="运维工作台",
        version="0.4.0",
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.allowed_origins),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def origin_guard(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        """跨站请求保护：带登录 Cookie 的写操作，必须来自本站或明确允许的来源。"""
        if request.method not in SAFE_METHODS and request.url.path.startswith("/api"):
            if not origin_is_allowed(request.headers.get("origin"), request.headers.get("host", "")):
                return JSONResponse(status_code=403, content={"detail": "请求来源不被允许"})
        return await call_next(request)

    app.state.login_throttle = LoginThrottle(
        max_failures=settings.login_max_failures,
        lock_seconds=settings.login_lock_minutes * 60,
    )
    app.include_router(auth.router)
    app.include_router(hosts.router)
    app.include_router(hosts.groups_router)
    app.include_router(tasks.router)
    app.include_router(monitors.router)
    app.include_router(logfiles.router)
    app.include_router(terminals.router)
    app.include_router(logs.router)
    app.include_router(system.router)

    if (settings.static_dir / "index.html").is_file():
        app.mount("/", SPAStaticFiles(directory=str(settings.static_dir)), name="static")
    return app


app = create_app()
