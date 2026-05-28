import allure
import pytest
from paramiko.ssh_exception import SSHException

from utils.config_loader import load_interfaces
from utils.error_handling import (
    classify_interface_error,
    fail_interface_error,
    fail_ssh_error,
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
def test_interface_is_up(interface, jump, target_ssh):
    jump_ep = jump.endpoint
    target_ep = target_ssh.target_endpoint

    logger.info(
        f"Проверка {interface.name} ({interface.ifname})"
        + (f" {interface.cidr}" if interface.cidr else "")
    )

    with allure.step(f"1. Jump-хост: {jump_ep}"):
        logger.info(f"Шаг 1: runner → jump ({jump_ep})")
        code, out, err = jump.run("hostname")
        logger.info(f"Jump hostname: exit={code}, stdout={out.strip()!r}")
        assert code == 0, f"Jump-хост недоступен: {err or out}"

    with allure.step(f"2. Таргет {interface.target}: {target_ep} (через jump)"):
        logger.info(
            f"Шаг 2: jump ({jump_ep}) → target '{interface.target}' ({target_ep})"
        )
        try:
            result = show_interface(target_ssh, interface.ifname)
        except (SSHException, OSError) as exc:
            fail_ssh_error(interface.ifname, exc, target_ssh=target_ssh)
            return

        logger.info(f"Команда на таргете: exit={result.returncode}")

    allure.attach(
        result.output,
        name="ip_link_output",
        attachment_type=allure.attachment_type.TEXT,
    )

    with allure.step(f"3. Интерфейс {interface.ifname} в состоянии UP"):
        if result.returncode != 0:
            fail_interface_error(
                interface.ifname,
                classify_interface_error(result),
                result.output,
                target_ssh=target_ssh,
            )
        if ",UP," not in result.stdout:
            fail_interface_error(
                interface.ifname,
                classify_interface_error(result),
                result.stdout,
                target_ssh=target_ssh,
            )
        logger.info(f"[{interface.target}] {interface.ifname} — UP")
