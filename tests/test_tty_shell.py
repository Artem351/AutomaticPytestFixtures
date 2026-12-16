from datetime import timezone

import pytest

from pytest_stands.shell import CommandFailed, CommandTimeout, ShellError, TtyShell
from pytest_stands.transport import SocketTty, TtyClosed

COMMANDS = {
    "uname": ("Linux\n", 0),
    "ls /etc": ("hosts\npasswd\n", 0),
    "printf hi": ("hi", 0),
    "cat /nope": ("cat: /nope: No such file or directory\n", 1),
    "build": ("done\n", 0, 0.3),
}


@pytest.fixture
def make_shell(console):
    opened = []

    def make(echo=True, timeout=5, newline="\r\n"):
        tty = SocketTty("127.0.0.1", console(COMMANDS, echo=echo, newline=newline).port)
        tty.open()
        opened.append(tty)
        return TtyShell(tty, timeout=timeout)

    yield make
    for tty in opened:
        tty.close()


@pytest.fixture
def shell(make_shell):
    return make_shell()


def test_output_and_exit_code(shell):
    result = shell.run("uname")
    assert result.output == "Linux\n"
    assert result.exit_code == 0
    assert result.ok
    assert result.command == "uname"


def test_line_endings_normalized(shell):
    assert shell.run("ls /etc").output == "hosts\npasswd\n"


def test_lines_ending_with_double_carriage_return(make_shell):
    shell = make_shell(newline="\r\r\n")
    assert shell.run("ls /etc").output == "hosts\npasswd\n"
    assert shell.run("cat /nope").exit_code == 1


def test_output_without_trailing_newline(shell):
    assert shell.run("printf hi").output == "hi"


def test_nonzero_exit_code(shell):
    result = shell.run("cat /nope")
    assert result.exit_code == 1
    assert not result.ok
    assert "No such file" in result.output
    with pytest.raises(CommandFailed) as e:
        result.check()
    assert e.value.result is result


def test_check_returns_result_on_success(shell):
    result = shell.run("uname")
    assert result.check() is result


def test_unknown_command(shell):
    assert shell.run("nope").exit_code == 127


def test_consecutive_commands_do_not_mix(shell):
    assert shell.run("uname").output == "Linux\n"
    assert shell.run("ls /etc").output == "hosts\npasswd\n"
    assert shell.run("uname").output == "Linux\n"


def test_works_without_echo(make_shell):
    shell = make_shell(echo=False)
    assert shell.run("uname").output == "Linux\n"


def test_started_at_is_utc(shell):
    assert shell.run("uname").started_at.tzinfo is timezone.utc


def test_timeout_interrupts_command(shell):
    with pytest.raises(CommandTimeout) as e:
        shell.run("sleep 100", timeout=0.3)
    assert e.value.timeout == 0.3
    assert shell.run("uname").output == "Linux\n"  # после прерывания shell снова свободен


def test_ctrl_c_sent_on_timeout(console):
    c = console(COMMANDS)
    with SocketTty("127.0.0.1", c.port) as tty:
        with pytest.raises(CommandTimeout):
            TtyShell(tty).run("sleep 100", timeout=0.3)
        tty.read_until(b"^C", timeout=2)
    assert b"\x03" in c.received


def test_default_timeout_from_shell(make_shell):
    shell = make_shell(timeout=0.3)
    with pytest.raises(CommandTimeout):
        shell.run("sleep 100")


def test_poll_and_wait(shell):
    process = shell.start("build")
    assert process.poll() is None
    result = process.wait()
    assert result.output == "done\n"
    assert process.poll() is result


def test_second_command_while_first_running_rejected(shell):
    process = shell.start("build")
    with pytest.raises(ShellError, match="ещё выполняется"):
        shell.start("uname")
    process.wait()
    assert shell.run("uname").ok


def test_interrupt(shell):
    process = shell.start("sleep 100")
    process.interrupt()
    with pytest.raises(ShellError, match="прервана"):
        process.wait()
    with pytest.raises(ShellError, match="прервана"):
        process.poll()
    assert shell.run("uname").output == "Linux\n"


def test_wait_after_timeout_has_no_result(shell):
    process = shell.start("sleep 100")
    with pytest.raises(CommandTimeout):
        process.wait(0.2)
    with pytest.raises(ShellError, match="тайм-ауту"):
        process.wait()


def test_multiline_command_rejected(shell):
    with pytest.raises(ValueError):
        shell.start("uname\nls")


def test_lost_connection(shell):
    with pytest.raises(TtyClosed):
        shell.run("poweroff")
    # канал мёртв, но shell не считает старую команду выполняющейся: ошибка может быть только от записи
    try:
        shell.start("uname")
    except TtyClosed:
        pass
