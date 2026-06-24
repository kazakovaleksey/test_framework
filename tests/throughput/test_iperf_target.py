'''
test_iperf_between_hosts	Пропускная способность между двумя хостами (матрица: TCP/UDP × прямой/обратный) через iperf3 (Получен результат пропускной способности)
'''
import allure

from utils.iperf.iperf_runner import run_all
from utils.iperf.iperf_checks import annotate, assert_all_passed
from utils.iperf.diagnostics import (
    add_rgmii_delaylines_to_results,
    attach_rgmii_delaylines,
    collect_rgmii_delaylines,
)
from utils.iperf.iperf_report import attach_pair
from utils.logger import logger
from utils.error_handling.host_errors import assert_host_reachable


@allure.feature("Iperf throughput")
@allure.story("Iperf3 Tests")
@allure.title("Пропускная способность: {server_name} <-> {client_name}")
def test_iperf_between_hosts(jump, server_name, client_name,
                             iperf_hosts, iperf_version_report,
                             iperf_server, iperf_server_factory, iperf_summary):
    """
    Запускает матрицу iperf3-тестов (TCP/UDP x прямой/обратный)
    между двумя хостами через jump.
    """
    server_cfg, client_cfg = iperf_hosts
    server_ip = iperf_server["host"]
    client_ip = client_cfg["host"]
    client_user = client_cfg.get("user", "root")

    logger.info("=" * 60)
    logger.info(f"Сервер: {server_name} ({server_ip})")
    logger.info(f"Клиент: {client_name} ({client_user}@{client_ip})")
    logger.info("=" * 60)

    # Precheck: доступность обоих хостов через SSH
    with allure.step("Precheck: доступность хостов"):
        assert_host_reachable(jump, server_ip, timeout=10, target_ssh=jump, target_name=server_name)
        assert_host_reachable(jump, client_ip, timeout=10, target_ssh=jump, target_name=client_name)

    with allure.step("Выполнение матрицы тестов TCP/UDP"):
        iperf_version_report(server_name, iperf_server)
        iperf_version_report(client_name, client_cfg)

        server_handle = iperf_server_factory(iperf_server)
        server_handle.require_started()

        rgmii_delaylines = collect_rgmii_delaylines(
            jump,
            {
                server_name: server_cfg,
                client_name: client_cfg,
            },
        )
        attach_rgmii_delaylines(rgmii_delaylines)

        results = run_all(
            jump,
            server_ip=server_ip,
            server_name=server_name,
            client_name=client_name,
            client_ip=client_ip,
            client_user=client_user,
            client_on_remote=True,
        )

    annotate(results)
    add_rgmii_delaylines_to_results(results, rgmii_delaylines)
    attach_pair(results, server_name, client_name)
    iperf_summary[f"{server_name} -> {client_name}"] = results

    assert_all_passed(results)
    logger.info(f"Тест {server_name} -> {client_name} завершен")
