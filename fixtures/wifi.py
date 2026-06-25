import pytest

from utils.connectivity.models import ConnectivityTarget


@pytest.fixture
def wifi_adapter_target(request) -> ConnectivityTarget:
    return request.param


@pytest.fixture
def wifi_adapter_target_name(wifi_adapter_target: ConnectivityTarget) -> str:
    return wifi_adapter_target.name


@pytest.fixture
def wifi_adapter_host(wifi_adapter_target: ConnectivityTarget) -> str:
    return wifi_adapter_target.host


@pytest.fixture
def wifi_adapter_expected(wifi_adapter_target: ConnectivityTarget) -> int:
    expected = wifi_adapter_target.check("wifi").get("adapters")
    if expected is None:
        raise ValueError(f"{wifi_adapter_target.name}: expected Wi-Fi adapter count is not set")
    return int(expected)


@pytest.fixture
def wifi_adapter_config(wifi_adapter_target: ConnectivityTarget) -> dict:
    return wifi_adapter_target.config
