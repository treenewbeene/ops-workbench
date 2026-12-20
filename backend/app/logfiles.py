"""日志管理：远程主机日志的目录浏览、读末尾、按关键字过滤，以及工作台运行日志的读取。

远程主机通过 SSH 自带的 SFTP 读文件，和终端用同一套主机凭据和主机密钥核对。
"""

import asyncio
import contextlib
import posixpath
import re
import stat

import asyncssh

from .applog import app_log_path
from .ssh import _connect_kwargs, describe_sftp_error, describe_ssh_error

READ_LIMIT = 512 * 1024  # 最多读取文件末尾这么多字节（512KB）
OP_TIMEOUT = 20  # 连上以后，一次目录浏览或读文件最多等多少秒
MAX_DIR_ENTRIES = 500  # 一个目录最多列出多少项
_WINDOWS_PATH = re.compile(r"^[A-Za-z]:/")


class LogFileError(Exception):
    """给用户看的错误提示，接口会把它变成 400。"""


def normalize_path(raw: str) -> str:
    """整理用户填的路径：反斜杠转正斜杠、去掉多余的斜杠，并检查必须是完整路径。"""
    path = (raw or "").strip().replace("\\", "/")
    if not path:
        raise LogFileError("请填写要查看的路径，例如 /var/log")
    path = re.sub(r"/+", "/", path)
    if re.fullmatch(r"[A-Za-z]:", path):
        path += "/"
    if not (path.startswith("/") or _WINDOWS_PATH.match(path)):
        raise LogFileError("请填写完整路径，例如 /var/log 或 C:/Windows/Logs")
    if len(path) > 1 and path.endswith("/") and not re.fullmatch(r"[A-Za-z]:/", path):
        path = path.rstrip("/")
    if len(path) > 4096:
        raise LogFileError("路径太长了")
    return path


def parent_path(path: str) -> str | None:
    """上一级目录。已经是根目录时返回 None。"""
    if path == "/" or re.fullmatch(r"[A-Za-z]:/", path):
        return None
    parent = posixpath.dirname(path)
    if not parent or parent == path:
        return None
    if re.fullmatch(r"[A-Za-z]:", parent):
        parent += "/"
    return parent


def _is_dir(attrs) -> bool:
    if getattr(attrs, "type", None) == asyncssh.FILEXFER_TYPE_DIRECTORY:
        return True
    permissions = getattr(attrs, "permissions", None)
    return bool(permissions and stat.S_ISDIR(permissions))


async def _connect(host, master_key):
    try:
        return await asyncssh.connect(**_connect_kwargs(host, master_key))
    except Exception as exc:
        raise LogFileError(describe_ssh_error(exc)) from None


async def _close(conn) -> None:
    conn.close()
    with contextlib.suppress(Exception):
        await conn.wait_closed()


async def browse_host_logs(host, master_key: bytes, raw_path: str) -> dict:
    """列出一台主机上某个目录里的子目录和文件。"""
    path = normalize_path(raw_path)
    conn = await _connect(host, master_key)
    try:
        async with asyncio.timeout(OP_TIMEOUT):
            try:
                async with conn.start_sftp_client() as sftp:
                    attrs = await sftp.stat(path)
                    if not _is_dir(attrs):
                        raise LogFileError("这个路径不是一个目录")
                    entries = []
                    for item in await sftp.readdir(path):
                        name = item.filename
                        if name in (".", ".."):
                            continue
                        entries.append({"name": name, "is_dir": _is_dir(item.attrs)})
            except asyncssh.SFTPError as exc:
                raise LogFileError(describe_sftp_error(exc)) from None
    except TimeoutError:
        raise LogFileError("读取目录超时，请稍后重试") from None
    finally:
        await _close(conn)

    # 文件夹排在前面，各自按名字排序
    entries.sort(key=lambda entry: (not entry["is_dir"], entry["name"].lower()))
    total = len(entries)
    prefix = path if path.endswith("/") else path + "/"
    items = [
        {"name": entry["name"], "path": prefix + entry["name"], "is_dir": entry["is_dir"]}
        for entry in entries[:MAX_DIR_ENTRIES]
    ]
    return {
        "path": path,
        "parent": parent_path(path),
        "entries": items,
        "total": total,
        "truncated": total > MAX_DIR_ENTRIES,
    }


