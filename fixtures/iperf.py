# fixtures/iperf.py
import pytest

from utils.config_loader import load_config, ssh_targets
from utils.iperf.iperf_runner import start_iperf_server, stop_iperf_server
from utils.logger import logger


IPERF_SUMMARY_KEY = pytest.StashKey[dict]()

def _get_summary(session) -> dict:
    if IPERF_SUMMARY_KEY not in session.stash:
        session.stash[IPERF_SUMMARY_KEY] = {}
    return session.stash[IPERF_SUMMARY_KEY]


@pytest.fixture()
def summary_fixture(request):
    """Возвращает словарь сводки из session stash."""
    return _get_summary(request.session)
    return request.session.stash[IPERF_SUMMARY_KEY]
# ==================== Jump -> Target ====================




@pytest.fixture()
def iperf_server_target(jump, target_name, host):
    """
    Запускает iperf3-сервер на target (для теста jump -> target).
    Зависит от target_name, host.
    """
    config      = load_config()
    all_targets = ssh_targets(config)

    if target_name not in all_targets:
        pytest.skip(f"Конфигурация для таргета '{target_name}' не найдена")

    target_cfg = all_targets[target_name]
    server_ip   = target_cfg["host"]
    server_user = target_cfg.get("user", "root")

    pid_file = f"/tmp/iperf3_{server_ip.replace('.', '_')}.pid"
    log_file = f"/tmp/iperf3_{server_ip.replace('.', '_')}.log"

    logger.info(f"Запуск iperf сервера на {server_user}@{server_ip}")

    try:
        start_iperf_server(jump, server_ip, server_user, pid_file, log_file)
    except RuntimeError as exc:
        pytest.fail(str(exc))

    try:
        yield server_ip
    finally:
        logger.info(f"Остановка iperf сервера на {server_ip}")
        try:
            stop_iperf_server(jump, server_ip, server_user, pid_file)
        except Exception as exc:
            logger.warning(f"Ошибка при остановке сервера {server_ip}: {exc}")


# ==================== Target -> Target ====================

@pytest.fixture()
def iperf_hosts(server_name, client_name):
    """
    Валидирует конфиг пары хостов из host.yaml.
    Возвращает (server_cfg, client_cfg).
    Пропускает тест если хост не найден или IP не указан.
    """
    config      = load_config()
    all_targets = ssh_targets(config)

    if server_name not in all_targets:
        pytest.skip(f"Конфигурация для сервера '{server_name}' не найдена")
    if client_name not in all_targets:
        pytest.skip(f"Конфигурация для клиента '{client_name}' не найдена")

    server_cfg = all_targets[server_name]
    client_cfg = all_targets[client_name]

    if not server_cfg.get("host"):
        pytest.skip(f"IP не указан для {server_name}")
    if not client_cfg.get("host"):
        pytest.skip(f"IP не указан для {client_name}")

    return server_cfg, client_cfg


@pytest.fixture()
def iperf_server(jump, iperf_hosts):
    """
    Запускает iperf3-сервер на серверном хосте пары через jump.
    Останавливает сервер после теста в блоке finally.
    Зависит от iperf_hosts, поэтому параметры не нужно передавать явно.
    Yields:
        server_ip (str) — IP-адрес запущенного сервера.
    """
    server_cfg, _ = iperf_hosts
    server_ip   = server_cfg["host"]
    server_user = server_cfg.get("user", "root")

    pid_file = f"/tmp/iperf3_{server_ip.replace('.', '_')}.pid"
    log_file = f"/tmp/iperf3_{server_ip.replace('.', '_')}.log"

    logger.info(f"Запуск iperf сервера на {server_user}@{server_ip}")

    try:
        start_iperf_server(jump, server_ip, server_user, pid_file, log_file)
    except RuntimeError as exc:
        pytest.fail(str(exc))

    try:
        yield server_ip
    finally:
        logger.info(f"Остановка iperf сервера на {server_ip}")
        try:
            stop_iperf_server(jump, server_ip, server_user, pid_file)
        except Exception as exc:
            logger.warning(f"Ошибка при остановке сервера {server_ip}: {exc}")