from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from utils.connectivity.command import CommandResult, run_target_command


PHY_RE = re.compile(r"^phy#(?P<index>\d+)\s*$")
INTERFACE_RE = re.compile(r"^\s*Interface\s+(?P<name>\S+)\s*$")
TYPE_RE = re.compile(r"^\s*type\s+(?P<type>\S+)\s*$")
TXPOWER_RE = re.compile(r"^\s*txpower\s+(?P<txpower>-?\d+(?:\.\d+)?)\s+dBm\s*$")
TXPOWER_TOLERANCE_DBM = 0.01


@dataclass(frozen=True)
class WifiInterface:
    name: str
    type: str | None = None
    txpower_dbm: float | None = None


@dataclass(frozen=True)
class WifiStatus:
    phys: list[str]
    interfaces: list[WifiInterface]
    iw_result: CommandResult
    lspci_result: CommandResult | None = None

    @property
    def managed(self) -> list[str]:
        return [item.name for item in self.interfaces if item.type == "managed"]

    @property
    def monitor(self) -> list[str]:
        return [item.name for item in self.interfaces if item.type == "monitor"]

    @property
    def txpower(self) -> dict[str, float | None]:
        return {item.name: item.txpower_dbm for item in self.interfaces}

    @property
    def network_controllers(self) -> list[str]:
        if self.lspci_result is None:
            return []
        return network_controller_lines(self.lspci_result.raw)


def get_wifi_status(jump, host: str) -> WifiStatus:
    iw_result = run_target_command(jump, host, "iw dev 2>&1", timeout=20)
    phys, interfaces = parse_iw_dev(iw_result.raw)
    lspci_result = run_target_command(jump, host, "lspci 2>&1", timeout=20)
    return WifiStatus(
        phys=phys,
        interfaces=interfaces,
        iw_result=iw_result,
        lspci_result=lspci_result,
    )


def parse_iw_dev(output: str) -> tuple[list[str], list[WifiInterface]]:
    phys: list[str] = []
    interfaces: list[WifiInterface] = []
    current: dict[str, Any] | None = None

    for line in output.splitlines():
        phy_match = PHY_RE.match(line)
        if phy_match:
            phys.append(phy_match.group("index"))
            current = None
            continue

        iface_match = INTERFACE_RE.match(line)
        if iface_match:
            current = {
                "name": iface_match.group("name"),
                "type": None,
                "txpower_dbm": None,
            }
            interfaces.append(WifiInterface(**current))
            continue

        type_match = TYPE_RE.match(line)
        if type_match and current is not None:
            current["type"] = type_match.group("type")
            interfaces[-1] = WifiInterface(**current)
            continue

        txpower_match = TXPOWER_RE.match(line)
        if txpower_match and current is not None:
            current["txpower_dbm"] = float(txpower_match.group("txpower"))
            interfaces[-1] = WifiInterface(**current)

    return phys, interfaces


def network_controller_lines(lspci_output: str) -> list[str]:
    return [
        line
        for line in lspci_output.splitlines()
        if "network controller" in line.lower() or "wireless" in line.lower()
    ]


def validate_wifi_adapters(
    *,
    target_name: str,
    status: WifiStatus,
    expected_count: int,
    expected_txpower: Any = None,
) -> list[str]:
    errors: list[str] = []

    if status.iw_result.exit_code != 0:
        errors.append(
            f"[{target_name}] iw dev failed with exit={status.iw_result.exit_code}\n"
            f"{status.iw_result.format()}"
        )
        return errors

    if len(status.phys) != expected_count:
        errors.append(
            f"[{target_name}] Wi-Fi adapter count mismatch: "
            f"expected={expected_count}, actual={len(status.phys)}\n"
            f"phys={status.phys}\n"
            f"managed_interfaces={status.managed}\n"
            f"monitor_interfaces={status.monitor}\n"
            f"lspci_network_controllers={status.network_controllers}"
        )

    errors.extend(txpower_errors(expected_txpower, status.interfaces))
    return errors


def txpower_errors(expected, interfaces: list[WifiInterface]) -> list[str]:
    if expected is None:
        return []

    errors: list[str] = []
    txpower_by_name = {item.name: item.txpower_dbm for item in interfaces}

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
    managed = [item for item in interfaces if item.type == "managed"]
    if not managed:
        errors.append("no managed Wi-Fi interfaces found for txpower check")
        return errors

    for item in managed:
        actual = item.txpower_dbm
        if actual is None:
            errors.append(f"{item.name}: txpower is missing")
            continue
        if abs(actual - expected_value) > TXPOWER_TOLERANCE_DBM:
            errors.append(f"{item.name}: expected {expected_value:.2f} dBm, actual {actual:.2f} dBm")

    return errors


def build_wifi_summary(status: WifiStatus, expected_count: int, expected_txpower) -> str:
    return "\n".join(
        [
            f"expected_wifi_adapter: {expected_count}",
            f"phy_count: {len(status.phys)}",
            f"phys: {status.phys}",
            f"managed_interfaces: {status.managed}",
            f"monitor_interfaces: {status.monitor}",
            f"txpower_dbm: {status.txpower}",
            f"expected_wifi_txpower_dbm: {expected_txpower}",
            f"lspci_network_controllers: {status.network_controllers}",
        ]
    )
