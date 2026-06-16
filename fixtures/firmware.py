import pytest

from utils.firmware.firmware_config import (
    load_firmware_config,
    get_firmware_targets,
    get_upgrade_tool_dir,
    get_firmware_tmp_dir,
)
from clients.ssh_client import SSHClient


@pytest.fixture(scope="session")
def firmware_config() -> dict:
    """
    Session-scoped fixture для firmware.yaml.
    Загружается один раз за сессию.
    """
    return load_firmware_config()


@pytest.fixture(scope="session")
def firmware_targets(firmware_config) -> list[tuple[str, dict]]:
    """
    Session-scoped список таргетов из firmware_config.
    """
    return get_firmware_targets(firmware_config)


def _load_targets_lazy() -> list[tuple[str, dict]]:
    """Ленивая загрузка для параметризации (при импорте модуля)."""
    try:
        return get_firmware_targets(load_firmware_config())
    except FileNotFoundError:
        return []


_FIRMWARE_TARGETS = _load_targets_lazy()


@pytest.fixture(params=_FIRMWARE_TARGETS, ids=lambda x: x[0])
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
    """IP таргета из host.yaml — по имени секции совпадающему с firmware.yaml."""
    target_cfg = config.get("ssh", {}).get(firmware_target_name, {})
    host = target_cfg.get("host")
    if not host:
        pytest.skip(
            f"Хост для '{firmware_target_name}' не найден в host.yaml"
        )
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
    """Путь к upgrade_tool на jump-хосте (общий для всех таргетов)."""
    return get_upgrade_tool_dir(firmware_config)


@pytest.fixture
def firmware_tmp_dir(firmware_config) -> str:
    """Путь для временных файлов прошивки на jump-хосте (общий для всех)."""
    return get_firmware_tmp_dir(firmware_config)


@pytest.fixture
def jump_sudo_password(config) -> str | None:
    """sudo_password для команд на jump-хосте (picocom, upgrade_tool)."""
    return config.get("ssh", {}).get("jump", {}).get("pass")