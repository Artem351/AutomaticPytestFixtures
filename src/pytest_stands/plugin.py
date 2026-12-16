"""Точка входа pytest: читает конфиг, строит план, вызывает этапы как фикстуры, останавливает группу при сбое."""
from __future__ import annotations

import shutil
import time
from contextlib import contextmanager
from types import ModuleType

import pytest

from . import fixtures
from .config import ConfigError, load_config
from .layers.registry import load_builtin_and_plugins
from .resolver import PlanError, PlannedStage, build_plan
from .runlog import RunLog


@contextmanager
def _deadline(stage, seconds):
    """Share one monotonic budget across all attempts, without process signals."""
    stage.deadline = time.monotonic() + seconds
    try:
        yield
        stage.remaining()
    except Exception as error:
        if time.monotonic() >= stage.deadline:
            raise TimeoutError(f"{stage.instance_name}: превышено {seconds} с") from error
        raise
    finally:
        stage.deadline = None


def pytest_addoption(parser: pytest.Parser) -> None:
    g = parser.getgroup("stands", "pytest-stands")
    g.addoption("--stands-config", default=None, help="путь к YAML-конфигу группы тестов")
    g.addoption("--stands-artifacts", default="artifacts", help="каталог для артефактов прогона")


def pytest_configure(config: pytest.Config) -> None:
    path = config.getoption("stands_config")
    if not path:
        return  # плагин установлен, но конфиг не задан: ведём себя как обычный pytest
    if getattr(config.option, "numprocesses", None) or hasattr(config, "workerinput"):
        raise pytest.UsageError("pytest-stands: для одного DUT нужен последовательный запуск без xdist")
    load_builtin_and_plugins()
    try:
        cfg = load_config(path)
        plan = build_plan(cfg)
    except (ConfigError, PlanError) as e:
        raise pytest.UsageError(f"pytest-stands: {e}") from e

    runlog = RunLog.create(config.getoption("stands_artifacts"))
    shutil.copyfile(path, runlog.directory / "config.applied.yaml")
    runtime = StandsRuntime(cfg, plan, runlog)
    config.stash[fixtures.RUNTIME] = runtime
    config.pluginmanager.register(runtime, "stands-runtime")
    config.pluginmanager.register(fixtures, "stands-fixtures")
    config.pluginmanager.register(runtime.fixtures_holder, "stands-stage-fixtures")


