import allure
import pytest
from utils.iperf.iperf_runner import run_all
from utils.iperf.iperf_checks import annotate, assert_all_passed
from utils.iperf.iperf_report import attach_pair
from utils.logger import logger
from utils.error_handling.host_errors import assert_host_reachable


@allure.feature("Iperf throughput")
@allure.story("Iperf3: jump -> таргет")
@allure.title("Пропускная способность: {jump_iface_name} <-> {target_name}")
@pytest.mark.multi_jump
def test_iperf_jump_to_target(
    jump,
    jump_iface_name,
    target_name,
    config,
    iperf_server_target,
    iperf_summary,
):
    ssh = config.get("ssh", {})
    jump_cfg = ssh["jump"]
    interfaces = jump_cfg.get("interfaces", [])
    jump_iface = next(i for i in interfaces if i["name"] == jump_iface_name)
    jump_bind_ip = jump_iface["ip"]

    target_host = iperf_server_target.get("host") if isinstance(iperf_server_target, dict) else iperf_server_target

    with allure.step("Precheck: доступность target-хоста"):
        assert_host_reachable(jump, host=target_host, timeout=10, target_ssh=jump)

    results = run_all(
        jump,
        server_ip=target_host,
        server_name=target_name,
        client_name=jump_iface_name,
        client_ip=jump.endpoint,
        client_user=jump_cfg.get("user", "root"),
        client_bind_ip=jump_bind_ip,
    )

    annotate(results)
    attach_pair(results, server_name=target_name, client_name=jump_iface_name)
    iperf_summary[f"{jump_iface_name} -> {target_name}"] = results

    assert_all_passed(results)
    logger.info(f"[{jump_iface_name} -> {target_name}] Тест завершен")