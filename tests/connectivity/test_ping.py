import allure
import pytest

from utils.config_loader import load_config
from utils.test_params import collect_ping_params
from utils.logger import logger


def pytest_generate_tests(metafunc):
    if "target_name" in metafunc.fixturenames and "host" in metafunc.fixturenames:
        metafunc.parametrize(
            "target_name,host",
            collect_ping_params(load_config()),
        )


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

    with allure.step("Check result"):
        assert code == 0, f"Таргет {target_name} ({host}) недоступен с jump:\n{out}"
        logger.info(f"[{target_name}] {host} доступен")
