"""Fixtures registered only for configured stand sessions."""

import pytest

RUNTIME = pytest.StashKey()


@pytest.fixture(scope="session", autouse=True)
def _stands_group(request):
    """Prepare once in YAML order. Pytest finalizes the stage fixtures in reverse."""
    return {p.name: request.getfixturevalue(p.fixture_name) for p in request.config.stash[RUNTIME].plan}


@pytest.fixture(scope="session")
def stands(_stands_group):
    """Stages keyed by their YAML names."""
    return _stands_group


@pytest.fixture
def _stands_shell_source(request):
    source = request.config.stash[RUNTIME].shell_sources.get(request.node.nodeid)
    if not source:
        raise pytest.UsageError(f"{request.node.nodeid} требует bindings.shell")
    return source


@pytest.fixture
def shell(_stands_shell_source, _stands_group):
    """Use the selected shell without coupling portable tests to a stage name."""
    return _stands_group[_stands_shell_source].shell


@pytest.fixture(scope="session")
def artifacts_dir(request):
    """Directory shared by the tests in one run."""
    return request.config.stash[RUNTIME].log.directory
