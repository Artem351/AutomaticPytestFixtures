"""Резолвер: из конфига строит план этапов. Все проверки до любых действий с DUT."""
from __future__ import annotations

from dataclasses import dataclass

from pydantic import ValidationError

from .config.models import Config
from .layers.base import Stage, StageParams
from .layers.registry import get_stage, stage_names


class PlanError(Exception):
    """План невозможен. В сообщении все найденные проблемы сразу."""


@dataclass(frozen=True)
class PlannedStage:
    index: int
    stInfo: type[Stage] # information about stage
    params: StageParams
    name: str  # ключ в фикстуре stands

    @property
    def fixture_name(self) -> str:
        return f"stage_{self.index}_{self.stInfo.name}"


def build_plan(config: Config) -> list[PlannedStage]:
    """Порядок = порядок в конфиге. Зависимости (requires) только проверяются, порядок не меняется."""
    errors: list[str] = []
    plan: list[PlannedStage] = []
    seen: set[str] = set()
    names: set[str] = set()

    for i, st in enumerate(config.stages):
        st_info = get_stage(st.type) #information about current stage
        if st_info is None:
            errors.append(f"этап #{i} '{st.type}': такого этапа нет. Доступны: {stage_names()}")
            continue
        if st_info.layer != st.layer:
            errors.append(f"этап #{i} '{st.type}': это слой {st_info.layer.value}, а в конфиге указан {st.layer.value}")
        try:
            params = st_info.params_model.model_validate(st.params)
        except ValidationError as e:
            for err in e.errors():
                loc = ".".join(str(x) for x in err["loc"]) or "params"
                errors.append(f"этап #{i} '{st.type}', параметр {loc}: {err['msg']}")
            params = None
        for req in st_info.requires:
            if req not in seen:
                errors.append(f"этап #{i} '{st.type}' требует '{req}' раньше в списке этапов")
        if st_info.unique and st.type in seen:
            errors.append(f"этап #{i} '{st.type}': тип этапа уже указан")
        if st_info.dut_types and config.dut.type not in st_info.dut_types:
            errors.append(f"этап #{i} '{st.type}' требует dut.type: {' или '.join(st_info.dut_types)}")
        name = st.name or st.type
        if name in names:
            errors.append(f"этап #{i} '{st.type}': имя '{name}' уже занято, задайте другое в поле name")
        names.add(name)
        seen.add(st.type)
        if params is not None:
            plan.append(PlannedStage(index=i, stInfo=st_info, params=params, name=name))

    # dut.type, под который есть свои этапы, требует хотя бы один из них
    owners = [n for n in stage_names() if config.dut.type in get_stage(n).dut_types]
    if owners and not seen.intersection(owners):
        errors.append(f"dut.type: {config.dut.type} требует один из этапов: {owners}")
    if errors:
        raise PlanError("\n".join(errors))
    return plan
