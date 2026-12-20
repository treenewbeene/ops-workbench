"""网页终端：浏览器和后端之间的一条 WebSocket 连接，对应一条 SSH 连接。

浏览器发给后端的消息：
  {"type": "input",  "data": "ls\r\n"}              键盘输入
  {"type": "resize", "cols": 120, "rows": 40}       窗口大小变了
  {"type": "ping"}                                  心跳

后端发给浏览器的消息：
  {"type": "ready"}                                 SSH 已连上
  {"type": "data", "data": "..."}                   终端输出
  {"type": "closed", "exit_code": 0, "message": ""} 远端会话结束
  {"type": "error", "message": "..."}               连不上
  {"type": "pong"}
"""

import asyncio
import contextlib
import json
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from sqlalchemy.orm import Session

from .. import database
from ..audit import record_log
from ..config import get_settings
from ..deps import authenticate, origin_is_allowed
from ..models import Host, User, utcnow
from ..ssh import TerminalSession, describe_ssh_error

router = APIRouter(tags=["终端"])
logger = logging.getLogger("ops_workbench")


def _write_log(action: str, user: User, host: Host, ip: str, detail: dict | None) -> None:
    with Session(database.engine) as db:
        record_log(
            db,
            user=user,
            action=action,
            target_type="host",
            target_id=host.id,
            detail=detail,
            ip=ip,
        )
        db.commit()


async def _send(lock: asyncio.Lock, websocket: WebSocket, payload: dict) -> None:
    # 读 SSH 输出的任务和收键盘输入的主循环都会往浏览器发消息，加锁避免两边同时发
    async with lock:
        await websocket.send_json(payload)


async def _forward_output(
    session: TerminalSession, websocket: WebSocket, lock: asyncio.Lock
) -> None:
    """不停地读取 SSH 的输出，送给浏览器。"""
    try:
        while True:
            data = await session.read()
            if not data:
                code = await session.wait_exit()
                await _send(
                    lock, websocket, {"type": "closed", "exit_code": code, "message": "远程会话已结束"}
                )
                return
            await _send(lock, websocket, {"type": "data", "data": data})
    except asyncio.CancelledError:
        raise
    except (WebSocketDisconnect, RuntimeError):
        return  # 浏览器那边的连接已经断了
    except Exception as exc:
        with contextlib.suppress(Exception):
            await _send(lock, websocket, {"type": "closed", "message": f"连接中断：{describe_ssh_error(exc)}"})


def _clamp(value, default: int, low: int, high: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return max(low, min(high, number))


@router.websocket("/api/terminals/{host_id}")
async def terminal(websocket: WebSocket, host_id: int, rows: int = 24, cols: int = 80) -> None:
    settings = get_settings()

    origin = websocket.headers.get("origin")
    if not origin_is_allowed(origin, websocket.headers.get("host", "")):
        await websocket.close(code=4403)
        return

    # WebSocket 握手时浏览器会自动带上登录 Cookie，用它确认身份
    with Session(database.engine) as db:
        user = authenticate(db, websocket.cookies.get(settings.cookie_name))
    if user is None or user.must_change_password:
        await websocket.close(code=4401)
        return

    await websocket.accept()
    cols = _clamp(cols, 80, 1, 500)
    rows = _clamp(rows, 24, 1, 200)
    ip = websocket.client.host if websocket.client else ""
    lock = asyncio.Lock()

    with Session(database.engine) as db:
        host = db.get(Host, host_id)
    if host is None:
        await _send(lock, websocket, {"type": "error", "message": "主机不存在"})
        await websocket.close(code=4404)
        return

    session = TerminalSession(host, websocket.app.state.master_key, cols, rows)
    try:
        await session.open()
    except Exception as exc:
        message = describe_ssh_error(exc)
        await _send(lock, websocket, {"type": "error", "message": message})
        await websocket.close(code=4400)
        _write_log("terminal.open", user, host, ip, {"ok": False, "message": message})
        return

    _write_log("terminal.open", user, host, ip, {"ok": True})
    started = utcnow()
    await _send(lock, websocket, {"type": "ready"})
    pump = asyncio.create_task(_forward_output(session, websocket, lock))

    try:
        while True:
            raw = await websocket.receive_text()
            try:
                message = json.loads(raw)
            except ValueError:
                continue
            kind = message.get("type")
            if kind == "input":
                await session.write(str(message.get("data", "")))
            elif kind == "resize":
                session.resize(_clamp(message.get("cols"), cols, 1, 500), _clamp(message.get("rows"), rows, 1, 200))
            elif kind == "ping":
                await _send(lock, websocket, {"type": "pong"})
    except WebSocketDisconnect:
        pass
    except Exception as exc:
        logger.info("终端连接异常：%r", exc)
    finally:
        pump.cancel()
        with contextlib.suppress(Exception):
            await asyncio.gather(pump, return_exceptions=True)
        with contextlib.suppress(Exception):
            await session.close()
        _write_log(
            "terminal.close",
            user,
            host,
            ip,
            {"seconds": int((utcnow() - started).total_seconds())},
        )