class StandsRuntime:
    """Живёт один прогон. Все хуки и динамические фикстуры одной группы."""

    def __init__(self, cfg, plan: list[PlannedStage], runlog: RunLog):
        self.cfg = cfg
        self.plan = plan
        self.log = runlog
        self.by_name = {stage.name: stage for stage in plan}
        self.stop_reason: str | None = None
        self.fixtures_holder = ModuleType("stands_fixtures")
        for stage in plan:
            setattr(self.fixtures_holder, stage.fixture_name, self._make_stage_fixture(stage))

    def _make_stage_fixture(self, planned: PlannedStage):
        log = self.log

        def _fixture(request):
            stage = planned.cls(planned.params, log)
            stage.instance_name = planned.name
            for interface, source in planned.inputs.items():
                provider = self.by_name[source]
                stage.inputs[interface] = request.getfixturevalue(provider.fixture_name)
            name = planned.name
            log.event("stage.setup.start", stage=name, layer=planned.cls.layer.value)
            # Register before setup so pytest also finalizes a partially opened stage.
            request.addfinalizer(lambda: self._cleanup(stage))
            try:
                self._setup(stage, planned.retries)
            except Exception as error:
                log.event("stage.setup.failed", stage=name, error=repr(error))
                raise
            log.event("stage.setup.done", stage=name)
            return stage

        return pytest.fixture(scope="session", name=planned.fixture_name)(_fixture)

    def _setup(self, stage, retries: int) -> None:
        with _deadline(stage, self.cfg.timeouts.step):
            for attempt in range(retries + 1):
                stage.remaining()
                try:
                    stage.setup()
                    return
                except stage.retry_on as error:
                    if attempt == retries:
                        raise
                    self.log.event("stage.retry", stage=stage.instance_name, retry=attempt + 1, error=repr(error))
                    stage.teardown()

    def _cleanup(self, stage) -> None:
        name = stage.instance_name
        try:
            try:
                self.log.event("stage.teardown.start", stage=name)
            finally:
                with _deadline(stage, self.cfg.timeouts.cleanup):
                    stage.teardown()
        except Exception as e:
            self.log.event("stage.teardown.failed", stage=name, error=repr(e))
            self.stop(f"ошибка очистки этапа {name}")
            raise
        else:
            self.log.event("stage.teardown.done", stage=name)

    @pytest.fixture(scope="session", autouse=True)
    def _stands_group(self, request: pytest.FixtureRequest) -> dict:
        """Поднимает этапы строго в порядке конфига. Teardown pytest делает в обратном порядке."""
        stages = {}
        for planned in self.plan:
            stages[planned.name] = request.getfixturevalue(planned.fixture_name)
        return stages

    @pytest.fixture(scope="session")
    def stands(self, _stands_group: dict) -> dict:
        """Подготовленные этапы по типу. Тесты работают через них, а не создают окружение сами."""
        return _stands_group

    # остановка группы

    def stop(self, reason: str) -> None:
        if self.stop_reason is None:
            self.stop_reason = reason
            self.log.event("group.stopped", reason=reason)

    # хуки

    def pytest_report_header(self, config):
        steps = " → ".join(p.name if p.name == p.cls.name else f"{p.name} ({p.cls.name})" for p in self.plan)
        return [f"DUT: {self.cfg.dut.type} | {steps}", f"Артефакты: {self.log.directory}"]

    def pytest_collection_modifyitems(self, session, config, items):
        wanted = self.cfg.tests
        chosen, used = [], set()
        self.shell_sources = {}
        for selection in wanted:
            t = selection if isinstance(selection, str) else selection.nodeid
            source = self.cfg.bindings.shell
            if not isinstance(selection, str):
                source = selection.bindings.shell or source
            matched = [it for it in items
                       if it.nodeid == t or it.nodeid.startswith(t + "[") or it.nodeid.startswith(t + "::")]
            if not matched:
                raise pytest.UsageError(f"pytest-stands: тест из конфига не найден: {t}")
            for it in matched:
                if id(it) not in used:
                    if not source and "_stands_shell_source" in getattr(it, "fixturenames", ()):
                        raise pytest.UsageError(f"pytest-stands: {it.nodeid} требует bindings.shell")
                    self.shell_sources[it.nodeid] = source
                    used.add(id(it))
                    chosen.append(it)
        deselected = [it for it in items if id(it) not in used]
        if deselected:
            config.hook.pytest_deselected(items=deselected)
        items[:] = chosen  # порядок как в YAML

    @pytest.hookimpl(tryfirst=True)
    def pytest_runtest_setup(self, item):
        if self.stop_reason is not None:
            self.log.event("test.skipped", test=item.nodeid, reason=self.stop_reason)
            pytest.skip(f"группа остановлена: {self.stop_reason}")
        self.log.event("test.start", test=item.nodeid)

    @pytest.hookimpl(hookwrapper=True)
    def pytest_runtest_makereport(self, item, call):
        outcome = yield
        report = outcome.get_result()
        if report.failed:
            self.log.event("test.failed", test=item.nodeid, when=report.when)
            self.stop(f"{item.nodeid} ({report.when}) упал")
        elif report.skipped and self.stop_reason is None:
            self.log.event("test.skipped", test=item.nodeid, when=report.when)
        elif report.when == "call" and report.passed:
            self.log.event("test.passed", test=item.nodeid)

    def pytest_sessionfinish(self, session, exitstatus):
        """Clean up successful run artifacts and record the final exit status."""
        if exitstatus == pytest.ExitCode.OK:
            for path in self.log.remove_on_success:
                try:
                    path.unlink(missing_ok=True)
                except OSError as exc:
                    self.log.event("artifact.cleanup.failed", path=path, error=repr(exc))
                    session.exitstatus = pytest.ExitCode.TESTS_FAILED
                    session.config.issue_config_time_warning(
                        pytest.PytestWarning(f"pytest-stands: не удалось удалить {path}: {exc}"),
                        stacklevel=2,
                    )
        self.log.event("session.finish", exitstatus=int(session.exitstatus))
