"""Portable checks of a Linux shell."""

from uuid import uuid4

import pytest


@pytest.fixture
def shell(stands):
    """Take the shell opened by the console_login stage."""
    return stands["console_login"].shell


def test_kernel_is_linux(shell):
    """Check that the guest runs Linux."""
    assert shell.run("uname -s").check().output.strip() == "Linux"


def test_file_roundtrip(shell):
    """Write a file on the guest, read it back and remove it."""
    shell.run("echo hello > /tmp/stands-check").check()
    try:
        assert shell.run("cat /tmp/stands-check").check().output == "hello\n"
    finally:
        shell.run("rm -f /tmp/stands-check").check()


def test_exit_code_is_reported(shell):
    """Check that a failing command returns its exit code."""
    assert shell.run("false").exit_code == 1
