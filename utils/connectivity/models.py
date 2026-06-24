from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ConnectivityTarget:
    name: str
    host: str
    config: dict[str, Any]
    expected_lte_modems: int | None = None
    expected_wifi_adapters: int | None = None
    expected_wifi_txpower_dbm: Any = None
    expected_hsm_available: bool | None = None
