from __future__ import annotations

import socket

from .base import Tty, TtyClosed, TtyError


class SocketTty(Tty):
    """Консоль через TCP. Для QEMU: -serial tcp:127.0.0.1:4555,server,nowait (без telnet)."""

    def __init__(self, host: str, port: int, connect_timeout: float = 5.0):
        super().__init__()
        self.host = host
        self.port = port
        self.connect_timeout = connect_timeout
        self._sock: socket.socket | None = None

    def _open(self) -> None:
        try:
            self._sock = socket.create_connection((self.host, self.port), timeout=self.connect_timeout)
        except OSError as e:
            raise TtyError(f"не удалось подключиться к {self.host}:{self.port}: {e}") from e

    def _close(self) -> None:
        self._sock.close()
        self._sock = None

    def _send(self, data: bytes) -> None:
        # тайм-аут, оставшийся от последнего _recv, не должен обрывать запись
        self._sock.settimeout(None)
        try:
            self._sock.sendall(data)
        except OSError as e:
            raise TtyClosed(f"{self.host}:{self.port}: запись не удалась: {e}") from e

    def _recv(self, timeout: float | None) -> bytes:
        # timeout 0 переводит сокет в неблокирующий режим (вместо TimeoutError будет BlockingIOError)
        self._sock.settimeout(timeout)
        try:
            chunk = self._sock.recv(self.chunk_size)
        except (TimeoutError, BlockingIOError):
            return b""
        except OSError as e:
            raise TtyClosed(f"{self.host}:{self.port}: чтение не удалось: {e}") from e
        if not chunk:
            raise TtyClosed(f"{self.host}:{self.port}: соединение закрыто удалённой стороной")
        return chunk
