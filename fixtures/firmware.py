import pytest

from clients.ssh_client import SSHClient
from utils.firmware.firmware_config import (
    get_firmware_targets,
    get_firmware_tmp_dir,
    get_upgrade_tool_dir,
    load_firmware_config,
)


@pytest.fixture(scope="session")
def firmware_config() -> dict:
    return load_firmware_config()


@pytest.fixture(scope="session")
def firmware_targets(firmware_config) -> list[tuple[str, dict]]:
    return get_firmware_targets(firmware_config)


@pytest.fixture
def firmware_target(request):
    return request.param


@pytest.fixture
def firmware_target_name(firmware_target) -> str:
    return firmware_target[0]


@pytest.fixture
def firmware_cfg(firmware_target) -> dict:
    return firmware_target[1]


@pytest.fixture
def firmware_host(firmware_target_name, config) -> str:
    target_cfg = config.get("ssh", {}).get(firmware_target_name, {})
    host = target_cfg.get("host")
    if not host:
        pytest.skip(f"Host for '{firmware_target_name}' not found in host.yaml")
    return host


@pytest.fixture
def jump2(config) -> SSHClient:
    j = config["ssh"]["jump"]
    client = SSHClient(
        host=j["host"],
        port=j.get("port", 22),
        user=j["user"],
        auth_cfg={},
        label="jump2",
    )
    yield client
    client.close()


@pytest.fixture
def upgrade_tool_dir(firmware_config) -> str:
    return get_upgrade_tool_dir(firmware_config)


@pytest.fixture
def firmware_tmp_dir(firmware_config) -> str:
    return get_firmware_tmp_dir(firmware_config)


@pytest.fixture
def jump_sudo_password(config) -> str | None:
    return config.get("ssh", {}).get("jump", {}).get("pass")
