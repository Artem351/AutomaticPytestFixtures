"""Проверка сквозного прогона по последовательному порту без платы."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml


@pytest.mark.skipif(not hasattr(os, "openpty"), reason="требуется POSIX PTY")
@pytest.mark.parametrize("exit_code", [0, 2])
def test_riscv_example_over_serial(pytester, exit_code):
    """Запустить пример по YAML и проверить сохранение вывода при любом результате."""
    pytest.importorskip("serial")
    example = Path(__file__).resolve().parents[1] / "examples" / "riscv"
    test_dir = pytester.path / "examples" / "riscv"
    test_dir.mkdir(parents=True)
    shutil.copyfile(example / "test_stress_ng.py", test_dir / "test_stress_ng.py")

    commands = pytester.path / "dut-bin"
    commands.mkdir()
    scripts = {
        "uname": "#!/bin/sh\nprintf 'riscv64\\n'\n",
        "stress-ng": f"#!/bin/sh\nprintf 'fake stress-ng metrics: %s\\n' \"$*\"\nexit {exit_code}\n",
    }
    for name, script in scripts.items():
        executable = commands / name
        executable.write_text(script, encoding="utf-8")
        executable.chmod(0o755)

    master, slave = os.openpty()
    try:
        config = yaml.safe_load((example / "stand.yaml").read_text(encoding="utf-8"))
        config["stages"][0]["params"]["port"] = os.ttyname(slave)
        pytester.makefile(".yaml", stand=yaml.safe_dump(config))
        env = {**os.environ, "PATH": f"{commands}{os.pathsep}{os.environ['PATH']}"}
        # A non-interactive shell avoids line editing on the PTY master.
        command = ["/bin/sh", "-c", 'while IFS= read -r line; do eval "$line"; done']
        with subprocess.Popen(command, stdin=master, stdout=master, stderr=master, env=env) as shell:
            try:
                result = pytester.runpytest_subprocess(
                    "examples/riscv", "--stands-config=stand.yaml", "--stands-artifacts=art", timeout=15,
                )
            finally:
                shell.kill()
    finally:
        os.close(slave)
        os.close(master)

    result.assert_outcomes(passed=2 if exit_code == 0 else 1, failed=int(exit_code != 0))
    [artifact] = pytester.path.glob("art/*/stress-ng.log")
    output = artifact.read_text(encoding="utf-8")
    assert "fake stress-ng metrics: --cpu 2 --timeout 15s --verify --metrics-brief" in output
    assert f"exit_code={exit_code}\n" in output
