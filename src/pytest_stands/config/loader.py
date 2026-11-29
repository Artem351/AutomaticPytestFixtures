"""Load a YAML file and validate its configuration."""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import ValidationError
from yaml.constructor import ConstructorError

from .models import Config


class ConfigError(Exception):
    """Конфиг не прочитан или не прошёл проверку. Сообщение показывается пользователю как есть."""


class _ConfigLoader(yaml.SafeLoader):
    def __init__(self, stream):
        super().__init__(stream)
        self._checked_mappings = set()

    def flatten_mapping(self, node):
        if node in self._checked_mappings:
            return super().flatten_mapping(node)
        self._checked_mappings.add(node)
        seen = set()
        for key_node, _ in node.value:
            if key_node.tag == "tag:yaml.org,2002:merge":
                key = _MERGE_KEY
            elif key_node.tag == "tag:yaml.org,2002:value":
                key = key_node.value
            else:
                key = self.construct_object(key_node)
            try:
                count = len(seen)
                seen.add(key)
            except TypeError as e:
                raise ConstructorError(None, None, "недопустимый ключ YAML", key_node.start_mark) from e
            if len(seen) == count:
                raise ConstructorError(None, None, f"повторяющийся ключ {key_node.value!r}", key_node.start_mark)
        return super().flatten_mapping(node)


_MERGE_KEY = object()


def load_config(path: str | Path) -> Config:
    """Return the validated configuration or raise ConfigError."""
    p = Path(path)
    if not p.is_file():
        raise ConfigError(f"файл конфига не найден: {p}")
    try:
        data = yaml.load(p.read_text(encoding="utf-8-sig"), Loader=_ConfigLoader)
    except (OSError, UnicodeError) as e:
        raise ConfigError(f"не удалось прочитать конфиг {p}: {e}") from e
    except yaml.YAMLError as e:
        raise ConfigError(f"некорректный YAML в {p}: {e}") from e
    if not isinstance(data, dict):
        raise ConfigError(f"конфиг {p} пуст или не является словарём")
    try:
        return Config.model_validate(data)
    except ValidationError as e:
        lines = [f"  {'.'.join(str(x) for x in err['loc'])}: {err['msg']}" for err in e.errors()]
        raise ConfigError(f"ошибки в конфиге {p}:\n" + "\n".join(lines)) from e
