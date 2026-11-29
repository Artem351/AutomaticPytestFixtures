"""Транспорт: байтовый канал связи с DUT."""
from .base import Tty, TtyClosed, TtyError, TtyTimeout
from .socket_tty import SocketTty

__all__ = ["SocketTty", "Tty", "TtyClosed", "TtyError", "TtyTimeout"]
