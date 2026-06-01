# fixtures/nvme.py
import pytest
from utils.config_loader import load_config
from utils.targets import ssh_targets

def _is_nvme_host(name: str) -> bool:
    """Проверяет, что имя хоста содержит 'nvme'."""
    return "nvme" in name.lower()

# Собираем только NVMe-таргеты из YAML
NVME_TARGETS = [
    (name, cfg["host"])
    for name, cfg in ssh_targets(load_config()).items()
    if _is_nvme_host(name) and cfg.get("host")
]

@pytest.fixture(params=NVME_TARGETS, ids=lambda x: x[0])
def nvme_target(request):
    """Возвращает кортеж (target_name, host) только для NVMe-хостов."""
    return request.param

@pytest.fixture
def nvme_target_name(nvme_target):
    """Имя NVMe-таргета (например, 'nvme1')."""
    return nvme_target[0]

@pytest.fixture
def nvme_host(nvme_target):
    """IP NVMe-таргета (например, '192.168.1.22')."""
    return nvme_target[1]