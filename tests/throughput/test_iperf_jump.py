'''
test_iperf_jump_to_target	Пропускная способность между jump-хостом и таргетом через iperf3 (Получен результат пропускной способности)
'''
import allure

from utils.iperf.iperf_runner import run_all
from utils.iperf.iperf_checks import annotate, assert_all_passed
from utils.iperf.iperf_report import attach_pair
from utils.logger import logger
from utils.error_handling.host_errors import assert_host_reachable

@allure.feature("Iperf throughput")
@allure.story("Iperf3: jump -> таргет")
@allure.title("Пропускная способность: jump <-> {target_name}")
def test_iperf_jump_to_target(jump, target_name, host,
                              iperf_server_target, iperf_summary):
    """Проверяет пропускную способность между jump-хостом и таргетом."""

    logger.info(f"[{target_name}] iperf3 {jump.endpoint} <-> {host}")

    with allure.step("Precheck: доступность target-хоста"):
        assert_host_reachable(jump, host, timeout=10, target_ssh=jump)

    results = run_all(
        jump,
        server_ip=host,
        server_name=target_name,
        client_name="jump",
        client_ip=jump.endpoint,
        client_user="root",
    )

    annotate(results)
    attach_pair(results, server_name=target_name, client_name="jump")
    iperf_summary[f"jump -> {target_name}"] = results

    assert_all_passed(results)
    logger.info(f"[{target_name}] Тест завершен")