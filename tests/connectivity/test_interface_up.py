'''
test_interface_is_up	Все интерфейсы из конфига host.yaml в состоянии UP на таргете
'''
import allure
import pytest
from paramiko.ssh_exception import SSHException

from utils.targets import load_interfaces
from utils.error_handling import (
    fail_ssh_error,
    assert_interface_up,
)
from utils.logger import logger
from utils.network import show_interface

INTERFACES = load_interfaces()


@pytest.mark.parametrize(
    "interface",
    INTERFACES,
    ids=lambda iface: f"{iface.target}::{iface.name}",
)
@allure.feature("Connectivity")
@allure.story("Interface UP on target")
def test_interface_is_up(interface, target_ssh):
    logger.info(
        f"Проверка {interface.name} ({interface.ifname})"
        + (f" {interface.cidr}" if interface.cidr else "")
    )

    with allure.step(f"Таргет {interface.target}: {target_ssh.target_endpoint}"):
        try:
            result = show_interface(target_ssh, interface.ifname)
        except (SSHException, OSError) as exc:
            fail_ssh_error(interface.ifname, exc, target_ssh=target_ssh)
            return

        allure.attach(
            result.output,
            name="ip_link_output",
            attachment_type=allure.attachment_type.TEXT,
        )

        assert_interface_up(
            interface.ifname,
            result,
            target_ssh=target_ssh,
        )

    logger.info(f"[{interface.target}] {interface.ifname} — UP")