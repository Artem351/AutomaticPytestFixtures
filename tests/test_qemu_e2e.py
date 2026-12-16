"""Критерии готовности первого этапа на QEMU с Linux."""

import json
import os
import shutil
from pathlib import Path

import pytest

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "qemu" / "test_console.py"
IMAGE = os.environ.get("STANDS_QEMU_IMAGE")

needs_qemu = pytest.mark.skipif(
    not (IMAGE and os.environ.get("DUT_PASSWORD") and hasattr(os, "openpty")
         and shutil.which("qemu-system-x86_64") and shutil.which("qemu-img")),
    reason="нужны QEMU, POSIX PTY и переменные STANDS_QEMU_IMAGE и DUT_PASSWORD",
)

FAILING_TEST = """
def test_kernel_is_windows(stands):
    assert stands["console_login"].shell.run("uname -s").output.strip() == "Windows"
"""


def write_config(pytester, tests, image=None, memory_mib=1024, with_qemu=True):
    """Записать stand.yaml с этапами qemu и console_login."""
    stages = []
    if with_qemu:
        stages.append({"layer": "hardware", "type": "qemu", "params": {
            "base_image": str(image or IMAGE),
            "base_format": os.environ.get("STANDS_QEMU_FORMAT", "qcow2"),
            "memory_mib": memory_mib,
        }})
    stages.append({"layer": "linux", "type": "console_login", "inputs": {"console": "qemu"}, "params": {
        "user": os.environ.get("STANDS_QEMU_USER", "root"),
        "password_env": "DUT_PASSWORD",
    }})
    config = {"dut": {"type": "qemu"}, "stages": stages, "bindings": {"shell": "console_login"}, "tests": tests}
    pytester.makefile(".yaml", stand=json.dumps(config, ensure_ascii=False))


def copy_example(pytester):
    """Скопировать тесты из examples/qemu с тем же путём, что в конфиге примера."""
    target = pytester.path / "examples" / "qemu"
    target.mkdir(parents=True)
    shutil.copyfile(EXAMPLE, target / "test_console.py")


def run(pytester):
    """Запустить pytest с конфигом в отдельном процессе."""
    return pytester.runpytest_subprocess("--stands-config=stand.yaml", "--stands-artifacts=art", "-v")


def run_directory(pytester):
    """Каталог артефактов единственного прогона."""
    runs = sorted(Path(pytester.path, "art").iterdir())
    assert len(runs) == 1
    return runs[0]


@needs_qemu
def test_valid_config_runs_group_and_all_tests_pass(pytester):
    """Критерий 1: корректный конфиг, три теста проходят, рабочий диск удалён."""
    copy_example(pytester)
    write_config(pytester, [
        "examples/qemu/test_console.py::test_kernel_is_linux",
        "examples/qemu/test_console.py::test_file_roundtrip",
        "examples/qemu/test_console.py::test_exit_code_is_reported",
    ])
    result = run(pytester)
    result.assert_outcomes(passed=3)
    directory = run_directory(pytester)
    log = (directory / "run.log").read_text(encoding="utf-8")
    assert "console.login" in log
    assert os.environ["DUT_PASSWORD"] not in log
    assert not (directory / "qemu-work.qcow2").exists()


@pytest.mark.parametrize(("with_qemu", "memory_mib", "message"), [
    (True, 16, "*memory_mib*"),
    (False, 1024, "*console_login*inputs.console*"),
], ids=["wrong_parameter", "broken_dependency"])
def test_invalid_config_rejected_before_qemu_starts(pytester, monkeypatch, with_qemu,
                                                    memory_mib, message):
    """Критерий 2: ошибка в конфиге отклоняется до запуска QEMU с понятным сообщением."""
    monkeypatch.setenv("DUT_PASSWORD", "unused")
    image = pytester.path / "base.qcow2"
    image.touch()
    write_config(pytester, ["test_any.py::test_any"], image=image, memory_mib=memory_mib, with_qemu=with_qemu)
    result = run(pytester)
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    result.stderr.fnmatch_lines([message])
    assert not (pytester.path / "art").exists()


@needs_qemu
def test_failed_assert_stops_group_and_keeps_artifacts(pytester):
    """Критерий 3: падение assert останавливает группу, очистка выполнена, артефакты сохранены."""
    copy_example(pytester)
    pytester.makepyfile(test_failing=FAILING_TEST)
    write_config(pytester, [
        "examples/qemu/test_console.py::test_kernel_is_linux",
        "test_failing.py::test_kernel_is_windows",
        "examples/qemu/test_console.py::test_file_roundtrip",
    ])
    result = run(pytester)
    result.assert_outcomes(passed=1, failed=1, skipped=1)
    directory = run_directory(pytester)
    log = (directory / "run.log").read_text(encoding="utf-8")
    assert "test.skipped test=examples/qemu/test_console.py::test_file_roundtrip" in log
    assert "stage.teardown.done stage=console_login" in log
    assert "stage.teardown.done stage=qemu" in log
    assert (directory / "qemu-work.qcow2").exists()
    assert (directory / "qemu.stderr.log").exists()
    assert (directory / "config.applied.yaml").exists()
