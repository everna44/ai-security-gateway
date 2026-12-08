from unittest.mock import AsyncMock

import pytest


def pytest_addoption(parser):
    parser.addoption("--postgres", action="store_true", help="Run PostgreSQL audit integration tests")


@pytest.fixture(autouse=True)
def audit_writer(monkeypatch, request):
    if request.node.get_closest_marker("postgres") and request.config.getoption("--postgres"):
        return None
    writer = AsyncMock()
    monkeypatch.setattr("main.save_request_log", writer)
    return writer


def pytest_collection_modifyitems(config, items):
    if not config.getoption("--postgres"):
        skip = pytest.mark.skip(reason="PostgreSQL integration requires --postgres")
        for item in items:
            if item.get_closest_marker("postgres"):
                item.add_marker(skip)
