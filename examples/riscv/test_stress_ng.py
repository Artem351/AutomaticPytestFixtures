"""Проверки RISC-V Linux через Shell, предоставленный стендом."""

from pathlib import Path

import pytest

from pytest_stands.shell import CommandTimeout, Shell, ShellError
from pytest_stands.transport import TtyError


@pytest.fixture
def dut_shell(stands) -> Shell:
    """Взять Shell из этапа с именем dut_shell в YAML."""
    return stands["dut_shell"].shell


@pytest.fixture
def stress_log(stands) -> Path:
    """Сохранить вывод stress-ng вместе с остальными артефактами."""
    return stands["dut_shell"].log.directory / "stress-ng.log"


def test_riscv64(dut_shell):
    """Проверить архитектуру перед запуском нагрузки."""
    try:
        result = dut_shell.run("uname -m", timeout=5).check()
    except CommandTimeout:
        pytest.fail(
            "Плата не ответила на uname -m. Проверьте порт, скорость и вход в Linux через screen.",
            pytrace=False,
        )
    assert result.output.strip() == "riscv64", result.output


def test_stress_ng_cpu(dut_shell, stress_log):
    """Запустить короткую нагрузку на CPU и проверить результат."""
    result = dut_shell.run("command -v stress-ng", timeout=5)
    assert result.ok, "На плате не найден stress-ng. Установите его в Linux на microSD."

    command = "LC_ALL=C stress-ng --cpu 2 --timeout 15s --verify --metrics-brief 2>&1"
    with stress_log.open("w", encoding="utf-8") as log:
        log.write(f"$ {command}\n")
        try:
            result = dut_shell.run(command)
        except (ShellError, TtyError) as error:
            log.write(f"{error}\n")
            raise
        log.write(f"{result.output}\nexit_code={result.exit_code}\n")

    print(result.output.rstrip())
    assert result.ok, f"stress-ng вернул код {result.exit_code}. Подробности: {stress_log}"
