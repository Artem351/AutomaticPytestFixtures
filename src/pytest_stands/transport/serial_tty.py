"""Байтовый транспорт для физического последовательного порта."""

from __future__ import annotations

import os

from serial import Serial, SerialTimeoutException

from .base import Tty, TtyClosed, TtyError, TtyTimeout


class SerialTty(Tty):
    """Последовательный порт 8N1 без управления потоком."""

    def __init__(self, port: str, baudrate: int, write_timeout: float):
        super().__init__()
        self._serial = Serial(
            baudrate=baudrate,
            write_timeout=write_timeout,
            exclusive=True if os.name == "posix" else None,
        )
        self._serial.port = port
        self._serial.dtr = False
        self._serial.rts = False

    def _open(self) -> None:
        try:
            self._serial.open()
        except (OSError, ValueError) as error:
            raise TtyError(f"не удалось открыть {self._serial.port}: {error}") from error

    def _close(self) -> None:
        self._serial.close()

    def _send(self, data: bytes) -> None:
        try:
            self._serial.write(data)
        except SerialTimeoutException as error:
            raise TtyTimeout(f"тайм-аут записи в {self._serial.port}") from error
        except OSError as error:
            raise TtyClosed(f"ошибка записи в {self._serial.port}: {error}") from error

    def _recv(self, timeout: float | None) -> bytes:
        try:
            self._serial.timeout = timeout
            size = max(1, min(self._serial.in_waiting, self.chunk_size))
            return self._serial.read(size)
        except OSError as error:
            raise TtyClosed(f"ошибка чтения из {self._serial.port}: {error}") from error
