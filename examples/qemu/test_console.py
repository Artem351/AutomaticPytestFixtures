"""Portable checks of a Linux shell."""

from uuid import uuid4

import pytest

from pytest_stands.transport import TtyClosed


def test_guest_serial_output(stands):
    """Check that the guest sends data through the serial port."""
    try:
        data = stands["qemu"].transport.read(timeout=60)
    except TtyClosed:
        pytest.fail("QEMU closed the serial console; see qemu.stderr.log", pytrace=False)
    assert data


def test_kernel_is_linux(shell):
    """Check that the guest runs Linux."""
    assert shell.run("uname -s").check().output.strip() == "Linux"


def test_file_roundtrip(shell):
    """Write a file on the guest, read it back and remove it."""
    path = f"/tmp/stands-{uuid4().hex}"
    try:
        shell.run(f"echo hello > {path}").check()
        assert shell.run(f"cat {path}").check().output == "hello\n"
    finally:
        shell.run(f"rm -f {path}").check()


def test_exit_code_is_reported(shell):
    """Check that a failing command returns its exit code."""
    assert shell.run("false").exit_code == 1
