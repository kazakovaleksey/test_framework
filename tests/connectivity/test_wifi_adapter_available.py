import re

import allure
import pytest

from utils.error_handling.host_errors import assert_host_reachable
from utils.logger import logger
from utils.ssh_command import ssh_command


PHY_RE = re.compile(r"^phy#(?P<index>\d+)\s*$")
INTERFACE_RE = re.compile(r"^\s*Interface\s+(?P<name>\S+)\s*$")
TYPE_RE = re.compile(r"^\s*type\s+(?P<type>\S+)\s*$")
TXPOWER_RE = re.compile(r"^\s*txpower\s+(?P<txpower>-?\d+(?:\.\d+)?)\s+dBm\s*$")
TXPOWER_TOLERANCE_DBM = 0.01


def _run_target_cmd(jump, host: str, command: str, timeout: int = 20) -> tuple[int, str, str]:
    return jump.run(
        ssh_command(user="root", host=host, remote_command=command, connect_timeout=5),
        timeout=timeout,
    )


def _parse_iw_dev(output: str) -> tuple[list[str], list[dict]]:
    phys: list[str] = []
    interfaces: list[dict] = []
    current_iface: dict | None = None

    for line in output.splitlines():
        phy_match = PHY_RE.match(line)
        if phy_match:
            phys.append(phy_match.group("index"))
            current_iface = None
            continue

        iface_match = INTERFACE_RE.match(line)
        if iface_match:
            current_iface = {
                "name": iface_match.group("name"),
                "type": None,
                "txpower_dbm": None,
            }
            interfaces.append(current_iface)
            continue

        type_match = TYPE_RE.match(line)
        if type_match and current_iface is not None:
            current_iface["type"] = type_match.group("type")
            continue

        txpower_match = TXPOWER_RE.match(line)
        if txpower_match and current_iface is not None:
            current_iface["txpower_dbm"] = float(txpower_match.group("txpower"))

    return phys, interfaces


def _network_controller_lines(lspci_output: str) -> list[str]:
    return [
        line
        for line in lspci_output.splitlines()
        if "network controller" in line.lower() or "wireless" in line.lower()
    ]


def _txpower_errors(expected, interfaces: list[dict]) -> list[str]:
    if expected is None:
        return []

    errors: list[str] = []
    txpower_by_name = {
        item["name"]: item.get("txpower_dbm")
        for item in interfaces
    }

    if isinstance(expected, dict):
        for ifname, expected_value in expected.items():
            actual = txpower_by_name.get(ifname)
            if actual is None:
                errors.append(f"{ifname}: txpower is missing")
                continue
            if abs(actual - float(expected_value)) > TXPOWER_TOLERANCE_DBM:
                errors.append(f"{ifname}: expected {float(expected_value):.2f} dBm, actual {actual:.2f} dBm")
        return errors

    expected_value = float(expected)
    managed = [item for item in interfaces if item.get("type") == "managed"]
    if not managed:
        errors.append("no managed Wi-Fi interfaces found for txpower check")
        return errors

    for item in managed:
        actual = item.get("txpower_dbm")
        if actual is None:
            errors.append(f"{item['name']}: txpower is missing")
            continue
        if abs(actual - expected_value) > TXPOWER_TOLERANCE_DBM:
            errors.append(f"{item['name']}: expected {expected_value:.2f} dBm, actual {actual:.2f} dBm")

    return errors


@allure.feature("Connectivity")
@allure.story("Wi-Fi adapters")
@allure.title("Wi-Fi adapters: {wifi_adapter_target_name}")
def test_wifi_adapters_available(jump, wifi_adapter_target):
    target_name, host, expected_wifi_adapter, target_cfg = wifi_adapter_target
    expected_txpower = target_cfg.get("expected_wifi_txpower_dbm")

    logger.info(
        "[%s] host=%s expected_wifi_adapter=%s",
        target_name,
        host,
        expected_wifi_adapter,
    )

    with allure.step("Precheck: target host reachable"):
        assert_host_reachable(jump, host, timeout=10, target_ssh=jump, target_name=target_name)

    with allure.step("iw dev: list Wi-Fi PHYs and interfaces"):
        iw_code, iw_out, iw_err = _run_target_cmd(jump, host, "iw dev 2>&1")
        iw_raw = iw_out + iw_err
        allure.attach(
            iw_raw,
            name="iw dev output",
            attachment_type=allure.attachment_type.TEXT,
        )

        if iw_code != 0:
            pytest.fail(
                f"[{target_name}] iw dev failed with exit={iw_code}\n"
                f"output:\n{iw_raw}"
            )

        phys, interfaces = _parse_iw_dev(iw_raw)
        managed = [item["name"] for item in interfaces if item.get("type") == "managed"]
        monitor = [item["name"] for item in interfaces if item.get("type") == "monitor"]
        txpower = {
            item["name"]: item.get("txpower_dbm")
            for item in interfaces
        }

        logger.info(
            "[%s] iw dev: phys=%s managed=%s monitor=%s txpower=%s",
            target_name,
            phys,
            managed,
            monitor,
            txpower,
        )
        allure.attach(
            "\n".join(
                [
                    f"expected_wifi_adapter: {expected_wifi_adapter}",
                    f"phy_count: {len(phys)}",
                    f"phys: {phys}",
                    f"managed_interfaces: {managed}",
                    f"monitor_interfaces: {monitor}",
                    f"txpower_dbm: {txpower}",
                    f"expected_wifi_txpower_dbm: {expected_txpower}",
                ]
            ),
            name="Wi-Fi adapter summary",
            attachment_type=allure.attachment_type.TEXT,
        )

    with allure.step("lspci: Wi-Fi adapter diagnostics"):
        pci_code, pci_out, pci_err = _run_target_cmd(jump, host, "lspci 2>&1")
        pci_raw = pci_out + pci_err
        pci_network_lines = _network_controller_lines(pci_raw)
        allure.attach(
            pci_raw,
            name="lspci output",
            attachment_type=allure.attachment_type.TEXT,
        )
        allure.attach(
            "\n".join(pci_network_lines) or "(no network controller lines found)",
            name="lspci network controllers",
            attachment_type=allure.attachment_type.TEXT,
        )
        if pci_code != 0:
            logger.warning("[%s] lspci failed with exit=%s: %s", target_name, pci_code, pci_raw.strip())

    assert len(phys) == expected_wifi_adapter, (
        f"[{target_name}] Wi-Fi adapter count mismatch: "
        f"expected={expected_wifi_adapter}, actual={len(phys)}\n"
        f"phys={phys}\n"
        f"managed_interfaces={managed}\n"
        f"monitor_interfaces={monitor}\n"
        f"lspci_network_controllers={pci_network_lines}"
    )

    txpower_errors = _txpower_errors(expected_txpower, interfaces)
    assert not txpower_errors, (
        f"[{target_name}] Wi-Fi txpower mismatch:\n"
        + "\n".join(txpower_errors)
        + f"\ninterfaces={interfaces}"
    )
