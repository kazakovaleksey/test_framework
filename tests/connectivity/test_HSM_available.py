import allure

from utils.connectivity.command import attach_command_result
from utils.connectivity.hsm import run_hsm_check, validate_hsm_available
from utils.connectivity.models import ConnectivityTarget
from utils.error_handling.host_errors import assert_host_reachable
from utils.logger import logger


@allure.feature("Connectivity")
@allure.story("HSM availability")
@allure.title("HSM available: {hsm_target_name}")
def test_HSM_available(jump, hsm_target: ConnectivityTarget, hsm_target_name: str):
    target = hsm_target

    logger.info("[%s] HSM check on host=%s", target.name, target.host)

    with allure.step("Precheck: target host reachable"):
        assert_host_reachable(jump, target.host, timeout=10, target_ssh=jump, target_name=target.name)

    with allure.step("Run HSM self-test: cd /usr/bin && main2 07"):
        result = run_hsm_check(jump, target.host)
        attach_command_result(result, "HSM main2 07 output")
        logger.info(
            "[%s] HSM command exit=%s output=%r error=%r",
            target.name,
            result.exit_code,
            result.stdout.strip(),
            result.stderr.strip(),
        )

    errors = validate_hsm_available(target.name, result)
    assert not errors, "\n".join(errors)

    logger.info("[%s] HSM available: Test ok marker found", target.name)
