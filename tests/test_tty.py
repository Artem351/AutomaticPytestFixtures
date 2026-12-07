import re
import socket
import threading
import time

import pytest

from pytest_stands.transport import SocketTty, TtyClosed, TtyError, TtyTimeout


@pytest.fixture
def tty(console):
    c = console()
    with SocketTty("127.0.0.1", c.port) as t:
        yield t


def test_open_and_close(console):
    t = SocketTty("127.0.0.1", console().port)
    assert not t.is_open
    t.open()
    assert t.is_open
    t.close()
    assert not t.is_open
    t.close()  # повторное закрытие ничего не делает


def test_with_closes_channel(console):
    with SocketTty("127.0.0.1", console().port) as t:
        assert t.is_open
    assert not t.is_open


def test_open_twice_rejected(tty):
    with pytest.raises(TtyError, match="уже открыт"):
        tty.open()


def test_operations_on_closed_channel_rejected(console):
    t = SocketTty("127.0.0.1", console().port)
    for op in (lambda: t.read(timeout=1), lambda: t.write(b"x"), lambda: t.read_until(b"$", timeout=1)):
        with pytest.raises(TtyError, match="не открыт"):
            op()


def test_connect_refused():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    with pytest.raises(TtyError, match="не удалось подключиться"):
        SocketTty("127.0.0.1", port, connect_timeout=1).open()


def test_read_returns_what_arrived(tty):
    assert tty.read(timeout=2) == b"$ "


def test_read_respects_size(tty):
    assert tty.read(1, timeout=2) == b"$"
    assert tty.read(timeout=2) == b" "


def test_read_timeout_when_nothing_arrives(tty):
    tty.read_until(b"$ ", timeout=2)
    with pytest.raises(TtyTimeout):
        tty.read(timeout=0.2)


def test_write_returns_size(tty):
    assert tty.write(b"true\n") == 5


def test_read_until_leaves_rest_in_buffer(tty):
    tty.write(b"true\n")
    assert tty.read_until(b"\r\n", timeout=2) == b"$ true\r\n"
    assert tty.read_until(b"$ ", timeout=2) == b"$ "


def test_read_until_regex(tty):
    tty.write(b"echo code_$?\n")
    assert tty.read_until(re.compile(rb"code_\d+"), timeout=2).endswith(b"code_0")


def test_read_until_timeout_keeps_received_data(tty):
    with pytest.raises(TtyTimeout):
        tty.read_until(b"never", timeout=0.3)
    assert tty.read(timeout=1) == b"$ "


def test_write_not_limited_by_read_timeout():
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    received = bytearray()

    def drain():
        conn, _ = server.accept()
        time.sleep(0.3)  # пока сервер не читает, буфер отправки клиента заполняется
        while chunk := conn.recv(1 << 20):
            received.extend(chunk)

    thread = threading.Thread(target=drain, daemon=True)
    thread.start()
    with SocketTty("127.0.0.1", server.getsockname()[1]) as t:
        with pytest.raises(TtyTimeout):
            t.read(timeout=0)
        assert t.write(b"x" * 5_000_000) == 5_000_000
    thread.join(timeout=5)
    server.close()
    assert len(received) == 5_000_000


def test_remote_close_is_tty_closed(tty):
    tty.write(b"poweroff\n")
    with pytest.raises(TtyClosed):
        tty.read_until(b"never", timeout=2)
