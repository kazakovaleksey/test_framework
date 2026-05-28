import pytest

from utils.config_loader import load_interfaces

# Для тестов, которым нужен interface через фикстуру (не через parametrize в файле)
INTERFACES = load_interfaces()


@pytest.fixture(params=INTERFACES, ids=lambda x: f"{x.target}::{x.name}")
def interface(request):
    return request.param
