"""网络探测的单元测试：解析各种系统的 ping 输出，以及对本机回环地址做一次真实的 ping。"""

from app.netprobe import parse_ping_output, ping_once

# ---------- 解析 ping 的输出 ----------

WINDOWS_CHINESE_OK = """正在 Ping 127.0.0.1 具有 32 字节的数据:
来自 127.0.0.1 的回复: 字节=32 时间<1ms TTL=128

127.0.0.1 的 Ping 统计信息:
    数据包: 已发送 = 1，已接收 = 1，丢失 = 0 (0% 丢失)，
往返行程的估计时间(以毫秒为单位):
    最短 = 0ms，最长 = 0ms，平均 = 0ms
"""

WINDOWS_CHINESE_TIMEOUT = """正在 Ping 192.0.2.1 具有 32 字节的数据:
请求超时。 

192.0.2.1 的 Ping 统计信息:
    数据包: 已发送 = 1，已接收 = 0，丢失 = 1 (100% 丢失)，
"""

WINDOWS_ENGLISH_OK = """Pinging 127.0.0.1 with 32 bytes of data:
Reply from 127.0.0.1: bytes=32 time=2ms TTL=128
"""

LINUX_OK = """PING 127.0.0.1 (127.0.0.1) 56(84) bytes of data.
64 bytes from 127.0.0.1: icmp_seq=1 ttl=64 time=0.045 ms

--- 127.0.0.1 ping statistics ---
1 packets transmitted, 1 received, 0% packet loss, time 0ms
rtt min/avg/max/mdev = 0.045/0.045/0.045/0.000 ms
"""

LINUX_TIMEOUT = """PING 192.0.2.1 (192.0.2.1) 56(84) bytes of data.

--- 192.0.2.1 ping statistics ---
1 packets transmitted, 0 received, 100% packet loss, time 0ms
"""


def test_windows_chinese_output():
    result = parse_ping_output(WINDOWS_CHINESE_OK, 0)
    assert result.ok is True
    assert result.latency_ms == 1  # “时间<1ms”按 1 毫秒算

    # 把时间改成 23ms
    result = parse_ping_output(WINDOWS_CHINESE_OK.replace("时间<1ms", "时间=23ms"), 0)
    assert result.ok is True and result.latency_ms == 23


def test_windows_english_output():
    result = parse_ping_output(WINDOWS_ENGLISH_OK, 0)
    assert result.ok is True and result.latency_ms == 2


def test_linux_output():
    result = parse_ping_output(LINUX_OK, 0)
    assert result.ok is True and result.latency_ms == 1  # 0.045ms 四舍五入成 1，最小也是 1

    result = parse_ping_output(LINUX_OK.replace("time=0.045 ms", "time=12.6 ms"), 0)
    assert result.ok is True and result.latency_ms == 13


def test_failures_have_readable_messages():
    timeout = parse_ping_output(WINDOWS_CHINESE_TIMEOUT, 1)
    assert timeout.ok is False and "超时" in timeout.message
    assert timeout.latency_ms is None

    linux_timeout = parse_ping_output(LINUX_TIMEOUT, 1)
    assert linux_timeout.ok is False and "超时" in linux_timeout.message

    dns = parse_ping_output("Ping 请求找不到主机 no-such-host.invalid。请检查该名称，然后重试。", 1)
    assert dns.ok is False and "解析" in dns.message

    dns_linux = parse_ping_output("ping: no-such-host.invalid: Name or service not known", 2)
    assert dns_linux.ok is False and "解析" in dns_linux.message

    # 有的系统上“目标不可达”退出码也是 0，不能只看退出码
    unreachable = parse_ping_output(
        "正在 Ping 192.168.1.20 具有 32 字节的数据:\n来自 192.168.1.1 的回复: 无法访问目标主机。", 0
    )
    assert unreachable.ok is False and "不可达" in unreachable.message

    unreachable_en = parse_ping_output("Reply from 10.0.0.1: Destination host unreachable.", 0)
    assert unreachable_en.ok is False and "不可达" in unreachable_en.message

    general = parse_ping_output("PING: 传输失败。常见故障。", 1)
    assert general.ok is False

    other = parse_ping_output("some unexpected output", 1)
    assert other.ok is False and other.message


def test_reply_without_latency_is_still_ok():
    text = "Pinging 127.0.0.1 with 32 bytes of data:\nReply from 127.0.0.1: bytes=32 TTL=128"
    result = parse_ping_output(text, 0)
    assert result.ok is True and result.latency_ms is None


# ---------- 真实 ping 一次（只连本机和不存在的域名，不依赖外网） ----------


def test_ping_loopback_succeeds():
    import asyncio

    result = asyncio.run(ping_once("127.0.0.1", 2))
    assert result.ok is True, result.message
    # 有的系统上 127.0.0.1 的延迟解析不出来，但通不通一定是对的
    assert result.latency_ms is None or result.latency_ms >= 1


def test_ping_unresolvable_host_fails():
    import asyncio

    result = asyncio.run(ping_once("no-such-host.invalid", 2))
    assert result.ok is False
    assert result.message


def test_ping_empty_target_fails_gracefully():
    import asyncio

    # 空字符串交给系统 ping 会立刻报错，不应该抛异常出来
    result = asyncio.run(ping_once("", 1))
    assert result.ok is False and result.message
