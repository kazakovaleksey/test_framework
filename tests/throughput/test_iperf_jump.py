import allure

from utils.iperf_runner import run_all
from utils.iperf_checks import annotate, assert_all_passed
from utils.iperf_report import attach_pair
from utils.logger import logger
from utils.iperf_state import iperf_summary



@allure.feature("Iperf throughput")
@allure.story("Iperf3: jump -> таргет")
@allure.title("Пропускная способность: {server_name} <-> {client_name}")
def test_iperf_jump_to_target(jump, target_name, host, iperf_server_target):
    """Проверяет пропускную способность между jump-хостом и таргетом."""

    logger.info(f"[{target_name}] iperf3 {jump.endpoint} <-> {host}")

    results = run_all(
        jump,
        server_ip=host,
        client_ip=jump.endpoint,
        client_user="root",
        client_on_remote=False
    )
    iperf_summary[f"jump -> {target_name}"] = results

    annotate(results)
    attach_pair(results, server_name="jump", client_name=target_name)
    iperf_summary[f"jump -> {target_name}"] = results

    assert_all_passed(results)
    logger.info(f"[{target_name}] Тест завершен")