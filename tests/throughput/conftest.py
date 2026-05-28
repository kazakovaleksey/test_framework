# tests/throughput/conftest.py
import pytest
from utils.config_loader import (
    load_config,
    collect_ping_params,
    collect_iperf_pairs,
)


def pytest_generate_tests(metafunc):
    config = load_config()

    if {"target_name", "host"}.issubset(metafunc.fixturenames):
        metafunc.parametrize("target_name,host", collect_ping_params(config))
        return

    if {"server_name", "client_name"}.issubset(metafunc.fixturenames):
        pairs = collect_iperf_pairs(config)
        valid = [p for p in pairs if isinstance(p, (list, tuple)) and len(p) >= 4]
        metafunc.parametrize(
            "server_name,client_name",
            [(p[0], p[2]) for p in valid],
            ids=[f"{p[0]}->{p[2]}" for p in valid],
        )
        return