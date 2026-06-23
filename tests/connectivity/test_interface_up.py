import allure
from paramiko.ssh_exception import SSHException

from utils.connectivity.interface import (
    attach_interface_status,
    get_interface_status,
    validate_interface_is_up,
)
from utils.error_handling import fail_ssh_error
from utils.logger import logger


@allure.feature("Connectivity")
@allure.story("Interface UP on target")
def test_interface_is_up(interface, target_ssh):
    logger.info(
        "Check %s (%s)%s",
        interface.name,
        interface.ifname,
        f" {interface.cidr}" if interface.cidr else "",
    )

    with allure.step(f"Target {interface.target}: {target_ssh.target_endpoint}"):
        try:
            result = get_interface_status(target_ssh, interface)
        except (SSHException, OSError) as exc:
            fail_ssh_error(interface.ifname, exc, target_ssh=target_ssh)
            return

        attach_interface_status(result)
        validate_interface_is_up(interface, result, target_ssh=target_ssh)

    logger.info("[%s] %s is UP", interface.target, interface.ifname)
