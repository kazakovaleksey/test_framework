# fixtures/load.py
import pytest
from utils.targets import ssh_targets
from utils.config_loader import load_config


def _is_load_host(name: str, cfg: dict) -> bool:
    """
    По умолчанию все таргеты участвуют в load-тестах.
    Можно ограничить через поле в host.yaml:
      load: false
    """
    return cfg.get("load", True)


_LOAD_TARGETS = [
    (name, cfg["host"])
    for name, cfg in ssh_targets(load_config()).items()
    if _is_load_host(name, cfg) and cfg.get("host")
]


@pytest.fixture(params=_LOAD_TARGETS, ids=lambda x: x[0])
def load_target(request):
    """Возвращает кортеж (target_name, host) для load-тестов."""
    return request.param


@pytest.fixture
def load_target_name(load_target) -> str:
    return load_target[0]


@pytest.fixture
def load_host(load_target) -> str:
    return load_target[1]