"""Smoke test for a guest with a serial console."""


def test_guest_serial_output(stands):
    """Check that the guest sends data through the serial port."""
    transport = stands["qemu"].transport
    assert transport.read(timeout=60), "QEMU closed the serial console; see qemu.stderr.log"
