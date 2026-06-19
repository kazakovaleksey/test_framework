import allure
import pytest

from clients.ssh_client import SSHClient
from utils.logger import logger


@pytest.fixture(scope="session")
def jump(config) -> SSHClient:
    j = config["ssh"]["jump"]
    endpoint = f"{j['user']}@{j['host']}:{j.get('port', 22)}"
    logger.info(f"Session: connecting to jump host ({endpoint})")

    client = SSHClient(
        host=j["host"],
        port=j.get("port", 22),
        user=j["user"],
        auth_cfg={},
        label="jump",
    )

    try:
        client.run("echo alive", timeout=10)
    except Exception:
        logger.exception(f"Session: jump host unavailable ({endpoint})")
        client.close()
        raise

    logger.info(f"Session: jump host available ({endpoint})")
    yield client

    logger.info(f"Session: disconnecting from jump ({endpoint})")
    client.close()


@pytest.fixture(autouse=True)
def verify_jump_host_available(jump):
    with allure.step("Precheck: jump host available"):
        try:
            code, out, err = jump.run("echo alive", timeout=10)
        except Exception as exc:
            pytest.fail(f"Jump host is unavailable: {exc!r}")

        assert code == 0 and "alive" in out, (
            "Jump host healthcheck failed\n"
            f"exit code: {code}\n"
            f"stdout:\n{out}\n"
            f"stderr:\n{err}"
        )
