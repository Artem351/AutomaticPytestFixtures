"""Run an x86-64 QEMU guest with a serial console and a per-run disk."""
from __future__ import annotations

import os
import shutil
import subprocess
from typing import Literal

from pydantic import Field, FilePath

from ...config.models import Identifier, Layer, Seconds
from ...shell import TtyShell
from ...transport import PtyTty
from ..base import Stage, StageParams
from ..registry import register_stage


class QemuParams(StageParams):
    """Parameters for the guest and its base disk."""

    base_image: FilePath
    base_format: Literal["raw", "qcow2"]
    memory_mib: int = Field(512, strict=True, ge=64)
    ready_text: Identifier | None = None
    image_timeout: Seconds = 30.0
    command_timeout: Seconds = 30.0
    cleanup_timeout: Seconds = 5.0


@register_stage("qemu")
class QemuStage(Stage):
    """Provide the QEMU serial console and a shell on it to tests."""

    layer = Layer.hardware
    params_model = QemuParams
    dut_types = ("qemu",)
    unique = True  # у каждого запуска один рабочий диск qemu-work.qcow2

    def __init__(self, params, log):
        super().__init__(params, log)
        self.transport = PtyTty()
        self.shell: TtyShell | None = None
        self.process: subprocess.Popen | None = None

    def setup(self) -> None:
        """Create a working disk and start the guest."""
        if not hasattr(os, "openpty"):
            raise RuntimeError("QEMU with PTY requires a POSIX host")
        qemu = shutil.which("qemu-system-x86_64")
        qemu_img = shutil.which("qemu-img")
        if not qemu or not qemu_img:
            raise RuntimeError("qemu-system-x86_64 and qemu-img must be available in PATH")

        base = self.params.base_image.resolve()
        if not base.is_file():
            raise FileNotFoundError(f"QEMU base image not found: {base}")
        disk = (self.log.directory / "qemu-work.qcow2").resolve()
        self.log.remove_on_success.append(disk)
        diagnostics = self.log.directory / "qemu.stderr.log"
        with diagnostics.open("wb") as stderr:
            subprocess.run(
                [qemu_img, "create", "-q", "-f", "qcow2", "-F", self.params.base_format,
                 "-b", str(base), str(disk)],
                stdin=subprocess.DEVNULL, stdout=stderr, stderr=stderr,
                check=True, timeout=self.remaining(self.params.image_timeout),
            )
            self.transport.open()
            try:
                drive = f"file={str(disk).replace(',', ',,')},format=qcow2"
                self.process = subprocess.Popen(
                    [qemu, "-display", "none", "-monitor", "none", "-nic", "none",
                     "-chardev", "stdio,id=uart,signal=off", "-serial", "chardev:uart",
                     "-m", str(self.params.memory_mib), "-drive", drive],
                    stdin=self.transport.slave, stdout=self.transport.slave,
                    stderr=stderr, start_new_session=True,
                )
            finally:
                self.transport.close_slave()
        self._check_running()
        self.shell = TtyShell(self.transport, timeout=self.params.command_timeout)
        if self.params.ready_text:
            self.transport.read_until(self.params.ready_text.encode(), timeout=self.remaining(180))
        self.shell = TtyShell(self.transport, timeout=self.params.command_timeout,
                              log=self.log, source=self.instance_name)
        self.log.event("qemu.started", pid=self.process.pid, disk=disk)

    def teardown(self) -> None:
        """Stop the guest and close the PTY."""
        try:
            process = self.process
            if process is not None:
                self._check_running()
                process.terminate()
                try:
                    process.wait(timeout=self.remaining(self.params.cleanup_timeout))
                except (subprocess.TimeoutExpired, TimeoutError):
                    process.kill()
                    process.wait(timeout=self.params.cleanup_timeout)
                self.process = None
        finally:
            self.transport.close()

    def _check_running(self) -> None:
        status = self.process.poll()
        if status is not None:
            self.process = None
            diagnostics = self.log.directory / "qemu.stderr.log"
            raise RuntimeError(f"QEMU exited with status {status}; see {diagnostics}")
