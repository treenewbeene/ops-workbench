"""模拟 SSH 服务器：用来在本机测试网页终端、定时任务和日志管理。

它不依赖任何外部服务器：连上来以后进入的是这台电脑自己的命令行
（Windows 上是 PowerShell，Linux/macOS 上是 bash）。
通过它执行单条命令（定时任务）时，用的是本机默认的命令行，Windows 上是 cmd。
它还提供只读的 SFTP，可以浏览本机目录、读文件（日志管理用），但不能修改文件。

手动启动（在 backend 目录下）：

    .venv\\Scripts\\python mock_ssh_server.py

默认监听 127.0.0.1:2222，账号 tester，密码 secret。
在工作台的“新增主机”里填上这个地址、端口、账号和密码，就能打开终端。

自动测试也会用这里的 MockServerThread。
"""

import argparse
import asyncio
import contextlib
import hmac
import os
import sys
import threading
from pathlib import Path

import asyncssh

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 2222
DEFAULT_USERNAME = "tester"
DEFAULT_PASSWORD = "secret"
# 固定保存主机密钥，这样每次启动后密钥不变，工作台里记录的密钥一直有效
DEFAULT_HOST_KEY_FILE = Path(__file__).resolve().parent / "data" / "mock_host_key"
READ_CHUNK = 4096


def default_shell() -> tuple[list[str], bool]:
    """返回（启动命令行用的命令，要不要替它回显用户的输入）。

    通过管道运行的命令行里，用户敲的字不会自动显示出来。PowerShell 自己会显示
    提示符和命令，bash 不会，所以 bash 需要模拟服务替它显示。
    """
    if sys.platform == "win32":
        return ["powershell.exe", "-NoProfile", "-NoLogo"], False
    return [os.environ.get("SHELL") or "/bin/bash", "-i"], True


def _echoable(data: bytes) -> bytes:
    """只保留能看见的字符和换行，去掉 Ctrl+C 这类控制字符。"""
    text = data.decode("utf-8", errors="replace")
    return "".join(ch for ch in text if ch.isprintable() or ch in "\r\n").encode("utf-8")


class MockSSHServer(asyncssh.SSHServer):
    def __init__(self, username: str, password: str, public_key=None) -> None:
        self._username = username
        self._password = password
        self._public_key = public_key

    def password_auth_supported(self) -> bool:
        return True

    def validate_password(self, username: str, password: str) -> bool:
        return hmac.compare_digest(username, self._username) and hmac.compare_digest(
            password, self._password
        )

    def public_key_auth_supported(self) -> bool:
        return self._public_key is not None

    def validate_public_key(self, username: str, key) -> bool:
        if self._public_key is None:
            return False
        return hmac.compare_digest(
            key.export_public_key(), self._public_key.export_public_key()
        )


class ReadOnlySFTPServer(asyncssh.SFTPServer):
    """只读的 SFTP：可以列目录、读文件（日志管理要用），但不能写、删、改名。

    模拟 SSH 服务只在本机测试和演示时用，所以不限制能读哪些目录。
    """

    def _deny(self, *args, **kwargs):
        raise asyncssh.SFTPPermissionDenied("模拟 SSH 服务的文件访问是只读的，不能修改文件")

    def open(self, path, pflags, attrs):
        write_flags = (
            asyncssh.FXF_WRITE
            | asyncssh.FXF_APPEND
            | asyncssh.FXF_CREAT
            | asyncssh.FXF_TRUNC
            | asyncssh.FXF_EXCL
        )
        if pflags & write_flags:
            self._deny()
        return super().open(path, pflags, attrs)

    # v5 及以上版本的打开文件方式比较复杂，这里直接不允许
    open56 = _deny
    write = _deny
    setstat = _deny
    lsetstat = _deny
    fsetstat = _deny
    remove = _deny
    mkdir = _deny
    rmdir = _deny
    rename = _deny
    posix_rename = _deny
    symlink = _deny
    link = _deny
    lock = _deny
    unlock = _deny
    fsync = _deny


async def _session_handler(shell: list[str], echo_input: bool, stdin, stdout, stderr) -> None:
    """处理一个普通的 SSH 会话：带命令就执行命令，没带命令就开交互式终端。"""
    # 客户端带了一条命令（SSH 的 exec 请求，定时任务就是这样执行的）：执行这条命令并告诉它退出码。
    # 没带命令，说明要的是一个交互式终端
    command = stdout.channel.get_command()
    if command is None:
        return await _run_shell(shell, echo_input, stdin, stdout, stderr)
    await _run_command(command, stdout)


