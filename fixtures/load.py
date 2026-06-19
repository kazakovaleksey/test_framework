import pytest


def _is_load_host(name: str, cfg: dict) -> bool:
    return cfg.get("load", True)


@pytest.fixture
def load_target(request):
    return request.param


@pytest.fixture
def load_target_name(load_target) -> str:
    return load_target[0]


@pytest.fixture
def load_host(load_target) -> str:
    return load_target[1]
