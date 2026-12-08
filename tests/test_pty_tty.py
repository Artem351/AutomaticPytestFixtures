import os
import shutil
import subprocess

import pytest

from pytest_stands.shell import TtyShell
from pytest_stands.transport import PtyTty, TtyClosed, TtyError, TtyTimeout

pytestmark = pytest.mark.skipif(not hasattr(os, "openpty"), reason="PTY есть только на POSIX")


@pytest.fixture
def tty():
    t = PtyTty()
    t.open()
    yield t
    t.close()


def test_open_gives_slave_and_close_releases_it():
    t = PtyTty()
    assert t.slave is None
    t.open()
    slave = t.slave
    assert t.is_open and slave is not None
    t.close()
    assert not t.is_open and t.slave is None
    with pytest.raises(OSError):
        os.fstat(slave)


def test_open_twice_rejected(tty):
    with pytest.raises(TtyError, match="уже открыт"):
        tty.open()


def test_read_what_process_wrote(tty):
    os.write(tty.slave, b"boot\n")
    assert tty.read(timeout=1) == b"boot\n"


def test_bytes_pass_unchanged(tty):
    tty.write(b"\x03\r\n")
    assert os.read(tty.slave, 3) == b"\x03\r\n"


def test_read_until(tty):
    os.write(tty.slave, b"login: ")
    assert tty.read_until(b"login: ", timeout=1) == b"login: "


def test_read_timeout(tty):
    with pytest.raises(TtyTimeout):
        tty.read(timeout=0.05)


def test_other_side_closed(tty):
    os.write(tty.slave, b"bye")
    assert tty.read(timeout=1) == b"bye"
    tty.close_slave()
    with pytest.raises(TtyClosed):
        tty.read(timeout=1)


@pytest.mark.skipif(shutil.which("sh") is None, reason="нужен sh")
def test_shell_over_pty(tty):
    process = subprocess.Popen(["sh"], stdin=tty.slave, stdout=tty.slave, stderr=tty.slave,
                               start_new_session=True)
    tty.close_slave()
    try:
        shell = TtyShell(tty, timeout=5)
        result = shell.run("echo hi")
        assert result.output == "hi\n" and result.ok
        assert shell.run("false").exit_code == 1
    finally:
        process.kill()
        process.wait()
