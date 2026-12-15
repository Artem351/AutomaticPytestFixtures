"""Validate bindings before setup, exercise per-test overrides and bounded retries."""

import pytest

from pytest_stands.config.models import Config
from pytest_stands.layers.registry import load_builtin_and_plugins
from pytest_stands.resolver import PlanError, build_plan


def test_serial_login_by_name(monkeypatch):
    load_builtin_and_plugins()
    monkeypatch.setenv("DEMO_PASS", "placeholder")
    cfg = Config.model_validate({
        "dut": {"type": "board"},
        "stages": [
            {"type": "serial_console", "name": "uart", "layer": "hardware", "params": {"port": "unused"}},
            {"type": "console_login", "layer": "linux", "inputs": {"console": "uart"},
             "params": {"password_env": "DEMO_PASS"}},
        ],
        "bindings": {"shell": "console_login"},
        "timeouts": {"command": 7},
        "tests": ["test_example.py"],
    })
    plan = build_plan(cfg)
    assert plan[0].params.command_timeout == 7
    assert plan[1].inputs == {"console": "uart"}
    cfg.stages[1].inputs["console"] = "serial_console"
    with pytest.raises(PlanError, match="inputs.console"):
        build_plan(cfg)


def test_select_shell_by_test(pytester):
    pytester.makeconftest("""
from pytest_stands.layers.base import Layer, Stage
from pytest_stands.layers.registry import register_stage

@register_stage("demo")
class Demo(Stage):
    layer = Layer.hardware
    provides = ("shell",)
    def setup(self):
        self.shell = object()
    def teardown(self):
        pass
""")
    pytester.makepyfile(test_demo="""
def test_group(shell, stands):
    assert shell is stands["first"].shell
def test_override(shell, stands):
    assert shell is stands["second"].shell
""")
    pytester.makefile(".yaml", stand="""
dut: {type: demo}
stages:
  - {type: demo, layer: hardware, name: first}
  - {type: demo, layer: hardware, name: second}
bindings: {shell: first}
tests:
  - test_demo.py::test_group
  - nodeid: test_demo.py::test_override
    bindings: {shell: second}
""")
    pytester.runpytest_subprocess("--stands-config=stand.yaml").assert_outcomes(passed=2)


@pytest.mark.parametrize("retries", [0, 2])
def test_serial_retry_limit(pytester, retries):
    pytest.importorskip("serial")
    pytester.makepyfile(test_board="def test_device(shell): pass")
    pytester.makefile(".yaml", stand=f"""
dut: {{type: board}}
stages:
  - type: serial_console
    layer: hardware
    retries: {retries}
    params: {{port: missing-device}}
bindings: {{shell: serial_console}}
tests: [test_board.py]
""")
    result = pytester.runpytest_subprocess("--stands-config=stand.yaml")
    result.assert_outcomes(errors=1)
    [log] = pytester.path.glob("artifacts/*/run.log")
    assert log.read_text().count("stage.retry") == retries
