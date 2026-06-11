from utils.config_loader import load_config
from utils.param_collectors import (
    collect_ping_params,
    collect_iperf_pairs,
    collect_usb_modem_targets,
)

pytest_plugins = [
    "fixtures.config",
    "fixtures.jump",
    "fixtures.ssh",
    "fixtures.interfaces",
    "fixtures.iperf",
    "fixtures.nvme",
    "fixtures.load",
    "fixtures.lte",
    "fixtures.firmware"
]


def pytest_generate_tests(metafunc):
    config = load_config()

    if {"target_name", "host"}.issubset(metafunc.fixturenames):
        metafunc.parametrize("target_name,host", collect_ping_params(config))
        return

    if {"server_name", "client_name"}.issubset(metafunc.fixturenames):
        pairs = collect_iperf_pairs(config)
        metafunc.parametrize(
            "server_name,client_name",
            pairs,
            ids=[f"{s}->{c}" for s, c in pairs],
        )
        return

    if "usb_modem_target" in metafunc.fixturenames:
        targets = collect_usb_modem_targets(config)
        metafunc.parametrize(
            "usb_modem_target",
            targets,
            ids=[t[0] for t in targets],
        )
        return