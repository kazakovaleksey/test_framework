# Conftest.py (изменения в pytest_generate_tests)

import pytest

from utils.config_loader import load_config
from utils.logger import logger
from utils.param_collectors import (
    collect_ping_params,
    collect_iperf_pairs,
    collect_usb_modem_targets,
)
from utils.targets import get_all_targets

pytest_plugins = [
    "fixtures.config",
    "fixtures.jump",
    "fixtures.ssh",
    "fixtures.interfaces",
    "fixtures.iperf",
    "fixtures.nvme",
    "fixtures.load",
    "fixtures.lte",
    "fixtures.firmware",
]


def pytest_configure(config):
    config.addinivalue_line("markers", "multi_ping: ping tests using jump interface matrix")
    config.addinivalue_line("markers", "multi_jump: iperf tests using jump interface matrix")


def pytest_generate_tests(metafunc):
    config = load_config()
    logger.info(f"pytest_generate_tests called for {metafunc.function.__name__}")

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