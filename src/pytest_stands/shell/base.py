"""Общий интерфейс shell"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime


class ShellError(Exception):
    """Ошибка shell."""


@dataclass(frozen=True)
class CommandResult:
    """Результат команды."""
    command: str
    output: str
    exit_code: int
    started_at: datetime   # UTC, время управляющего устройства

    @property
    def ok(self) -> bool:
        return self.exit_code == 0

    def check(self) -> "CommandResult":
        if not self.ok:
            raise CommandFailed(self)
        return self


class CommandFailed(ShellError):
    def __init__(self, result: CommandResult):
        super().__init__(f"команда '{result.command}' завершилась с кодом {result.exit_code}:\n{result.output}")
        self.result = result


class CommandTimeout(ShellError):
    def __init__(self, command: str, timeout: float):
        super().__init__(f"команда '{command}' не завершилась за {timeout} с")
        self.command = command
        self.timeout = timeout


class Process(ABC):
    """Запущенная команда."""

    def __init__(self, command: str):
        self.command = command

    @abstractmethod
    def wait(self, timeout: float | None = None) -> CommandResult:
        """Дождаться завершения. По истечении timeout команда прерывается и бросается CommandTimeout."""

    @abstractmethod
    def poll(self) -> CommandResult | None:
        """Результат, если команда уже завершилась, иначе None."""

    @abstractmethod
    def interrupt(self) -> None:
        """Прервать команду (Ctrl-C). Результата у прерванной команды нет."""


class Shell(ABC):
    @abstractmethod
    def start(self, command: str) -> Process: ...

    def run(self, command: str, timeout: float | None = None) -> CommandResult:
        return self.start(command).wait(timeout)
