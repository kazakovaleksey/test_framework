import pytest

from clients.ssh_client import SSHClient
from utils.logger import logger


@pytest.fixture(scope="session")
def jump(config) -> SSHClient:
    j = config["ssh"]["jump"]
    endpoint = f"{j['user']}@{j['host']}:{j.get('port', 22)}"
    logger.info(f"Сессия: подключение к jump-хосту ({endpoint})")

    client = SSHClient(
        host=j["host"],
        port=j.get("port", 22),
        user=j["user"],
        auth_cfg={},
        label="jump",
    )

    # healthcheck один раз на сессию
    try:
        client.run("echo alive", timeout=10)
    except Exception:
        logger.exception(f"Сессия: jump-хост недоступен ({endpoint})")
        client.close()
        raise

    logger.info(f"Сессия: jump-хост доступен ({endpoint})")
    yield client

    logger.info(f"Сессия: отключение от jump ({endpoint})")
    client.close()