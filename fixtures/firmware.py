import json
from pathlib import Path

import pytest

from clients.ssh_client import SSHClient
from utils.firmware.firmware_config import (
    get_firmware_targets,
    get_firmware_tmp_dir,
    get_upgrade_tool_dir,
    load_firmware_config,
)
from utils.firmware.test_layer import ensure_test_layer_for_targets
from utils.targets import get_all_targets
from utils.target_filter import filter_target_dict, get_selected_targets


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


@pytest.fixture(scope="session")
def upgrade_tool_dir(firmware_config) -> str:
    return get_upgrade_tool_dir(firmware_config)


@pytest.fixture(scope="session")
def firmware_tmp_dir(firmware_config) -> str:
    return get_firmware_tmp_dir(firmware_config)


@pytest.fixture(scope="session")
def jump_sudo_password(config) -> str | None:
    return config.get("ssh", {}).get("jump", {}).get("pass")


@pytest.fixture(scope="session", autouse=True)
def ensure_test_layer_installed(
    request,
    jump,
    config,
):
    firmware_cfg = load_firmware_config()
    targets = filter_target_dict(get_all_targets(config), get_selected_targets(request.config))
    statuses = ensure_test_layer_for_targets(
        jump=jump,
        targets=targets,
        upgrade_tool_dir=get_upgrade_tool_dir(firmware_cfg),
        firmware_tmp_dir=get_firmware_tmp_dir(firmware_cfg),
        sudo_password=config.get("ssh", {}).get("jump", {}).get("pass"),
        power_config=config.get("test_settings") or config.get("power_reboot"),
        jump_interfaces=config.get("ssh", {}).get("jump", {}).get("interfaces", []),
        usb_serial_config=config.get("usb_serial", {}),
    )

    report_dir = Path(request.config.rootpath) / "report"
    report_dir.mkdir(parents=True, exist_ok=True)
    report_path = report_dir / "test_layer_uuids.json"
    report_path.write_text(
        json.dumps(
            {
                name: {
                    "installed": status.installed,
                    "uuid": status.uuid,
                    "error": status.error,
                    "check_command": status.check_command,
                    "check_exit_code": status.check_exit_code,
                    "check_stdout": status.check_stdout,
                    "check_stderr": status.check_stderr,
                }
                for name, status in statuses.items()
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return statuses