async def _run_command(command, stdout) -> None:
    """用本机的命令行执行一条命令（Windows 上是 cmd）。"""
    process = await asyncio.create_subprocess_shell(
        command,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    try:
        # 把命令的输出送给 SSH 客户端。客户端中途断开了（比如执行超时）也没关系：
        # 输出送不出去，等命令自己结束后再把进程收掉
        while True:
            data = await process.stdout.read(READ_CHUNK)
            if not data:
                break
            with contextlib.suppress(Exception):
                stdout.write(data)
                await stdout.drain()
        await process.wait()
        # 把退出码告诉客户端。这一步会顺带关闭通道，客户端才知道命令执行完了
        with contextlib.suppress(Exception):
            stdout.channel.exit(process.returncode)
    finally:
        if process.returncode is None:
            process.kill()
        await process.wait()


async def _run_shell(shell: list[str], echo_input: bool, stdin, stdout, stderr) -> None:
    process = await asyncio.create_subprocess_exec(
        *shell,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    feed = asyncio.create_task(_feed_input(echo_input, process, stdin, stdout))
    try:
        # 把本机命令行的输出送回 SSH 客户端。输出读完说明命令行已经退出，这条会话也该结束了
        while True:
            data = await process.stdout.read(READ_CHUNK)
            if not data:
                break
            stdout.write(data)
            await stdout.drain()
        # 输出读完说明命令行已经退出。关闭通道，客户端才会知道会话结束了
        stdout.close()
        await stdout.wait_closed()
    finally:
        feed.cancel()
        if process.returncode is None:
            process.kill()
        await process.wait()


async def _feed_input(echo_input: bool, process, stdin, stdout) -> None:
    """把 SSH 客户端发来的按键，转交给本机命令行。"""
    while True:
        try:
            data = await stdin.read(READ_CHUNK)
        except (asyncssh.BreakReceived, asyncssh.SignalReceived, asyncssh.TerminalSizeChanged):
            continue  # 窗口大小变化这类事件在这里用不上，忽略
        if not data:
            break  # 客户端关闭了输入
        # 浏览器里按回车发来的是单独一个回车符，通过管道读入的命令行只认“回车 + 换行”
        data = data.replace(b"\r\n", b"\r").replace(b"\r", b"\r\n")
        if echo_input:
            stdout.write(_echoable(data))
            await stdout.drain()
        process.stdin.write(data)
        await process.stdin.drain()


def _load_or_create_host_key(path: Path | None):
    if path and path.is_file():
        return asyncssh.import_private_key(path.read_text(encoding="utf-8"))
    key = asyncssh.generate_private_key("ssh-ed25519")
    if path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(key.export_private_key("openssh").decode("ascii"), encoding="utf-8")
    return key


async def start_mock_server(
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
    username: str = DEFAULT_USERNAME,
    password: str = DEFAULT_PASSWORD,
    host_key_file: Path | None = None,
    shell: list[str] | None = None,
    echo_input: bool | None = None,
    public_key=None,
):
    """启动模拟 SSH 服务，返回 asyncssh 的监听对象。port 传 0 表示让系统随便挑一个空闲端口。"""
    if shell is None or echo_input is None:
        default_cmd, default_echo = default_shell()
        shell = shell or default_cmd
        if echo_input is None:
            echo_input = default_echo
    host_key = _load_or_create_host_key(host_key_file)

    async def session_factory(stdin, stdout, stderr) -> None:
        await _session_handler(shell, echo_input, stdin, stdout, stderr)

    # 传了 session_factory 和 sftp_factory 以后，asyncssh 不再调用 session_requested()，
    # 终端/执行命令由 session_factory 处理，日志管理用的 SFTP 由 sftp_factory 处理
    return await asyncssh.create_server(
        lambda: MockSSHServer(username, password, public_key),
        host,
        port,
        server_host_keys=[host_key],
        encoding=None,
        session_factory=session_factory,
        sftp_factory=ReadOnlySFTPServer,
    )


class MockServerThread(threading.Thread):
    """在后台线程里运行一个模拟 SSH 服务，给自动测试用。

    调用 start_and_wait() 之后，实际的监听端口在 self.port 里。
    """

    def __init__(
        self,
        username: str = DEFAULT_USERNAME,
        password: str = DEFAULT_PASSWORD,
        public_key=None,
    ) -> None:
        super().__init__(daemon=True, name="mock-ssh-server")
        self.username = username
        self.password = password
        self.port = 0
        self._public_key = public_key
        self._ready = threading.Event()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._stop_event: asyncio.Event | None = None

    def start_and_wait(self, timeout: float = 15) -> "MockServerThread":
        self.start()
        if not self._ready.wait(timeout):
            raise RuntimeError("模拟 SSH 服务没能启动")
        return self

    def run(self) -> None:
        asyncio.run(self._main())

    async def _main(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._stop_event = asyncio.Event()
        server = await start_mock_server(
            port=0, username=self.username, password=self.password, public_key=self._public_key
        )
        self.port = server.get_port()
        self._ready.set()
        await self._stop_event.wait()
        server.close()
        await server.wait_closed()

    def stop(self) -> None:
        if self._loop is not None and self._stop_event is not None:
            self._loop.call_soon_threadsafe(self._stop_event.set)
        self.join(timeout=5)


def main() -> None:
    parser = argparse.ArgumentParser(description="在本机运行一个模拟 SSH 服务，用来测试网页终端")
    parser.add_argument("--host", default=DEFAULT_HOST, help="监听地址，默认 127.0.0.1")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="监听端口，默认 2222")
    parser.add_argument("--username", default=DEFAULT_USERNAME, help="登录账号，默认 tester")
    parser.add_argument("--password", default=DEFAULT_PASSWORD, help="登录密码，默认 secret")
    args = parser.parse_args()

    async def run() -> None:
        server = await start_mock_server(
            args.host,
            args.port,
            args.username,
            args.password,
            host_key_file=DEFAULT_HOST_KEY_FILE,
        )
        print(f"模拟 SSH 服务已启动：{args.host}:{args.port}，账号 {args.username}，密码 {args.password}")
        print("在工作台的“新增主机”里填上面的地址、端口、账号和密码，就能打开终端。")
        print("按 Ctrl+C 停止。")
        try:
            await server.serve_forever()
        finally:
            server.close()

    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        print("\n模拟 SSH 服务已停止")


if __name__ == "__main__":
    main()
