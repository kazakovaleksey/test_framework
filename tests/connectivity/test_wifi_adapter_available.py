import allure

from utils.connectivity.command import attach_command_result
from utils.connectivity.models import ConnectivityTarget
from utils.connectivity.wifi_adapter import (
    build_wifi_summary,
    get_wifi_status,
    validate_wifi_adapters,
)
from utils.error_handling.host_errors import assert_host_reachable
from utils.logger import logger


@allure.feature("Connectivity")
@allure.story("Wi-Fi adapters")
@allure.title("Wi-Fi adapters: {wifi_adapter_target_name}")
def test_wifi_adapters_available(
    jump,
    wifi_adapter_target: ConnectivityTarget,
    wifi_adapter_target_name: str,
):
    target = wifi_adapter_target
    expected_count = target.expected_wifi_adapters
    if expected_count is None:
        raise AssertionError(f"[{target.name}] expected Wi-Fi adapter count is not configured")

    logger.info(
        "[%s] host=%s expected_wifi_adapters=%s expected_txpower=%s",
        target.name,
        target.host,
        expected_count,
        target.expected_wifi_txpower_dbm,
    )

    with allure.step("Precheck: target host reachable"):
        assert_host_reachable(jump, target.host, timeout=10, target_ssh=jump, target_name=target.name)

    with allure.step("Collect Wi-Fi diagnostics"):
        status = get_wifi_status(jump, target.host)
        attach_command_result(status.iw_result, "iw dev output")
        if status.lspci_result is not None:
            attach_command_result(status.lspci_result, "lspci output")
            if status.lspci_result.exit_code != 0:
                logger.warning(
                    "[%s] lspci failed with exit=%s: %s",
                    target.name,
                    status.lspci_result.exit_code,
                    status.lspci_result.raw.strip(),
                )
        allure.attach(
            "\n".join(status.network_controllers) or "(no network controller lines found)",
            name="lspci network controllers",
            attachment_type=allure.attachment_type.TEXT,
        )

    with allure.step("Validate Wi-Fi adapter count and txpower"):
        errors = validate_wifi_adapters(
            target_name=target.name,
            status=status,
            expected_count=expected_count,
            expected_txpower=target.expected_wifi_txpower_dbm,
        )
        assert not errors, "\n".join(errors)

    summary = build_wifi_summary(
        status,
        expected_count=expected_count,
        expected_txpower=target.expected_wifi_txpower_dbm,
    )
    allure.attach(
        summary,
        name="Wi-Fi adapter summary",
        attachment_type=allure.attachment_type.TEXT,
    )
    logger.info(
        "[%s] Wi-Fi adapters OK: phys=%s managed=%s monitor=%s txpower=%s",
        target.name,
        status.phys,
        status.managed,
        status.monitor,
        status.txpower,
    )
