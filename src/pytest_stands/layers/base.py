"""Этап подготовки: объект с setup и teardown и моделью параметров."""
from __future__ import annotations

import time
from abc import ABC, abstractmethod
from typing import ClassVar

from pydantic import BaseModel, ConfigDict

from ..config.models import Layer
from ..runlog import RunLog


class StageParams(BaseModel):
    """Базовая модель параметров. Фикстура получает ровно те параметры, которые ждёт."""
    model_config = ConfigDict(extra="forbid")


class Stage(ABC):
    name: ClassVar[str]                      # заполняет @register_stage
    layer: ClassVar[Layer]
    params_model: ClassVar[type[StageParams]] = StageParams
    retry_on: ClassVar[tuple[type[Exception], ...]] = ()
    provides: ClassVar[tuple[str, ...]] = ()
    needs: ClassVar[tuple[str, ...]] = ()
    requires: ClassVar[tuple[str, ...]] = ()  # типы этапов, которые должны стоять раньше в конфиге
    dut_types: ClassVar[tuple[str, ...]] = ()  # с какими dut.type работает этап; пусто - с любым
    unique: ClassVar[bool] = False            # этап может стоять в конфиге только один раз

    def __init__(self, params: StageParams, log: RunLog):
        self.instance_name = self.name
        self.deadline: float | None = None
        self.params = params
        self.log = log
        self.inputs: dict[str, Stage] = {}

    def remaining(self, limit: float | None = None) -> float | None:
        """Limit an operation to the remaining stage budget in seconds."""
        if self.deadline is None:
            return limit
        left = self.deadline - time.monotonic()
        if left <= 0:
            raise TimeoutError(f"{self.instance_name}: время этапа истекло")
        return left if limit is None else min(left, limit)

    @abstractmethod
    def setup(self) -> None: ...

    @abstractmethod
    def teardown(self) -> None:
        """Откатить то, что изменил этот этап. Может быть пустым, но метод обязателен."""
