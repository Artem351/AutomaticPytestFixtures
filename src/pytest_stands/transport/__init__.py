"""Транспорт: байтовый канал связи с DUT."""
from .base import Tty, TtyClosed, TtyError, TtyTimeout
from .pty_tty import PtyTty
from .socket_tty import SocketTty

__all__ = ["PtyTty", "SocketTty", "Tty", "TtyClosed", "TtyError", "TtyTimeout"]
