# Conftest.py (изменения в pytest_generate_tests)

import pytest

from utils.config_loader import load_config
from utils.logger import logger
from utils.param_collectors import (
    collect_ping_params,
    collect_iperf_pairs,
    collect_usb_modem_targets,
    collect_wifi_adapter_targets,
)
from utils.targets import get_all_targets, load_interfaces
from utils.firmware.firmware_config import get_firmware_targets, load_firmware_config
from fixtures.load import _is_load_host
from fixtures.nvme import _is_nvme_host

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
    "fixtures.firmware",
]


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
        if "/tests/load/" in f"/{nodeid}":
            item.add_marker(pytest.mark.load)
            item.add_marker(pytest.mark.long)
        if "/tests/update/" in f"/{nodeid}":
            item.add_marker(pytest.mark.firmware)
            item.add_marker(pytest.mark.destructive)
            item.add_marker(pytest.mark.long)


def pytest_generate_tests(metafunc):
    config = load_config()
    logger.info(f"pytest_generate_tests called for {metafunc.function.__name__}")

    if "interface" in metafunc.fixturenames:
        interfaces = load_interfaces(config)
        metafunc.parametrize(
            "interface",
            interfaces,
            ids=lambda iface: f"{iface.target}::{iface.name}",
            indirect=True,
        )
        return

    if "load_target" in metafunc.fixturenames:
        targets = [
            (name, cfg["host"])
            for name, cfg in get_all_targets(config).items()
            if _is_load_host(name, cfg) and cfg.get("host")
        ]
        metafunc.parametrize(
            "load_target",
            targets,
            ids=[item[0] for item in targets],
            indirect=True,
        )
        return

    if "nvme_target" in metafunc.fixturenames:
        targets = [
            (name, cfg["host"], cfg["nvme_mount"])
            for name, cfg in get_all_targets(config).items()
            if _is_nvme_host(name, cfg) and cfg.get("host")
        ]
        metafunc.parametrize(
            "nvme_target",
            targets,
            ids=[item[0] for item in targets],
            indirect=True,
        )
        return

    if "firmware_target" in metafunc.fixturenames:
        try:
            targets = get_firmware_targets(load_firmware_config())
        except FileNotFoundError:
            targets = []
        metafunc.parametrize(
            "firmware_target",
            targets,
            ids=[name for name, _ in targets],
            indirect=True,
        )
        return

    if {"server_name", "client_name"}.issubset(metafunc.fixturenames):
        pairs = collect_iperf_pairs(config)
        metafunc.parametrize(
            "server_name,client_name",
            pairs,
            ids=[f"{s}->{c}" for s, c in pairs],
        )
        return

    if "multi_ping" in metafunc.definition.keywords and {"jump_iface_name", "target_name", "host"}.issubset(metafunc.fixturenames):
        ssh = config.get("ssh", {})
        jump_cfg = ssh.get("jump", {})
        interfaces = jump_cfg.get("interfaces", [])

        jump_iface_names = [
            i["name"] for i in interfaces
            if isinstance(i, dict) and i.get("name")
        ]
        target_params = collect_ping_params(config)

        jump_target_params = []
        for jump_iface_name in jump_iface_names:
            for target_name, host in target_params:
                jump_target_params.append(
                    pytest.param(jump_iface_name, target_name, host, id=f"{jump_iface_name}-{target_name}")
                )

        metafunc.parametrize("jump_iface_name,target_name,host", jump_target_params)
        return

    if "multi_jump" in metafunc.definition.keywords and {"jump_iface_name", "target_name"}.issubset(metafunc.fixturenames):
        ssh = config.get("ssh", {})
        jump_cfg = ssh.get("jump", {})
        interfaces = jump_cfg.get("interfaces", [])

        jump_iface_names = [
            i["name"] for i in interfaces
            if isinstance(i, dict) and i.get("name")
        ]
        target_names = list(get_all_targets(config).keys())

        metafunc.parametrize("jump_iface_name", jump_iface_names, ids=jump_iface_names)
        metafunc.parametrize("target_name", target_names, ids=target_names)
        return

    if {"target_name", "host"}.issubset(metafunc.fixturenames):
        metafunc.parametrize("target_name,host", collect_ping_params(config))
        return

    if {"usb_modem_target"}.issubset(metafunc.fixturenames):
        targets = collect_usb_modem_targets(config)
        metafunc.parametrize(
            "usb_modem_target",
            targets,
            ids=[t[0] for t in targets],
            indirect=True,
        )
        return

    if {"wifi_adapter_target"}.issubset(metafunc.fixturenames):
        targets = collect_wifi_adapter_targets(config)
        metafunc.parametrize(
            "wifi_adapter_target",
            targets,
            ids=[t[0] for t in targets],
            indirect=True,
        )
        return
