"""Лог прогона."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class RunLog:
    def __init__(self, directory: Path):
        self.directory = directory
        directory.mkdir(parents=True, exist_ok=True)
        self.path = directory / "run.log"
        self.remove_on_success: list[Path] = []
        self._secrets: set[str] = set()

    @classmethod
    def create(cls, base: str | Path) -> "RunLog":
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        return cls(Path(base) / stamp)

    def add_secret(self, value: str) -> None:
        if value:
            self._secrets.add(value)

    def mask(self, text: str) -> str:
        for secret in sorted(self._secrets, key=len, reverse=True):
            text = text.replace(secret, "***")
        return text

    def event(self, event_name: str, /, **fields) -> None:
        extra = " ".join(f"{k}={v}" for k, v in fields.items())
        line = self.mask(f"{_now()} {event_name}" + (f" {extra}" if extra else ""))
        line = line.replace("\r", "\\r").replace("\n", "\\n")
        with self.path.open("a", encoding="utf-8") as f:
            f.write(line + "\n")

    def interface(self, source: str, direction: str, content: str) -> None:
        """Record complete shell messages. Never record raw login traffic."""
        tag = {"tx": "TX >", "rx": "RX <"}[direction]
        label = self.mask(source).replace("\n", " ").replace("\r", " ")
        prefix = f"{_now()} [{label}] {tag}"
        with (self.directory / "console.log").open("a", encoding="utf-8") as stream:
            for line in self.mask(content).splitlines() or [""]:
                stream.write(f"{prefix} {line}\n")
