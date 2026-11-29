"""Provide subprocess test fixtures."""

import pytest


pytest_plugins = ["pytester"]


@pytest.fixture(autouse=True)
def pytester_output_encoding(monkeypatch):
    """Use the same encoding as pytester when it reads subprocess output."""
    monkeypatch.setenv("PYTHONIOENCODING", "utf-8")
