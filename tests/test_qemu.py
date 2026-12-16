"""Check the QEMU plan, process lifecycle, and shell on the serial console."""

import os
import shutil
import subprocess
from pathlib import Path
from unittest.mock import Mock

import pytest

from pytest_stands.config import ConfigError, load_config
from pytest_stands.layers.hardware import qemu
from pytest_stands.layers.registry import load_builtin_and_plugins
from pytest_stands.plugin import StandsRuntime
from pytest_stands.resolver import PlanError, build_plan
from pytest_stands.runlog import RunLog


def test_qemu_config_checks_base_image_before_setup(tmp_path, monkeypatch):
    """Reject missing images and resolve a valid plan without launching QEMU."""
    monkeypatch.chdir(tmp_path)
    load_builtin_and_plugins()
    path = tmp_path / "stand.yaml"
    path.write_text(
        "dut: {type: qemu}\n"
        "stages:\n"
        "  - {layer: hardware, type: qemu, params: {base_image: base.raw, base_format: raw}}\n"
        "tests: [test_console.py]\n",
        encoding="utf-8",
    )
    config = load_config(path)
    with pytest.raises(PlanError, match="base_image"):
        build_plan(config)
    (tmp_path / "base.raw").touch()
    plan = build_plan(config)
    assert plan[0].cls is qemu.QemuStage
    assert plan[0].params.base_format == "raw"
    config.stages.append(config.stages[0])
    with pytest.raises(PlanError, match="qemu"):
        build_plan(config)


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"dut: {type: mock, type: qemu}", "type"),
        (b"dut: {type: mock}\nstages: [{layer: hardware, type: mock_power}]\n"
         b"tests: [test_console.py]\ntimeouts: {step: .inf}", "timeouts.step"),
        (b"\xff", "stand.yaml"),
    ],
)
def test_invalid_yaml_is_reported_as_config_error(tmp_path, data, message):
    """Report invalid fields, duplicate keys and invalid encoding as ConfigError."""
    path = tmp_path / "stand.yaml"
    path.write_bytes(data)
    with pytest.raises(ConfigError, match=message):
        load_config(path)


def test_qemu_uses_overlay_and_cleans_up_process(tmp_path, monkeypatch):
    """Pass the base image only to qemu-img and close the slave after launch."""
    base = tmp_path / "base.raw"
    base.write_bytes(b"base")
    log = RunLog(tmp_path / "artifacts")
    stage = qemu.QemuStage(qemu.QemuParams(base_image=base, base_format="raw"), log)
    slave = os.open(os.devnull, os.O_RDWR)
    stage.transport = Mock(slave=slave)
    stage.transport.close_slave.side_effect = lambda: os.close(slave)
    monkeypatch.setattr(qemu.os, "openpty", Mock(), raising=False)
    monkeypatch.setattr(qemu.shutil, "which", lambda name: name)
    create_image = Mock()
    monkeypatch.setattr(qemu.subprocess, "run", create_image)
    process = Mock(pid=123)
    process.poll.return_value = None
    process.wait.side_effect = [subprocess.TimeoutExpired("qemu", 5), 0]
    launch = Mock(return_value=process)
    monkeypatch.setattr(qemu.subprocess, "Popen", launch)

    try:
        stage.setup()
        image_args = create_image.call_args.args[0]
        disk = Path(image_args[-1])
        assert image_args[-3:-1] == ["-b", str(base)]
        assert str(base) not in " ".join(launch.call_args.args[0])
        assert str(disk) in launch.call_args.args[0][-1]
        assert launch.call_args.kwargs["stdin"] == slave
        assert launch.call_args.kwargs["stdout"] == slave
        assert log.remove_on_success == [disk]
        with pytest.raises(OSError):
            os.fstat(slave)
        assert base.read_bytes() == b"base"
        assert stage.shell.tty is stage.transport
        assert stage.shell.timeout == 30.0
    finally:
        stage.teardown()
    process.terminate.assert_called_once()
    process.kill.assert_called_once()
    stage.transport.close.assert_called_once()


@pytest.mark.parametrize("status", [pytest.ExitCode.OK, pytest.ExitCode.TESTS_FAILED])
def test_work_disk_is_removed_only_after_success(tmp_path, status):
    """Keep the working disk when a test or stage fails."""
    log = RunLog(tmp_path)
    disk = tmp_path / "qemu-work.qcow2"
    disk.touch()
    log.remove_on_success.append(disk)
    runtime = StandsRuntime(None, [], log)
    runtime.pytest_sessionfinish(Mock(exitstatus=status), status)
    assert disk.exists() == (status == pytest.ExitCode.TESTS_FAILED)


@pytest.mark.skipif(not hasattr(os, "openpty") or shutil.which("sh") is None,
                    reason="requires a POSIX PTY and sh")
def test_qemu_shell_runs_commands_on_serial_console(tmp_path, monkeypatch):
    """Run commands through the shell that the stage opens on the guest console."""
    base = tmp_path / "base.raw"
    base.touch()
    guest = tmp_path / "qemu-system-x86_64"
    guest.write_text("#!/bin/sh\nexec sh\n", encoding="utf-8")
    guest.chmod(0o755)
    monkeypatch.setattr(qemu.shutil, "which",
                        lambda name: str(guest) if name == "qemu-system-x86_64" else name)
    monkeypatch.setattr(qemu.subprocess, "run", Mock())
    params = qemu.QemuParams(base_image=base, base_format="raw", command_timeout=5)
    stage = qemu.QemuStage(params, RunLog(tmp_path / "artifacts"))

    stage.setup()
    try:
        result = stage.shell.run("echo hi")
        assert result.output == "hi\n" and result.ok
        assert stage.shell.run("false").exit_code == 1
    finally:
        stage.teardown()
    assert not stage.transport.is_open
