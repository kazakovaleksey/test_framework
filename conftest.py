# Conftest.py (изменения в pytest_generate_tests)

from datetime import datetime
import time

import allure
import pytest

from utils.config_loader import load_config
from utils.logger import logger
from utils.param_collectors import (
    collect_ping_params,
    collect_iperf_pairs,
    collect_usb_modem_targets,
    collect_wifi_adapter_targets,
    collect_hsm_targets,
)
from utils.targets import get_all_targets, load_interfaces
from utils.firmware.firmware_config import get_firmware_targets, load_firmware_config
from utils.target_filter import filter_items_by_target, get_selected_targets

pytest_plugins = [
    "fixtures.config",
    "fixtures.jump",
    "fixtures.ssh",
    "fixtures.interfaces",
    "fixtures.iperf",
    "fixtures.nvme",
    "fixtures.load",
    "fixtures.lte",
    "fixtures.wifi",
    "fixtures.hsm",
    "fixtures.firmware",
]


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="milliseconds")


@pytest.fixture(autouse=True)
def test_timing(request):
    started_at = _now_iso()
    started = time.monotonic()
    logger.info("[%s] test started at %s", request.node.nodeid, started_at)

    yield

    finished_at = _now_iso()
    elapsed_sec = time.monotonic() - started
    logger.info(
        "[%s] test finished at %s elapsed=%.3fs",
        request.node.nodeid,
        finished_at,
        elapsed_sec,
    )
    allure.attach(
        "\n".join(
            [
                f"test: {request.node.nodeid}",
                f"started_at: {started_at}",
                f"finished_at: {finished_at}",
                f"elapsed_sec: {elapsed_sec:.3f}",
            ]
        ),
        name="test timing",
        attachment_type=allure.attachment_type.TEXT,
    )


def pytest_configure(config):
    config.addinivalue_line("markers", "multi_ping: ping tests using jump interface matrix")
    config.addinivalue_line("markers", "multi_jump: iperf tests using jump interface matrix")
    config.addinivalue_line("markers", "smoke: quick read-only checks")
    config.addinivalue_line("markers", "throughput: network or storage throughput checks")
    config.addinivalue_line("markers", "load: CPU/RAM load checks")
    config.addinivalue_line("markers", "firmware: firmware update checks")
    config.addinivalue_line("markers", "destructive: tests that change device state or write to storage/flash")
    config.addinivalue_line("markers", "long: long-running tests")


def pytest_collection_modifyitems(config, items):
    for item in items:
        nodeid = item.nodeid.replace("\\", "/")
        if "/tests/connectivity/" in f"/{nodeid}":
            item.add_marker(pytest.mark.smoke)
        if "/tests/throughput/test_iperf" in f"/{nodeid}":
            item.add_marker(pytest.mark.throughput)
            item.add_marker(pytest.mark.long)
        if "/tests/throughput/test_nvme.py" in f"/{nodeid}":
            item.add_marker(pytest.mark.throughput)
            item.add_marker(pytest.mark.destructive)
            item.add_marker(pytest.mark.long)
        if "/tests/throughput/test_nvme_fio.py" in f"/{nodeid}":
            item.add_marker(pytest.mark.throughput)
            item.add_marker(pytest.mark.destructive)
            item.add_marker(pytest.mark.long)
        if "/tests/throughput/test_nvme_multiflow.py" in f"/{nodeid}":
            item.add_marker(pytest.mark.throughput)
            item.add_marker(pytest.mark.destructive)
            item.add_marker(pytest.mark.long)
        if "/tests/load/" in f"/{nodeid}":
            item.add_marker(pytest.mark.load)
            item.add_marker(pytest.mark.long)
        if "/tests/update/" in f"/{nodeid}":
            item.add_marker(pytest.mark.firmware)
            item.add_marker(pytest.mark.destructive)
            item.add_marker(pytest.mark.long)


def _is_load_host(name: str, cfg: dict) -> bool:
    return cfg.get("load", True)


def _is_nvme_host(name: str, cfg: dict | None = None) -> bool:
    return bool(cfg and cfg.get("nvme_mount"))


def _jump_interface_names(config: dict) -> list[str]:
    interfaces = config.get("ssh", {}).get("jump", {}).get("interfaces", [])
    return [
        item["name"] for item in interfaces
        if isinstance(item, dict) and item.get("name")
    ]


def _parametrize_interfaces(metafunc, config: dict, selected_targets: set[str]) -> bool:
    if "interface" not in metafunc.fixturenames:
        return False

    interfaces = filter_items_by_target(
        load_interfaces(config),
        selected_targets,
        lambda iface: iface.target,
    )
    metafunc.parametrize(
        "interface",
        interfaces,
        ids=lambda iface: f"{iface.target}::{iface.name}",
        indirect=True,
    )
    return True


def _parametrize_load_target(metafunc, config: dict, selected_targets: set[str]) -> bool:
    if "load_target" not in metafunc.fixturenames:
        return False

    targets = filter_items_by_target(
        [
            (name, cfg["host"])
            for name, cfg in get_all_targets(config).items()
            if _is_load_host(name, cfg) and cfg.get("host")
        ],
        selected_targets,
        lambda item: item[0],
    )
    metafunc.parametrize(
        "load_target",
        targets,
        ids=[item[0] for item in targets],
        indirect=True,
    )
    return True


