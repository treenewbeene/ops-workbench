"""SSH 连接：测试连通性、打开交互式终端、核对主机密钥。"""

import asyncio
import socket
import time
from collections.abc import Callable
from dataclasses import dataclass

import asyncssh
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from . import database
from .models import Host, HostKey, utcnow
from .security import decode_secret

CONNECT_TIMEOUT = 10  # 建立连接最多等多少秒
KEEPALIVE_INTERVAL = 30  # 每隔多少秒发一次保活消息，防止连接被中间的网络设备掐断
READ_CHUNK = 4096

HOST_KEY_MISMATCH = (
    "这台主机的密钥和第一次连接时记录的不一样。可能是主机重装了系统，也可能是连接被劫持。"
    "确认主机没有问题后，可以清除已记录的密钥再连一次。"
)


@dataclass
class ProbeResult:
    ok: bool
    seconds: float
    message: str


class _HostKeyChecker(asyncssh.SSHClient):
    """在发送密码之前先核对服务器身份。"""

    def __init__(self, check: Callable[[str], bool]) -> None:
        super().__init__()
        self._check = check

    def validate_host_public_key(self, host, addr, port, key) -> bool:
        return self._check(key.export_public_key("openssh").decode("ascii").strip())


def remember_or_verify_host_key(address: str, port: int, key_line: str) -> bool:
    """第一次遇到这台主机时记下它的公钥；之后每次连接都和记录比对。

    返回 True 表示可以信任。这个函数在 SSH 握手阶段被调用，此时还没有发送密码，
    所以即使连到了假冒的机器，密码也不会泄露。
    """
    with Session(database.engine) as db:
        record = db.execute(
            select(HostKey).where(HostKey.address == address, HostKey.port == port)
        ).scalar_one_or_none()
        if record is None:
            db.add(HostKey(address=address, port=port, public_key=key_line))
            db.commit()
            return True
        if record.public_key != key_line:
            return False
        record.last_seen = utcnow()
        db.commit()
        return True


def forget_host_key(host: Host) -> None:
    """清除已记录的主机密钥。主机重装系统后密钥会变，这时需要先清除再连接。"""
    with Session(database.engine) as db:
        db.execute(
            delete(HostKey).where(HostKey.address == host.address, HostKey.port == host.port)
        )
        db.commit()


def _connect_kwargs(host: Host, master_key: bytes) -> dict:
    secret = decode_secret(master_key, host.secret_enc or "")
    kwargs = {
        "host": host.address,
        "port": host.port,
        "username": host.username,
        # 不读本机的 ~/.ssh/known_hosts，由我们自己的记录来核对
        "known_hosts": asyncssh.SSHKnownHosts(),
        "client_factory": lambda: _HostKeyChecker(
            lambda key: remember_or_verify_host_key(host.address, host.port, key)
        ),
        "connect_timeout": CONNECT_TIMEOUT,
        "keepalive_interval": KEEPALIVE_INTERVAL,
    }
    if secret.get("auth_type") == "key":
        kwargs["client_keys"] = [
            asyncssh.import_private_key(
                secret["private_key"], passphrase=secret.get("passphrase")
            )
        ]
    else:
        kwargs["password"] = secret.get("password")
    return kwargs


def describe_ssh_error(exc: Exception) -> str:
    """把连接过程中可能出现的各种错误，翻译成看得懂的提示。"""
    if isinstance(exc, asyncssh.HostKeyNotVerifiable):
        return HOST_KEY_MISMATCH
    if isinstance(exc, asyncssh.PermissionDenied):
        return "用户名或密码不正确，或者这个账号不允许登录"
    if isinstance(exc, socket.gaierror):
        return "地址无法解析，请检查主机地址是否写对"
    if isinstance(exc, ConnectionRefusedError):
        return "连接被拒绝，请检查端口是否正确、SSH 服务是否开启"
    if isinstance(exc, TimeoutError):
        return "连接超时，请检查网络和防火墙"
    if isinstance(exc, OSError):
        return f"无法连接：{exc.strerror or exc}"
    if isinstance(exc, asyncssh.Error):
        return f"SSH 连接失败：{exc.reason}"
    if isinstance(exc, ValueError):
        return "私钥无法使用，请检查私钥内容和口令"
    return f"连接失败：{exc}"


