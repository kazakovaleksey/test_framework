import allure
import pytest

from utils.iperf.iperf_runner import run_all
from utils.iperf.iperf_checks import annotate, assert_all_passed
from utils.iperf.iperf_report import attach_pair
from utils.logger import logger
from utils.iperf.iperf_state import iperf_summary


def _check_connectivity(jump,
                        server_name, server_ip,
                        client_name, client_ip) -> None:
    """Проверка доступности хостов (ping + SSH)."""
    with allure.step("Проверка доступности хостов (ping)"):
        for name, ip in [(server_name, server_ip), (client_name, client_ip)]:
            code, _, _ = jump.run(f"ping -c 1 -W 2 {ip}")
            assert code == 0, f"Хост {name} ({ip}) недоступен"
            logger.info(f"  {name} доступен")

    with allure.step("Проверка SSH доступа"):
        for name, ip in [(server_name, server_ip), (client_name, client_ip)]:
            code, _, err = jump.run(f"ssh root@{ip} 'echo SSH OK'")
            if code != 0:
                pytest.skip(f"SSH на {name} (root@{ip}) недоступен: {err}")
            logger.info(f"  SSH root@{name} доступен")


@allure.feature("Iperf throughput")
@allure.story("Iperf3 Tests")
@allure.title("Пропускная способность: {server_name} <-> {client_name}")
def test_iperf_between_hosts(jump, server_name, client_name,
                             iperf_hosts, iperf_server):
    """
    Запускает матрицу iperf3-тестов (TCP/UDP x прямой/обратный)
    между двумя хостами через jump.
    """
    server_cfg, client_cfg = iperf_hosts
    server_ip   = iperf_server
    client_ip   = client_cfg["host"]
    client_user = client_cfg.get("user", "root")

    logger.info("=" * 60)
    logger.info(f"Сервер: {server_name} ({server_ip})")
    logger.info(f"Клиент: {client_name} ({client_user}@{client_ip})")
    logger.info("=" * 60)

    _check_connectivity(
        jump,
        server_name, server_ip,
        client_name, client_ip,
    )

    with allure.step("Выполнение матрицы тестов TCP/UDP"):
        results = run_all(
            jump,
            server_ip=server_ip,
            server_name=server_name,
            client_name=client_name,
            client_ip=client_ip,
            client_user=client_user,
            client_on_remote=True
        )

    annotate(results)
    attach_pair(results, server_name, client_name)
    iperf_summary[f"{server_name} -> {client_name}"] = results

    assert_all_passed(results)
    logger.info(f"Тест {server_name} -> {client_name} завершен")