'''
test_ping_target	Таргет хосты доступны с jump-хоста через ping
'''

import allure

from utils.logger import logger
from utils.error_handling.host_errors import assert_host_reachable




@allure.feature("Ping targets")
@allure.story("Доступность таргета с jump-хоста")
def test_ping_target(jump, target_name, host):
    logger.info(f"[{target_name}] Ping {host} с jump ({jump.endpoint})")

    with allure.step(f"Ping {host} с jump-хоста"):
        code, out, err = jump.run(f"ping -c 3 {host}")
        logger.info(f"exit code: {code}")
        logger.info(f"stdout: {out.strip()}")
        if err:
            logger.warning(f"stderr: {err.strip()}")

    with allure.step("Проверка доступности target-хоста"):
        assert_host_reachable(jump, host, timeout=10, target_ssh=jump)
