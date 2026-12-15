"""Канал tty: открыть, читать, писать, закрыть. Работает с байтами. Важно:про команды и shell ничего не знает."""
from __future__ import annotations

import re
import time
from abc import ABC, abstractmethod


class TtyError(Exception):
    """Ошибка канала."""


class TtyTimeout(TtyError):
    """Данные не пришли за отведённое время. Всё, что успело прийти, остаётся в буфере."""


class TtyClosed(TtyError):
    """Связь потеряна: удалённая сторона закрыла канал или он оборвался."""


class Tty(ABC):
    """Общая часть всех каналов: буфер, тайм-ауты, чтение до шаблона.

    Конкретный канал реализует только _open, _close, _send и _recv.
    """

    chunk_size = 4096

    def __init__(self):
        self._buffer = bytearray()
        self._opened = False

    @property
    def is_open(self) -> bool:
        return self._opened

    def open(self) -> None:
        if self._opened:
            raise TtyError("канал уже открыт")
        self._open()
        self._opened = True

    def close(self) -> None:
        if not self._opened:
            return
        self._opened = False
        self._buffer.clear()
        self._close()

    def write(self, data: bytes) -> int:
        self._check_open()
        self._send(data)
        return len(data)

    def read(self, size: int = -1, timeout: float | None = None) -> bytes:
        """Вернуть то, что уже пришло (не больше size). Если ничего нет, ждать не дольше timeout."""
        self._check_open()
        if not self._buffer:
            self._fill(self._deadline(timeout), timeout)
        if size < 0:
            size = len(self._buffer)
        data = bytes(self._buffer[:size])
        del self._buffer[:size]
        return data

    def read_until(self, pattern: bytes | re.Pattern[bytes], timeout: float | None = None) -> bytes:
        """Прочитать всё до конца первого совпадения с pattern включительно. Остальное остаётся в буфере."""
        self._check_open()
        regex = pattern if isinstance(pattern, re.Pattern) else re.compile(re.escape(pattern))
        deadline = self._deadline(timeout)
        first_read = True
        while True:
            match = regex.search(self._buffer)
            if match:
                data = bytes(self._buffer[:match.end()])
                del self._buffer[:match.end()]
                return data
            # Allow one nonblocking poll for timeout=0, even when data keeps arriving.
            if not first_read and deadline is not None and time.monotonic() >= deadline:
                raise TtyTimeout(f"нужные данные не пришли за {timeout} с")
            self._fill(deadline, timeout)
            first_read = False

    def __enter__(self) -> "Tty":
        if not self._opened:
            self.open()
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def _check_open(self) -> None:
        if not self._opened:
            raise TtyError("канал не открыт")

    @staticmethod
    def _deadline(timeout: float | None) -> float | None:
        return None if timeout is None else time.monotonic() + timeout

    def _fill(self, deadline: float | None, timeout: float | None) -> None:
        remaining = None if deadline is None else max(0.0, deadline - time.monotonic())
        chunk = self._recv(remaining)
        if not chunk:
            raise TtyTimeout(f"нужные данные не пришли за {timeout} с")
        self._buffer += chunk

    @abstractmethod
    def _open(self) -> None: ...

    @abstractmethod
    def _close(self) -> None: ...

    @abstractmethod
    def _send(self, data: bytes) -> None: ...

    @abstractmethod
    def _recv(self, timeout: float | None) -> bytes:
        """Один кусок данных. b"" если за timeout ничего не пришло, TtyClosed если канал закрыт."""
