from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class CommandResult:
    host: str
    command: str
    exit_code: int
    stdout: str
    stderr: str

    @property
    def raw(self) -> str:
        return (self.stdout or "") + (self.stderr or "")

    def format(self) -> str:
        return (
            f"host: {self.host}\n"
            f"command: {self.command}\n"
            f"exit code: {self.exit_code}\n\n"
            f"stdout:\n{self.stdout or ''}\n\n"
            f"stderr:\n{self.stderr or ''}"
        )


@dataclass(frozen=True)
class CommandMarkerCheck:
    command: str
    success_marker: str
    timeout: int = 20
    connect_timeout: int = 5
    attachment_name: str = "command output"
    step_name: str | None = None


@dataclass(frozen=True)
class Interface:
    """Network interface configured for a target host."""

    name: str
    ifname: str
    target: str
    mtu: int = 1500
    ip: str | None = None
    mask: int | None = None

    @property
    def cidr(self) -> str | None:
        if self.ip is None or self.mask is None:
            return None
        return f"{self.ip}/{self.mask}"


@dataclass(frozen=True)
class ConnectivityTarget:
    name: str
    host: str
    config: dict[str, Any]
    checks: dict[str, Any]

    def check(self, section: str) -> dict[str, Any]:
        section_cfg = self.checks.get(section, {})
        return section_cfg if isinstance(section_cfg, dict) else {}


@dataclass(frozen=True)
class LteModemInfo:
    index: str
    fields: dict[str, str]
    raw: CommandResult

    @property
    def equipment_id(self) -> str | None:
        normalized = {
            key.replace("|", "").strip().lower(): value
            for key, value in self.fields.items()
        }
        for key in ("equipment identifier", "imei", "equipment id", "meid"):
            value = normalized.get(key)
            if value and value not in ("--", "unknown", ""):
                return value
        return None


@dataclass(frozen=True)
class PingTarget:
    jump_iface_name: str
    jump_ifname: str
    target_name: str
    host: str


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
        return [
            line
            for line in self.lspci_result.raw.splitlines()
            if "network controller" in line.lower() or "wireless" in line.lower()
        ]