async def tail_host_log(
    host, master_key: bytes, raw_path: str, *, lines: int, keyword: str, ignore_case: bool
) -> dict:
    """读取主机上某个日志文件的末尾，按关键字过滤，返回要显示的行和统计。"""
    path = normalize_path(raw_path)
    conn = await _connect(host, master_key)
    try:
        async with asyncio.timeout(OP_TIMEOUT):
            try:
                async with conn.start_sftp_client() as sftp:
                    attrs = await sftp.stat(path)
                    if _is_dir(attrs):
                        raise LogFileError("这是一个目录，请选择具体的日志文件")
                    size = attrs.size or 0
                    offset = max(0, size - READ_LIMIT)
                    async with sftp.open(path, "rb") as handle:
                        data = await handle.read(size - offset, offset=offset)
            except asyncssh.SFTPError as exc:
                raise LogFileError(describe_sftp_error(exc)) from None
    except TimeoutError:
        raise LogFileError("读取文件超时，请稍后重试") from None
    finally:
        await _close(conn)

    result = _shape_tail(
        data,
        file_size=size,
        file_truncated=offset > 0,
        lines=lines,
        keyword=keyword,
        ignore_case=ignore_case,
        drop_first_line=offset > 0,
    )
    result["path"] = path
    return result


def tail_app_log(*, lines: int, keyword: str, ignore_case: bool) -> dict:
    """读取工作台自己的运行日志文件的末尾（本地文件，不需要 SSH）。"""
    path = app_log_path()
    size = offset = 0
    data = b""
    try:
        with open(path, "rb") as file:
            file.seek(0, 2)
            size = file.tell()
            offset = max(0, size - READ_LIMIT)
            file.seek(offset)
            data = file.read(size - offset)
    except FileNotFoundError:
        pass
    return _shape_tail(
        data,
        file_size=size,
        file_truncated=offset > 0,
        lines=lines,
        keyword=keyword,
        ignore_case=ignore_case,
        drop_first_line=offset > 0,
    )


def decode_log_bytes(data: bytes) -> str:
    """日志文件一般是 UTF-8，中文 Windows 上的文本可能是 GBK；两种都试，都不行就替换非法字符。"""
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        try:
            return data.decode("gbk")
        except UnicodeDecodeError:
            return data.decode("utf-8", errors="replace")


def _shape_tail(
    data: bytes,
    *,
    file_size: int,
    file_truncated: bool,
    lines: int,
    keyword: str,
    ignore_case: bool,
    drop_first_line: bool,
) -> dict:
    """把读到的字节拆成行，按关键字过滤，取最后 lines 行。"""
    if b"\x00" in data[:4096]:
        raise LogFileError("这看起来不是文本文件，无法按行显示")
    text = decode_log_bytes(data)
    if drop_first_line:
        # 只读了文件末尾一部分时，第一行多半是被截断的半行，丢掉
        newline = text.find("\n")
        text = text[newline + 1 :] if newline >= 0 else ""
    all_lines = text.splitlines()
    total_lines = len(all_lines)
    word = (keyword or "").strip()
    if word:
        if ignore_case:
            lowered = word.lower()
            matched_lines = [line for line in all_lines if lowered in line.lower()]
        else:
            matched_lines = [line for line in all_lines if word in line]
    else:
        matched_lines = all_lines
    shown = matched_lines[-lines:] if lines > 0 else []
    return {
        "lines": shown,
        "total_lines": total_lines,
        "matched": len(matched_lines),
        "file_size": file_size,
        "file_truncated": file_truncated,
        "keyword": word,
    }
