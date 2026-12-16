"""Shell поверх tty. Конец команды и код возврата определяются по уникальным маркерам."""
from __future__ import annotations

import re
import time
import uuid
from datetime import datetime, timezone

from ..runlog import RunLog
from ..transport import Tty, TtyClosed, TtyTimeout
from .base import CommandResult, CommandTimeout, Process, Shell, ShellError


class TtyShell(Shell):
    """Один tty, одна команда за раз."""

    def __init__(self, tty: Tty, timeout: float = 30.0, *,
                 log: RunLog | None = None, source: str = "tty"):
        self.log = log
        self.source = source
        self.tty = tty
        self.timeout = timeout
        self._process: TtyProcess | None = None

    def start(self, command: str) -> "TtyProcess":
        if "\n" in command or "\r" in command:
            raise ValueError("поддерживаются только однострочные команды")
        if self._process is not None:
            raise ShellError(f"предыдущая команда '{self._process.command}' ещё выполняется")
        if self.log:
            self.log.event("command.start", source=self.source, command=command)
            self.log.interface(self.source, "tx", command)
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
        self._begin = re.compile(rb"__BEGIN_" + marker.encode() + rb"__\r*\n")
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
            self._abort("оборвалась: связь с DUT потеряна")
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
        if self._shell.log:
            self._shell.log.interface(self._shell.source, "rx", self._result.output)
            self._shell.log.event("command.done", source=self._shell.source, exit_code=self._result.exit_code)

    def _timed_out(self, timeout: float) -> None:
        self._stop(f"прервана по тайм-ауту {timeout} с")
        raise CommandTimeout(self.command, timeout)

    def _stop(self, reason: str) -> None:
        # Ctrl-C прерывает всю строку, поэтому маркер конца уже не придёт
        try:
            self._shell.tty.write(b"\x03")
        finally:
            self._abort(reason)

    def _abort(self, reason: str) -> None:
        self._stopped = reason
        self._shell._release(self)
        log = self._shell.log
        if log:
            if self._output_start is not None:
                partial = self._decode(self._raw[self._output_start:])
                if partial:
                    log.interface(self._shell.source, "rx", partial)
            log.event("command.stop", source=self._shell.source, reason=reason)

    def _check_stopped(self) -> None:
        if self._stopped is not None:
            raise ShellError(f"команда '{self.command}' {self._stopped}, результата нет")

    @staticmethod
    def _decode(data: bytes) -> str:
        return re.sub(r"\r+\n", "\n", data.decode("utf-8", errors="replace"))