def _parametrize_nvme_target(metafunc, config: dict, selected_targets: set[str]) -> bool:
    if "nvme_target" not in metafunc.fixturenames:
        return False

    targets = filter_items_by_target(
        [
            (name, cfg["host"], cfg["nvme_mount"])
            for name, cfg in get_all_targets(config).items()
            if _is_nvme_host(name, cfg) and cfg.get("host")
        ],
        selected_targets,
        lambda item: item[0],
    )
    metafunc.parametrize(
        "nvme_target",
        targets,
        ids=[item[0] for item in targets],
        indirect=True,
    )
    return True


def _parametrize_firmware_target(metafunc, selected_targets: set[str]) -> bool:
    if "firmware_target" not in metafunc.fixturenames:
        return False

    try:
        targets = get_firmware_targets(load_firmware_config())
    except FileNotFoundError:
        targets = []
    targets = filter_items_by_target(targets, selected_targets, lambda item: item[0])
    metafunc.parametrize(
        "firmware_target",
        targets,
        ids=[name for name, _ in targets],
        indirect=True,
    )
    return True


def _parametrize_iperf_pairs(metafunc, config: dict, selected_targets: set[str]) -> bool:
    if not {"server_name", "client_name"}.issubset(metafunc.fixturenames):
        return False

    pairs = collect_iperf_pairs(config)
    if selected_targets:
        pairs = [
            (server, client)
            for server, client in pairs
            if server in selected_targets and client in selected_targets
        ]
    metafunc.parametrize(
        "server_name,client_name",
        pairs,
        ids=[f"{server}->{client}" for server, client in pairs],
    )
    return True


def _parametrize_multi_ping(metafunc, config: dict, selected_targets: set[str]) -> bool:
    required = {"jump_iface_name", "target_name", "host"}
    if "multi_ping" not in metafunc.definition.keywords or not required.issubset(metafunc.fixturenames):
        return False

    target_params = filter_items_by_target(
        collect_ping_params(config),
        selected_targets,
        lambda item: item[0],
    )
    params = [
        pytest.param(jump_iface_name, target_name, host, id=f"{jump_iface_name}-{target_name}")
        for jump_iface_name in _jump_interface_names(config)
        for target_name, host in target_params
    ]
    metafunc.parametrize("jump_iface_name,target_name,host", params)
    return True


def _parametrize_multi_jump(metafunc, config: dict, selected_targets: set[str]) -> bool:
    required = {"jump_iface_name", "target_name"}
    if "multi_jump" not in metafunc.definition.keywords or not required.issubset(metafunc.fixturenames):
        return False

    jump_iface_names = _jump_interface_names(config)
    target_names = filter_items_by_target(
        list(get_all_targets(config).keys()),
        selected_targets,
        lambda name: name,
    )
    metafunc.parametrize("jump_iface_name", jump_iface_names, ids=jump_iface_names)
    metafunc.parametrize("target_name", target_names, ids=target_names)
    return True


def _parametrize_ping_target(metafunc, config: dict, selected_targets: set[str]) -> bool:
    if not {"target_name", "host"}.issubset(metafunc.fixturenames):
        return False

    targets = filter_items_by_target(
        collect_ping_params(config),
        selected_targets,
        lambda item: item[0],
    )
    metafunc.parametrize("target_name,host", targets)
    return True


def _parametrize_connectivity_target(
    metafunc,
    config: dict,
    selected_targets: set[str],
    *,
    fixture_name: str,
    collector,
) -> bool:
    if fixture_name not in metafunc.fixturenames:
        return False

    targets = filter_items_by_target(
        collector(config),
        selected_targets,
        lambda item: item.name,
    )
    metafunc.parametrize(
        fixture_name,
        targets,
        ids=[target.name for target in targets],
        indirect=True,
    )
    return True


def pytest_generate_tests(metafunc):
    config = load_config()
    selected_targets = get_selected_targets(metafunc.config)
    logger.info(f"pytest_generate_tests called for {metafunc.function.__name__}")

    handlers = (
        lambda: _parametrize_interfaces(metafunc, config, selected_targets),
        lambda: _parametrize_load_target(metafunc, config, selected_targets),
        lambda: _parametrize_nvme_target(metafunc, config, selected_targets),
        lambda: _parametrize_firmware_target(metafunc, selected_targets),
        lambda: _parametrize_iperf_pairs(metafunc, config, selected_targets),
        lambda: _parametrize_multi_ping(metafunc, config, selected_targets),
        lambda: _parametrize_multi_jump(metafunc, config, selected_targets),
        lambda: _parametrize_ping_target(metafunc, config, selected_targets),
        lambda: _parametrize_connectivity_target(
            metafunc,
            config,
            selected_targets,
            fixture_name="usb_modem_target",
            collector=collect_usb_modem_targets,
        ),
        lambda: _parametrize_connectivity_target(
            metafunc,
            config,
            selected_targets,
            fixture_name="wifi_adapter_target",
            collector=collect_wifi_adapter_targets,
        ),
        lambda: _parametrize_connectivity_target(
            metafunc,
            config,
            selected_targets,
            fixture_name="hsm_target",
            collector=collect_hsm_targets,
        ),
    )

    for handler in handlers:
        if handler():
            return
