import pytest
from utils.targets import ssh_targets
from utils.config_loader import load_config

NVME_SUMMARY_KEY = pytest.StashKey[dict]()

def _get_nvme_summary(session) -> dict:
    if NVME_SUMMARY_KEY not in session.stash:
        session.stash[NVME_SUMMARY_KEY] = {}
    return session.stash[NVME_SUMMARY_KEY]


@pytest.fixture()
def nvme_summary(request) -> dict:
    """Сводный словарь результатов NVMe для текущей сессии."""
    return _get_nvme_summary(request.session)


def _is_nvme_host(name: str) -> bool:
    return "nvme" in name.lower()

NVME_TARGETS = [
    (name, cfg["host"])
    for name, cfg in ssh_targets(load_config()).items()
    if _is_nvme_host(name) and cfg.get("host")
]

@pytest.fixture(params=NVME_TARGETS, ids=lambda x: x[0])
def nvme_target(request):
    return request.param

@pytest.fixture
def nvme_target_name(nvme_target):
    return nvme_target[0]

@pytest.fixture
def nvme_host(nvme_target):
    return nvme_target[1]