import pytest


@pytest.fixture
def wifi_adapter_target(request):
    return request.param


@pytest.fixture
def wifi_adapter_target_name(wifi_adapter_target) -> str:
    return wifi_adapter_target[0]


@pytest.fixture
def wifi_adapter_host(wifi_adapter_target) -> str:
    return wifi_adapter_target[1]


@pytest.fixture
def wifi_adapter_expected(wifi_adapter_target) -> int:
    return wifi_adapter_target[2]


@pytest.fixture
def wifi_adapter_config(wifi_adapter_target) -> dict:
    return wifi_adapter_target[3]
