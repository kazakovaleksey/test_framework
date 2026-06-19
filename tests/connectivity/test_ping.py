import allure
import pytest

from utils.logger import logger
from utils.error_handling.host_errors import assert_host_reachable


@allure.feature("Ping targets")
@allure.story("Доступность таргета с jump-хоста")
@pytest.mark.multi_ping
def test_ping_target(jump, config, jump_iface_name, target_name, host):
    ssh = config.get("ssh", {})
    jump_cfg = ssh["jump"]
    interfaces = jump_cfg.get("interfaces", [])

    jump_iface = next(i for i in interfaces if i["name"] == jump_iface_name)
    jump_bind_ip = jump_iface["ip"]

    logger.info(f"[{jump_iface_name} -> {target_name}] Ping {host} с jump ({jump.endpoint}), bind={jump_bind_ip}")

    with allure.step(f"Ping {host} с jump-хоста через {jump_iface_name}"):
        code, out, err = jump.run(f"ping -I {jump_bind_ip} -c 3 {host}")
        logger.info(f"exit code: {code}")
        logger.info(f"stdout: {out.strip()}")
        if err:
            logger.warning(f"stderr: {err.strip()}")

    # with allure.step("Проверка доступности target-хоста"):
    #     assert_host_reachable(jump, host, timeout=10, target_ssh=jump)