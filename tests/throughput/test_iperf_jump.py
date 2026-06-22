import allure
import pytest
from utils.iperf.iperf_runner import run_all
from utils.iperf.iperf_checks import annotate, assert_all_passed, thresholds_for_bandwidth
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
    iperf_version_report,
    iperf_server_target,
    iperf_server_factory,
    iperf_summary,
):
    ssh = config.get("ssh", {})
    jump_cfg = ssh["jump"]
    interfaces = jump_cfg.get("interfaces", [])
    jump_iface = next(i for i in interfaces if i["name"] == jump_iface_name)
    jump_bind_iface = jump_iface["name"]
    try:
        jump_bandwidth_mbps = float(jump_iface.get("bandwidth", 1000))
    except (TypeError, ValueError):
        pytest.fail(f"Invalid bandwidth for jump interface {jump_bind_iface}: {jump_iface.get('bandwidth')!r}")
    thresholds = thresholds_for_bandwidth(jump_bandwidth_mbps)
    logger.info(
        "iperf link profile: iface=%s bandwidth=%s Mbps thresholds=%s",
        jump_bind_iface,
        jump_bandwidth_mbps,
        thresholds,
    )
    allure.attach(
        "\n".join(
            [
                f"interface: {jump_bind_iface}",
                f"bandwidth_mbps: {jump_bandwidth_mbps:g}",
                f"tcp_min_bitrate_mbps: {thresholds['tcp_min_bitrate_mbps']:g}",
                f"udp_min_bitrate_mbps: {thresholds['udp_min_bitrate_mbps']:g}",
                f"udp_max_jitter_ms: {thresholds['udp_max_jitter_ms']}",
                f"udp_max_loss_percent: {thresholds['udp_max_loss_percent']}",
            ]
        ),
        name=f"iperf_link_profile_{jump_bind_iface}",
        attachment_type=allure.attachment_type.TEXT,
    )

    target_host = iperf_server_target["host"]

    with allure.step("Precheck: доступность target-хоста"):
        assert_host_reachable(jump, host=target_host, timeout=10, target_ssh=jump)

    iperf_version_report(target_name, iperf_server_target)

    iperf_server = iperf_server_factory(iperf_server_target)
    iperf_server.require_started()

    results = run_all(
        jump,
        server_ip=target_host,
        server_name=target_name,
        client_name=jump_iface_name,
        client_ip=jump.endpoint,
        client_user=jump_cfg.get("user", "root"),
        client_bind_iface=jump_bind_iface,
        udp_bitrate_mbps=jump_bandwidth_mbps,
    )

    annotate(results, thresholds=thresholds)
    attach_pair(results, server_name=target_name, client_name=jump_iface_name)
    iperf_summary[f"{jump_iface_name} -> {target_name}"] = results

    assert_all_passed(results)
    logger.info(f"[{jump_iface_name} -> {target_name}] Тест завершен")
