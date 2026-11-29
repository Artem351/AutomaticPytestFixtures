"""Byte transport for a POSIX pseudo-terminal."""
from __future__ import annotations

import errno
import math
import os
import select
from time import monotonic


class PtyTransport:
    """Use the PTY master to exchange bytes with a process on the slave."""

    def __init__(self) -> None:
        self._fd: int | None = None

    def open(self) -> int:
        """Open a raw PTY and return the slave descriptor. The caller owns it."""
        if self._fd is not None:
            raise RuntimeError("PTY is already open")
        if not hasattr(os, "openpty"):
            raise OSError("PTY requires a POSIX host")
        import tty

        master, slave = os.openpty()
        try:
            tty.setraw(slave)
            os.set_blocking(master, False)
        except BaseException:
            os.close(slave)
            os.close(master)
            raise
        self._fd = master
        return slave

    def read(self, size: int = 4096, *, timeout: float = 30.0) -> bytes:
        """Read up to size bytes. Return empty bytes at EOF."""
        if size <= 0:
            raise ValueError("size must be positive")
        return self._transfer(os.read, size, self._deadline(timeout), write=False)

    def write(self, data: bytes, *, timeout: float = 30.0) -> int:
        """Write all bytes within one timeout and return their count."""
        deadline = self._deadline(timeout)
        self._descriptor()
        pending = memoryview(data)
        while pending:
            count = self._transfer(os.write, pending, deadline, write=True)
            pending = pending[count:]
        return len(data)

    def close(self) -> None:
        """Close the master descriptor."""
        fd, self._fd = self._fd, None
        if fd is not None:
            os.close(fd)

    def _descriptor(self) -> int:
        if self._fd is None:
            raise ValueError("PTY is closed")
        return self._fd

    @staticmethod
    def _deadline(timeout: float) -> float:
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("timeout must be positive and finite")
        return monotonic() + timeout

    def _transfer(self, operation, payload, deadline, *, write):
        fd = self._descriptor()
        readers, writers = ([], [fd]) if write else ([fd], [])
        while True:
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise TimeoutError("PTY operation timed out")
            readable, writable, _ = select.select(readers, writers, [], remaining)
            if not (readable or writable):
                raise TimeoutError("PTY operation timed out")
            try:
                return operation(fd, payload)
            except BlockingIOError:
                continue
            except OSError as exc:
                if not write and exc.errno == errno.EIO:
                    return b""  # Linux PTY master reports EIO after the slave closes.
                raise
