# fixtures/lte.py
import pytest

@pytest.fixture
def usb_modem_target(request):
    """Параметризуется через pytest_generate_tests в корневом conftest.py."""
    return request.param

@pytest.fixture
def usb_modem_target_name(usb_modem_target) -> str:
    return usb_modem_target[0]

@pytest.fixture
def usb_modem_host(usb_modem_target) -> str:
    return usb_modem_target[1]

@pytest.fixture
def usb_modem_expected(usb_modem_target) -> int:
    return usb_modem_target[2]