from dataclasses import dataclass
from typing import Optional


@dataclass
class Interface:
    """Сетевой интерфейс на удалённом таргете."""

    name: str
    ifname: str
    target: str
    mtu: int = 1500
    ip: Optional[str] = None
    mask: Optional[int] = None  # длина префикса CIDR, напр. 24 для /24

    @property
    def cidr(self) -> Optional[str]:
        if self.ip is None or self.mask is None:
            return None
        return f"{self.ip}/{self.mask}"
