import allure
from utils.logger import logger


@allure.feature("Jump-хост")
@allure.story("Доступность интернета")
def test_internet_access(jump):
    logger.info("Проверка доступности интернета с jump-хоста")

    with allure.step("Выполняем ping 8.8.8.8"):
        code, out, err = jump.run("ping -c 3 8.8.8.8")
        logger.info(f"exit code: {code}")
        logger.info(f"stdout: {out.strip()}")
        if err:
            logger.warning(f"stderr: {err.strip()}")

    with allure.step("Проверяем результат"):
        assert code == 0, f"Интернет недоступен:\n{out}"
        logger.info("Интернет доступен")