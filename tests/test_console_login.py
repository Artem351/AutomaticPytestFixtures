"""Вход по логину и паролю на консоли QEMU и маскирование пароля в логах."""

import os
import shutil
from pathlib import Path

import pytest

from pytest_stands.runlog import RunLog

PASSWORD = "s3cret-pass"

FAKE_GUEST = """#!/bin/sh
printf 'fake guest booting\\r\\n'
while :; do
  printf 'dut login: '
  read -r user || exit 0
  printf 'Password: '
  read -r password || exit 0
  if [ "$user" = root ] && [ "$password" = "__PASSWORD__" ]; then
    printf 'Welcome\\r\\n'
    exec sh
  fi
  printf '\\r\\nLogin incorrect\\r\\n'
done
"""

FAKE_QEMU_IMG = """#!/bin/sh
for disk; do :; done
: > "$disk"
"""

CONFIG = """
dut: {{type: qemu}}
stages:
  - {{layer: hardware, type: qemu, params: {{base_image: base.raw, base_format: raw}}}}
  - layer: linux
    type: console_login
    inputs: {{console: qemu}}
    params: {{password_env: DUT_PASSWORD, boot_timeout: 10, login_timeout: {login_timeout}}}
bindings: {{shell: console_login}}
tests:
  - test_login.py::test_whoami
  - test_login.py::test_same_shell
"""

TESTS = """
def test_whoami(stands):
    result = stands["console_login"].shell.run("id -un")
def test_whoami(shell):
    result = shell.run("id -un")
    assert result.ok and result.output.strip()

def test_same_shell(stands):
    assert stands["console_login"].shell is stands["qemu"].shell
"""

needs_pty = pytest.mark.skipif(not hasattr(os, "openpty") or shutil.which("sh") is None,
                               reason="нужны POSIX PTY и sh")


@pytest.fixture
def fake_qemu(pytester, monkeypatch):
    """Положить в PATH поддельные qemu-system-x86_64 и qemu-img."""
    bin_dir = pytester.path / "bin"
    bin_dir.mkdir()
    for name, script in [("qemu-system-x86_64", FAKE_GUEST.replace("__PASSWORD__", PASSWORD)),
                         ("qemu-img", FAKE_QEMU_IMG)]:
        path = bin_dir / name
        path.write_text(script, encoding="utf-8")
        path.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    (pytester.path / "base.raw").touch()


def run(pytester, login_timeout=5):
    """Запустить группу из двух тестов и вернуть результат и run.log."""
    pytester.makepyfile(test_login=TESTS)
    pytester.makefile(".yaml", stand=CONFIG.format(login_timeout=login_timeout))
    result = pytester.runpytest_subprocess("--stands-config=stand.yaml", "--stands-artifacts=art", "-v", "--showlocals")
    logs = sorted(Path(pytester.path, "art").glob("*/run.log"))
    return result, logs[-1].read_text(encoding="utf-8") if logs else ""


def test_runlog_masks_secrets(tmp_path):
    """Пароль в событии лога заменяется на ***."""
    log = RunLog(tmp_path)
    log.add_secret(PASSWORD)
    log.add_secret("")
    log.event("stage.setup.failed", error=f"RuntimeError('bad {PASSWORD}')")
    text = log.path.read_text(encoding="utf-8")
    assert PASSWORD not in text
    assert "error=RuntimeError('bad ***')" in text


@needs_pty
def test_login_gives_shell_to_tests(pytester, fake_qemu, monkeypatch):
    """После входа тесты выполняют команды через shell этапа console_login."""
    monkeypatch.setenv("DUT_PASSWORD", PASSWORD)
    result, log = run(pytester)
    result.assert_outcomes(passed=2)
    assert "console.login user=root" in log
    assert "stage.teardown.done stage=console_login" in log
    assert PASSWORD not in log
    assert "command.start source=qemu command=id -un" in log
    [trace] = pytester.path.glob("art/*/console.log")
    data = trace.read_text()
    assert PASSWORD not in data and "[qemu] RX <" in data and "[qemu] TX > id -un" in data


@needs_pty
def test_wrong_password_is_infrastructure_error(pytester, fake_qemu, monkeypatch):
    """Неверный пароль даёт error с LoginError, остальные тесты skipped, QEMU остановлен."""
    monkeypatch.setenv("DUT_PASSWORD", "wrong-pass")
    result, log = run(pytester, login_timeout=2)
    result.assert_outcomes(errors=1, skipped=1)
    result.stdout.fnmatch_lines(["*LoginError*проверьте логин и пароль*"])
    assert "stage.teardown.done stage=qemu" in log
    assert "wrong-pass" not in log + result.stdout.str() + result.stderr.str()


def test_missing_password_env_rejected_before_qemu_starts(pytester, monkeypatch):
    """Без переменной с паролем конфиг отклоняется до запуска QEMU."""
    monkeypatch.delenv("DUT_PASSWORD", raising=False)
    (pytester.path / "base.raw").touch()
    result, _ = run(pytester)
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    result.stderr.fnmatch_lines(["*console_login*password_env*DUT_PASSWORD*"])
    assert not (pytester.path / "art").exists()


@needs_pty
def test_login_deadline_cleans_up(pytester, fake_qemu, monkeypatch):
    """Deadline covers the whole stage including a stalled guest."""
    monkeypatch.setenv("DUT_PASSWORD", PASSWORD)
    guest = pytester.path / "bin/qemu-system-x86_64"
    guest.write_text("#!/bin/sh\nexec sleep 10\n")
    pytester.makepyfile(test_login=TESTS)
    pytester.makefile(".yaml", stand=CONFIG.format(login_timeout=2) + "timeouts: {step: 0.5}\n")
    result = pytester.runpytest_subprocess("--stands-config=stand.yaml", "--stands-artifacts=art", timeout=6)
    result.assert_outcomes(errors=1, skipped=1)
    [log] = pytester.path.glob("art/*/run.log")
    assert "TimeoutError" in log.read_text()
    assert "stage.teardown.done stage=qemu" in log.read_text()
