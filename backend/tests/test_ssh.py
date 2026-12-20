"""SSH 相关的单元测试：输出编码判断、错误提示。"""

import socket

import asyncssh

from app import ssh


def test_output_decoder_handles_utf8_split_across_chunks():
    decoder = ssh.OutputDecoder()
    data = "中文输出".encode("utf-8")
    # 一个汉字被切成了两段：先不急着解，等下一块到齐
    assert decoder.feed(data[:2]) == ""
    assert decoder.feed(data[2:]) == "中文输出"
    assert decoder.encoding == "utf-8"


def test_output_decoder_switches_to_gbk():
    # 先收到一段纯英文，之后才开始出现 GBK 的中文：这时要能改用 GBK
    decoder = ssh.OutputDecoder()
    assert decoder.feed(b"PS C:\\work> ") == "PS C:\\work> "
    assert decoder.feed("中文 Windows 命令行".encode("gbk")) == "中文 Windows 命令行"
    assert decoder.encoding == "gbk"


def test_output_decoder_handles_gbk_split_across_chunks():
    decoder = ssh.OutputDecoder()
    # “中”的 GBK 编码是 d6 d0，这里故意从中间切开
    assert decoder.feed("文".encode("gbk") + b"\xd6") == "文"
    assert decoder.feed(b"\xd0\r\n") == "中\r\n"
    assert decoder.encoding == "gbk"


def test_output_decoder_switches_back_to_utf8():
    decoder = ssh.OutputDecoder()
    assert decoder.feed("中文".encode("gbk")) == "中文"
    # 切换成 GBK 之后又收到纯英文：不算数，仍然按 GBK
    assert decoder.feed(b"hello\r\n") == "hello\r\n"
    assert decoder.encoding == "gbk"
    # 收到一段地道的 UTF-8 中文：切回 UTF-8
    assert decoder.feed("输出".encode("utf-8")) == "输出"
    assert decoder.encoding == "utf-8"


def test_output_decoder_survives_undecodable_bytes():
    decoder = ssh.OutputDecoder()
    text = decoder.feed(b"\xff\xfe\x00bad")
    assert "bad" in text


def test_describe_ssh_error():
    assert ssh.describe_ssh_error(asyncssh.HostKeyNotVerifiable("x")) == ssh.HOST_KEY_MISMATCH
    assert "密码" in ssh.describe_ssh_error(asyncssh.PermissionDenied("x"))
    assert "解析" in ssh.describe_ssh_error(socket.gaierror())
    assert "拒绝" in ssh.describe_ssh_error(ConnectionRefusedError())
    assert "超时" in ssh.describe_ssh_error(TimeoutError())
    assert "断线原因" in ssh.describe_ssh_error(asyncssh.ConnectionLost("断线原因"))
    assert "私钥" in ssh.describe_ssh_error(ValueError("bad key"))
    assert "出错了" in ssh.describe_ssh_error(RuntimeError("出错了"))
