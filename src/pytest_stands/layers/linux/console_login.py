"""Вход в Linux на консоли DUT по логину и паролю."""
from __future__ import annotations

import os
import re
import time
import uuid

from pydantic import field_validator

from ...config.models import Identifier, Layer, Seconds
from ...runlog import RunLog
from ...shell import TtyShell
from ...transport import TtyTimeout
from ..base import Stage, StageParams
from ..registry import register_stage

LOGIN_PROMPT = re.compile(rb"login: ")
PASSWORD_PROMPT = re.compile(rb"[Pp]assword: ?")
LOGIN_FAILED = b"Login incorrect"
PROBE_INTERVAL = 3.0


class LoginError(Exception):
    """Не удалось войти в систему на консоли."""


class ConsoleLoginParams(StageParams):
    """Пользователь, переменная окружения с паролем и тайм-ауты входа."""

    user: Identifier = "root"
    password_env: Identifier
    boot_timeout: Seconds = 300.0
    login_timeout: Seconds = 30.0

    @field_validator("user")
    @classmethod
    def _single_line(cls, user: str) -> str:
        if "\r" in user or "\n" in user:
            raise ValueError("логин должен занимать одну строку")
        return user

    @field_validator("password_env")
    @classmethod
    def _password_is_set(cls, name: str) -> str:
        if not os.environ.get(name):
            raise ValueError(f"не задана переменная окружения {name} с паролем")
        if any(c in os.environ[name] for c in "\r\n"):
            raise ValueError("пароль должен занимать одну строку")
        return name


@register_stage("console_login")
class ConsoleLoginStage(Stage):
    """Дождаться приглашения на консоли, войти и отдать тестам shell."""

    layer = Layer.linux
    params_model = ConsoleLoginParams
    needs = ("console",)
    provides = ("shell",)

    def __init__(self, params: ConsoleLoginParams, log: RunLog):
        super().__init__(params, log)
        self.shell: TtyShell | None = None

    def setup(self) -> None:
        """Ввести логин и пароль и проверить, что shell отвечает."""
        user = self.params.user
        timeout = self.params.login_timeout
        env = self.params.password_env
        if not os.environ.get(env):
            raise LoginError(f"не задана переменная окружения {env} с паролем")
        self.log.add_secret(os.environ[env])

        console = self.inputs["console"]
        tty = console.shell.tty
        try:
            tty.read_until(LOGIN_PROMPT, timeout=self.remaining(self.params.boot_timeout))
        except TtyTimeout as error:
            message = f"приглашение login не появилось за {self.params.boot_timeout} с"
            raise LoginError(message) from error
        tty.write(f"{user}\n".encode())
        try:
            tty.read_until(PASSWORD_PROMPT, timeout=self.remaining(timeout))
        except TtyTimeout as error:
            message = f"запрос пароля не появился за {timeout} с"
            raise LoginError(message) from error
        try:
            tty.write((os.environ[env] + "\n").encode())
        except Exception:
            # Transport frames may contain the raw write buffer under --showlocals.
            raise LoginError("не удалось передать пароль") from None

        self._wait_for_shell(tty, user, self.remaining(timeout))
        self.shell = console.shell
        self.log.event("console.login", user=user)

    @staticmethod
    def _wait_for_shell(tty, user: str, timeout: float) -> None:
        marker = uuid.uuid4().hex
        probe = f'echo __READY_"{marker}"__\n'.encode()
        answer = re.compile(rb"__READY_" + marker.encode() + rb"__|" + LOGIN_FAILED)
        deadline = time.monotonic() + timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                message = f"shell не ответил после входа {user}, проверьте логин и пароль"
                raise LoginError(message)
            tty.write(probe)
            try:
                wait = min(PROBE_INTERVAL, remaining)
                failed = tty.read_until(answer, timeout=wait).endswith(LOGIN_FAILED)
            except TtyTimeout:
                continue
            if failed:
                raise LoginError(f"вход {user} отклонён, проверьте логин и пароль")
            return

    def teardown(self) -> None:
        """Выйти из сеанса, если консоль ещё открыта."""
        if self.shell is not None and self.shell.tty.is_open:
            self.shell.tty.write(b"exit\n")
        self.shell = None
