"""Доступ к уже открытой оболочке DUT через последовательную консоль."""

from __future__ import annotations

from pydantic import Field

from ...config.models import Identifier, Layer, Seconds
from ...runlog import RunLog
from ...shell import TtyShell
from ...transport import Tty, TtyError
from ..base import Stage, StageParams
from ..registry import register_stage


class SerialConsoleParams(StageParams):
    """Параметры последовательного порта и команд."""

    port: Identifier
    baudrate: int = Field(115200, strict=True, gt=0)
    write_timeout: Seconds = 5.0
    command_timeout: Seconds = 30.0


@register_stage("serial_console")
class SerialConsoleStage(Stage):
    """Открывает UART и предоставляет тестам Shell."""

    layer = Layer.hardware
    retry_on = (TtyError,)
    provides = ("console", "shell")
    params_model = SerialConsoleParams

    def __init__(self, params: SerialConsoleParams, log: RunLog):
        super().__init__(params, log)
        self._transport: Tty | None = None

    def setup(self) -> None:
        """Открыть порт и подготовить Shell для уже выполненного входа."""
        try:
            from ...transport.serial_tty import SerialTty
        except ModuleNotFoundError as error:
            if error.name != "serial":
                raise
            raise RuntimeError("для serial_console установите пакет: pip install -e '.[serial]'") from error

        params = self.params
        self._transport = SerialTty(params.port, params.baudrate, params.write_timeout)
        self._transport.open()
        self.shell = TtyShell(self._transport, timeout=self.params.command_timeout,
                              log=self.log, source=self.instance_name)
        self.log.event("serial.opened", port=params.port, baudrate=params.baudrate)

    def teardown(self) -> None:
        """Освободить порт без завершения сеанса на плате."""
        if self._transport is not None:
            self._transport.close()
