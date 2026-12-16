"""Pydantic-модели YAML-конфига. Схема пока не утверждена, это рабочий вариант."""
from __future__ import annotations

from enum import Enum
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator


class Layer(str, Enum):
    """Слой подготовки. Порядок в конфиге: hardware, затем linux."""
    hardware = "hardware"
    linux = "linux"


LAYER_ORDER = {Layer.hardware: 0, Layer.linux: 1}
Identifier = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Seconds = Annotated[float, Field(strict=True, gt=0, allow_inf_nan=False)]


class _Strict(BaseModel):
    # Лишние поля в YAML запрещены: опечатка в имени параметра не должна молча игнорироваться
    model_config = ConfigDict(extra="forbid")


class DutConfig(_Strict):
    type: Identifier


class StageConfig(_Strict):
    layer: Layer
    type: Identifier
    name: Identifier | None = None  # ключ в фикстуре stands; по умолчанию тип этапа
    retries: int = Field(default=0, strict=True, ge=0, le=3)
    inputs: dict[Identifier, Identifier] = Field(default_factory=dict)
    params: dict[str, Any] = Field(default_factory=dict)


class Bindings(_Strict):
    shell: Identifier | None = None


class TestSelection(_Strict):
    nodeid: Identifier
    bindings: Bindings = Field(default_factory=Bindings)


class Timeouts(_Strict):
    """Секунды. Лимиты этапов и команд."""
    command: Seconds = 30.0
    step: Seconds = 300.0
    cleanup: Seconds = 60.0


class Config(_Strict):
    dut: DutConfig
    stages: list[StageConfig] = Field(min_length=1)
    bindings: Bindings = Field(default_factory=Bindings)
    tests: list[Identifier | TestSelection] = Field(min_length=1)
    timeouts: Timeouts = Field(default_factory=Timeouts)

    @model_validator(mode="after")
    def _layers_in_order(self) -> "Config":
        last = -1
        for st in self.stages:
            rank = LAYER_ORDER[st.layer]
            if rank < last:
                raise ValueError(
                    f"этап '{st.type}' слоя {st.layer.value} стоит после этапа более позднего слоя: "
                    "сначала hardware, потом linux"
                )
            last = rank
        return self
