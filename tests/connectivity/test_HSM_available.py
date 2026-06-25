import allure

from utils.connectivity.hsm import check_hsm_available
from utils.connectivity.models import ConnectivityTarget
from utils.test_steps import assert_no_errors


@allure.feature("Connectivity")
@allure.story("HSM availability")
@allure.title("HSM available: {hsm_target_name}")
def test_HSM_available(jump, hsm_target: ConnectivityTarget, hsm_target_name: str):
    target = hsm_target

    _, errors = check_hsm_available(
        jump,
        target_name=target.name,
        host=target.host,
    )
    assert_no_errors(errors)
