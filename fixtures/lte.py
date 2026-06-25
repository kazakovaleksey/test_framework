import pytest

from utils.connectivity.models import ConnectivityTarget


@pytest.fixture
def usb_modem_target(request) -> ConnectivityTarget:
    return request.param


@pytest.fixture
def usb_modem_target_name(usb_modem_target: ConnectivityTarget) -> str:
    return usb_modem_target.name


@pytest.fixture
def usb_modem_host(usb_modem_target: ConnectivityTarget) -> str:
    return usb_modem_target.host


@pytest.fixture
def usb_modem_expected(usb_modem_target: ConnectivityTarget) -> int:
    expected = usb_modem_target.check("lte").get("modems")
    if expected is None:
        raise ValueError(f"{usb_modem_target.name}: expected LTE modem count is not set")
    return int(expected)
