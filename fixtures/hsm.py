import pytest

from utils.connectivity.models import ConnectivityTarget


@pytest.fixture
def hsm_target(request) -> ConnectivityTarget:
    return request.param


@pytest.fixture
def hsm_target_name(hsm_target: ConnectivityTarget) -> str:
    return hsm_target.name


@pytest.fixture
def hsm_host(hsm_target: ConnectivityTarget) -> str:
    return hsm_target.host
