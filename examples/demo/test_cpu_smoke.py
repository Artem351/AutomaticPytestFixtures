"""One short CPU smoke test for any Linux target with stress-ng."""

import pytest


def test_cpu_smoke(shell, artifacts_dir):
    arch = shell.run("uname -m", timeout=5).check().output.strip()
    command = "LC_ALL=C stress-ng --cpu 1 --cpu-load 10 --timeout 2s --metrics-brief 2>&1"
    print(f"Linux {arch}\n$ {command}", flush=True)

    with (artifacts_dir / "stress-ng.log").open("w", encoding="utf-8") as log:
        log.write(f"Linux {arch}\n$ {command}\n")
        if not shell.run("command -v stress-ng", timeout=5).ok:
            message = "Установите stress-ng в Linux на плате или в гостевом образе QEMU."
            log.write(message + "\n")
            pytest.fail(message, pytrace=False)
        result = shell.run(command, timeout=20)
        log.write(f"{result.output.rstrip()}\nexit_code={result.exit_code}\n")

    print(result.output.rstrip())
    assert result.ok, f"stress-ng завершился с кодом {result.exit_code}"
