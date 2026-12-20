"""网络探测：ping 一个地址，看它通不通、延迟多少毫秒。

直接调用系统自带的 ping 命令，不需要管理员权限，也不用额外装库。
"""

import asyncio
import math
import re
import subprocess
import sys
from dataclasses import dataclass

from .ssh import OutputDecoder


@dataclass
class PingResult:
    ok: bool
    latency_ms: int | None = None
    message: str = ""


# 延迟：Windows 中文是“时间=1ms”“时间<1ms”，英文是“time=1ms”，Linux 是“time=0.045 ms”
_LATENCY_RE = re.compile(r"(?:时间|time)\s*[=<]\s*([\d.]+)\s*ms", re.IGNORECASE)

# 输出里出现这些字样，说明没通（有的系统上没通时退出码也是 0，所以还要看输出）
_FAILURE_MARKERS = (
    "无法访问目标主机",
    "请求超时",
    "传输失败",
    "一般故障",
    "destination host unreachable",
    "request timed out",
    "transmit failed",
    "general failure",
    "100% packet loss",
    "100% 丢失",
)
# 域名解析不了
_DNS_MARKERS = (
    "could not find host",
    "找不到主机",
    "未知的名称或服务",
    "name or service not known",
    "temporary failure in name resolution",
    "unknown host",
    "ping: bad address",
)


def _decode(data: bytes | None) -> str:
    """把 ping 的输出转成文字。中文 Windows 是 GBK，Linux 是 UTF-8，和终端用同一套判断。"""
    if not data:
        return ""
    decoder = OutputDecoder()
    return decoder.feed(data) + decoder.flush()


def parse_ping_output(text: str, returncode: int) -> PingResult:
    """根据 ping 的输出和退出码，判断通没通、延迟多少。"""
    lowered = text.lower()
    if returncode == 0 and not any(marker in lowered for marker in _FAILURE_MARKERS):
        match = _LATENCY_RE.search(text)
        if match:
            try:
                return PingResult(True, latency_ms=max(1, round(float(match.group(1)))))
            except ValueError:
                pass
        # 退出码是 0 但没解析出时间（比如某些系统的本地回环显示为 0ms）：算通，只是没有延迟数字
        if "ttl=" in lowered:
            return PingResult(True, latency_ms=None)
        return PingResult(True, latency_ms=None)

    if any(marker in lowered for marker in _DNS_MARKERS):
        return PingResult(False, message="无法解析这个地址，请检查地址是否写对")
    if "destination host unreachable" in lowered or "无法访问目标主机" in text:
        return PingResult(False, message="目标不可达（对方网络不通，或中间设备回的报告）")
    if "request timed out" in lowered or "请求超时" in text or "100% packet loss" in lowered or "100% 丢失" in text:
        return PingResult(False, message="请求超时，对方没有响应")
    if "general failure" in lowered or "transmit failed" in lowered or "传输失败" in text:
        return PingResult(False, message="发送失败，请检查本机的网络连接")
    return PingResult(False, message="没有收到回复")


def _command(target: str, timeout: float) -> list[str]:
    """不同系统上 ping 的参数不太一样。"""
    if sys.platform == "win32":
        command = ["ping", "-n", "1", "-w", str(int(timeout * 1000))]
        if ":" in target:
            command.append("-6")
        return [*command, target]
    if sys.platform == "darwin":
        # macOS 的 -W 单位是毫秒
        return ["ping", "-c", "1", "-W", str(int(timeout * 1000)), target]
    # Linux：-W 单位是秒，至少 1 秒
    return ["ping", "-c", "1", "-W", str(max(1, math.ceil(timeout))), target]


def _ping_sync(target: str, timeout: float) -> PingResult:
    # Windows 的 ping 收到空字符串时会去 ping 本机，所以要单独拦一下
    if not target.strip():
        return PingResult(False, message="地址为空")
    # 不弹出黑色的命令行窗口
    options = {}
    if sys.platform == "win32":
        options["creationflags"] = subprocess.CREATE_NO_WINDOW
    try:
        completed = subprocess.run(
            _command(target, timeout),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=timeout + 3,
            **options,
        )
    except subprocess.TimeoutExpired:
        return PingResult(False, message=f"检测超时（超过 {int(timeout)} 秒还没有结果）")
    except FileNotFoundError:
        return PingResult(False, message="找不到系统自带的 ping 命令")
    except OSError as exc:
        return PingResult(False, message=f"无法执行 ping：{exc}")

    text = _decode(completed.stdout) + "\n" + _decode(completed.stderr)
    return parse_ping_output(text, completed.returncode)


async def ping_once(target: str, timeout: float) -> PingResult:
    """ping 一下 target，等 timeout 秒。放到工作线程里执行，不卡住其他请求。"""
    return await asyncio.to_thread(_ping_sync, target, timeout)
