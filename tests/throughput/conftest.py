from utils.config_loader import load_config
from utils.test_params import collect_ping_params, collect_iperf_pairs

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