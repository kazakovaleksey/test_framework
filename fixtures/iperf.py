# fixtures/iperf.py

import pytest

from utils.targets import ssh_targets
from utils.iperf.iperf_runner import start_iperf_server, stop_iperf_server
from utils.logger import logger


IPERF_SUMMARY_KEY = pytest.StashKey[dict]()


def _get_summary(session) -> dict:
    if IPERF_SUMMARY_KEY not in session.stash:
        session.stash[IPERF_SUMMARY_KEY] = {}
    return session.stash[IPERF_SUMMARY_KEY]


@pytest.fixture()
def iperf_summary(request) -> dict:
    return _get_summary(request.session)


def _build_paths(host: str) -> tuple[str, str]:
    safe = host.replace(".", "_")
    return f"/tmp/iperf3_{safe}.pid", f"/tmp/iperf3_{safe}.log"


def _get_cfg(config: dict, name: str) -> dict | None:
    cfg = ssh_targets(config).get(name)
    return cfg if cfg and cfg.get("host") else None


# =========================================================
# Factory
# =========================================================

@pytest.fixture()
def iperf_server_factory(jump):
    started = []

    def _start(server_cfg: dict) -> str:
        ip   = server_cfg["host"]
        user = server_cfg.get("user", "root")
        pid_file, log_file = _build_paths(ip)

        logger.info(f"Запуск iperf3 сервера на {user}@{ip}")
        try:
            start_iperf_server(jump, ip, user, pid_file, log_file)
        except RuntimeError as exc:
            pytest.fail(str(exc))

        started.append((ip, user, pid_file))
        return ip

    yield _start

    for ip, user, pid_file in started:
        logger.info(f"Остановка iperf3 сервера на {ip}")
        try:
            stop_iperf_server(jump, ip, user, pid_file)
        except Exception as exc:
            logger.warning(f"Ошибка остановки на {ip}: {exc}")


# =========================================================
# Jump -> Target
# =========================================================

@pytest.fixture()
def iperf_server_target(iperf_server_factory, target_name, config):
    cfg = _get_cfg(config, target_name)
    if cfg is None:
        pytest.skip(f"Конфигурация или IP не найдены для '{target_name}'")
    return iperf_server_factory(cfg)


# =========================================================
# Target -> Target
# =========================================================

@pytest.fixture()
def iperf_hosts(server_name, client_name, config):
    server_cfg = _get_cfg(config, server_name)
    client_cfg = _get_cfg(config, client_name)
    if server_cfg is None:
        pytest.skip(f"Конфигурация или IP не найдены для '{server_name}'")
    if client_cfg is None:
        pytest.skip(f"Конфигурация или IP не найдены для '{client_name}'")
    return server_cfg, client_cfg


@pytest.fixture()
def iperf_server(iperf_server_factory, iperf_hosts):
    server_cfg, _ = iperf_hosts
    return iperf_server_factory(server_cfg)