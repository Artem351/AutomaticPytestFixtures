"""Shell поверх tty. Конец команды и код возврата определяются по уникальным маркерам."""
from __future__ import annotations

import re
import time
import uuid
from datetime import datetime, timezone

from ..transport import Tty, TtyClosed, TtyTimeout
from .base import CommandResult, CommandTimeout, Process, Shell, ShellError


class TtyShell(Shell):
    """Один tty, одна команда за раз."""

    def __init__(self, tty: Tty, timeout: float = 30.0):
        self.tty = tty
        self.timeout = timeout
        self._process: TtyProcess | None = None

    def start(self, command: str) -> "TtyProcess":
        if "\n" in command:
            raise ValueError("поддерживаются только однострочные команды")
        if self._process is not None:
            raise ShellError(f"предыдущая команда '{self._process.command}' ещё выполняется")
        process = TtyProcess(self, command)
        self._process = process
        return process

    def _release(self, process: "TtyProcess") -> None:
        if self._process is process:
            self._process = None


class TtyProcess(Process):
    def __init__(self, shell: TtyShell, command: str):
        super().__init__(command)
        self._shell = shell
        self._raw = bytearray()
        self._output_start: int | None = None
        self._result: CommandResult | None = None
        self._stopped: str | None = None  # почему команда кончилась без результата

        # Кавычки внутри маркера снимает shell. В эхе команды они остаются, поэтому эхо с маркером не совпадёт
        marker = uuid.uuid4().hex
        self._begin = re.compile(rb"__BEGIN_" + marker.encode() + rb"__\r?\n")
        self._end = re.compile(rb"__END_" + marker.encode() + rb"_(\d+)__")
        line = f'echo __BEGIN_"{marker}"__; {command}; echo __END_"{marker}"_$?__\n'

        self._started_at = datetime.now(timezone.utc)
        shell.tty.write(line.encode())

    def wait(self, timeout: float | None = None) -> CommandResult:
        timeout = self._shell.timeout if timeout is None else timeout
        deadline = time.monotonic() + timeout
        while self._result is None:
            self._check_stopped()
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                self._timed_out(timeout)
            try:
                self._receive(remaining)
            except TtyTimeout:
                self._timed_out(timeout)
        return self._result

    def poll(self) -> CommandResult | None:
        self._check_stopped()
        try:
            while self._result is None:
                self._receive(0)
        except TtyTimeout:
            pass
        return self._result

    def interrupt(self) -> None:
        if self._result is None and self._stopped is None:
            self._stop("прервана")

    def _receive(self, timeout: float) -> None:
        try:
            self._raw += self._shell.tty.read(timeout=timeout)
        except TtyClosed:
            self._stopped = "оборвалась: связь с DUT потеряна"
            self._shell._release(self)
            raise
        if self._output_start is None:
            begin = self._begin.search(self._raw)
            if begin is None:
                return  # до маркера начала: остатки промпта и эхо команды
            self._output_start = begin.end()
        end = self._end.search(self._raw, self._output_start)
        if end is None:
            return
        # что пришло после маркера конца, не нужно: следующая команда ищет свой маркер начала
        self._result = CommandResult(
            command=self.command,
            output=self._decode(self._raw[self._output_start:end.start()]),
            exit_code=int(end.group(1)),
            started_at=self._started_at,
        )
        self._shell._release(self)

    def _timed_out(self, timeout: float) -> None:
        self._stop(f"прервана по тайм-ауту {timeout} с")
        raise CommandTimeout(self.command, timeout)

    def _stop(self, reason: str) -> None:
        # Ctrl-C прерывает всю строку, поэтому маркер конца уже не придёт
        self._stopped = reason
        self._shell.tty.write(b"\x03")
        self._shell._release(self)

    def _check_stopped(self) -> None:
        if self._stopped is not None:
            raise ShellError(f"команда '{self.command}' {self._stopped}, результата нет")

    @staticmethod
    def _decode(data: bytes) -> str:
        return data.decode("utf-8", errors="replace").replace("\r\n", "\n")