async def probe_host(host: Host, master_key: bytes) -> ProbeResult:
    """试着登录一次，看这台主机能不能连上、凭据对不对。"""
    started = time.monotonic()
    try:
        conn = await asyncssh.connect(**_connect_kwargs(host, master_key))
    except Exception as exc:
        return ProbeResult(False, time.monotonic() - started, describe_ssh_error(exc))
    seconds = time.monotonic() - started
    version = conn.get_extra_info("server_version") or "SSH"
    conn.close()
    return ProbeResult(True, seconds, f"连接成功（{version}）")


def _decode_chunk(buffer: bytes, encoding: str) -> tuple[str, bytes]:
    """尽量完整地解码一段输出。

    末尾如果有被切成两半的多字节字符，先留着不解（返回值的第二项），等下一块到齐再解。
    遇到其他解不了的情况就抛出 UnicodeDecodeError，交给调用方处理。
    """
    try:
        return buffer.decode(encoding), b""
    except UnicodeDecodeError as exc:
        # UTF-8 被切断时报 “unexpected end of data”，GBK 被切断时报 “incomplete multibyte sequence”
        cut_at_end = exc.reason in ("unexpected end of data", "incomplete multibyte sequence")
        if cut_at_end and exc.end == len(buffer):
            return buffer[: exc.start].decode(encoding), buffer[exc.start :]
        raise


class OutputDecoder:
    """把终端的字节输出转成文字。

    Linux 服务器用 UTF-8，中文 Windows 的命令行用 GBK。每一块输出都先按当前使用的
    编码来解，解不了就换另一种，所以两种环境都能正常显示。encoding 是当前认定的编码，
    键盘输入也按它来编码。
    """

    def __init__(self) -> None:
        self.encoding = "utf-8"
        self._tail = b""

    def feed(self, data: bytes) -> str:
        buffer = self._tail + data
        self._tail = b""
        if not buffer:
            return ""

        if self.encoding == "gbk" and not buffer.isascii():
            # 远端也可能改用 UTF-8 了（比如执行了一个输出 UTF-8 的程序）：能按 UTF-8 解就切回去
            try:
                text, self._tail = _decode_chunk(buffer, "utf-8")
                self.encoding = "utf-8"
                return text
            except UnicodeDecodeError:
                pass

        try:
            text, self._tail = _decode_chunk(buffer, self.encoding)
            return text
        except UnicodeDecodeError:
            if self.encoding == "utf-8":
                # 不是被切断的，而是真的不是 UTF-8：多半是中文 Windows 的命令行，改用 GBK
                self.encoding = "gbk"
                try:
                    text, self._tail = _decode_chunk(buffer, "gbk")
                    return text
                except UnicodeDecodeError:
                    pass
            # 两种编码都解不了（比如输出了二进制内容），能解多少解多少
            return buffer.decode(self.encoding, errors="replace")


class TerminalSession:
    """一条打开的 SSH 终端：把浏览器的输入送去服务器，把服务器的输出读回来。"""

    def __init__(self, host: Host, master_key: bytes, cols: int, rows: int) -> None:
        self._kwargs = _connect_kwargs(host, master_key)
        self._size = (cols, rows)
        self._decoder = OutputDecoder()
        self.conn = None
        self.process = None

    async def open(self) -> None:
        self.conn = await asyncssh.connect(**self._kwargs)
        self.process = await self.conn.create_process(
            term_type="xterm", term_size=self._size, encoding=None
        )

    async def read(self) -> str:
        """读取一批输出并转成文字。返回空字符串表示远端的会话已经结束。"""
        return self._decoder.feed(await self.process.stdout.read(READ_CHUNK))

    async def write(self, text: str) -> None:
        # 键盘输入按和输出相同的编码送过去，远端才能正确理解中文
        self.process.stdin.write(text.encode(self._decoder.encoding, errors="replace"))
        await self.process.stdin.drain()

    def resize(self, cols: int, rows: int) -> None:
        self.process.change_terminal_size(cols, rows)

    async def wait_exit(self) -> int | None:
        """等远端程序退出并返回它的退出码。

        两秒内没等到就返回 None：有的服务器在程序退出后不会马上关闭通道，
        但输出已经读完，说明会话确实结束了。
        """
        try:
            await asyncio.wait_for(self.process.wait(), timeout=2)
        except TimeoutError:
            return None
        return self.process.exit_status

    async def close(self) -> None:
        if self.process is not None:
            self.process.close()
        if self.conn is not None:
            self.conn.close()
            await self.conn.wait_closed()
