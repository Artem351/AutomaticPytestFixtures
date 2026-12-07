from __future__ import annotations

import errno
import os
import select

from .base import Tty, TtyClosed, TtyError


class PtyTty(Tty):
    """Консоль через псевдотерминал, только POSIX. Для QEMU: -chardev stdio,id=uart,signal=off -serial chardev:uart.

    После open() процессу на другой стороне передаётся slave (stdin и stdout), затем вызывается close_slave().
    """

    def __init__(self):
        super().__init__()
        self._master: int | None = None
        self.slave: int | None = None

    def close_slave(self) -> None:
        """Закрыть свою копию slave. Пока она открыта, закрытие терминала процессом не будет замечено."""
        if self.slave is not None:
            os.close(self.slave)
            self.slave = None

    def _open(self) -> None:
        if not hasattr(os, "openpty"):
            raise TtyError("PTY есть только на POSIX-системах")
        import tty

        master, slave = os.openpty()
        try:
            tty.setraw(slave)  # байты идут как есть: без эха, без замены \n и без обработки Ctrl-C
            os.set_blocking(master, False)
        except BaseException:
            os.close(slave)
            os.close(master)
            raise
        self._master = master
        self.slave = slave

    def _close(self) -> None:
        self.close_slave()
        os.close(self._master)
        self._master = None

    def _send(self, data: bytes) -> None:
        pending = memoryview(data)
        while pending:
            select.select([], [self._master], [])
            try:
                count = os.write(self._master, pending)
            except BlockingIOError:
                continue
            except OSError as e:
                raise TtyClosed(f"PTY: запись не удалась: {e}") from e
            pending = pending[count:]

    def _recv(self, timeout: float | None) -> bytes:
        readable, _, _ = select.select([self._master], [], [], timeout)
        if not readable:
            return b""
        try:
            chunk = os.read(self._master, self.chunk_size)
        except BlockingIOError:
            return b""
        except OSError as e:
            # Linux сообщает EIO, когда все копии slave закрыты
            if e.errno == errno.EIO:
                raise TtyClosed("PTY: процесс на другой стороне закрыл терминал") from e
            raise TtyClosed(f"PTY: чтение не удалось: {e}") from e
        if not chunk:
            raise TtyClosed("PTY: процесс на другой стороне закрыл терминал")
        return chunk
