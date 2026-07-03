import pytest


NVME_SUMMARY_KEY = pytest.StashKey[dict]()
NVME_FIO_SUMMARY_KEY = pytest.StashKey[dict]()
NVME_MULTIFLOW_SUMMARY_KEY = pytest.StashKey[dict]()


def _get_nvme_summary(session) -> dict:
    if NVME_SUMMARY_KEY not in session.stash:
        session.stash[NVME_SUMMARY_KEY] = {}
    return session.stash[NVME_SUMMARY_KEY]


@pytest.fixture()
def nvme_summary(request) -> dict:
    return _get_nvme_summary(request.session)


def _get_nvme_fio_summary(session) -> dict:
    if NVME_FIO_SUMMARY_KEY not in session.stash:
        session.stash[NVME_FIO_SUMMARY_KEY] = {}
    return session.stash[NVME_FIO_SUMMARY_KEY]


@pytest.fixture()
def nvme_fio_summary(request) -> dict:
    return _get_nvme_fio_summary(request.session)


def _get_nvme_multiflow_summary(session) -> dict:
    if NVME_MULTIFLOW_SUMMARY_KEY not in session.stash:
        session.stash[NVME_MULTIFLOW_SUMMARY_KEY] = {}
    return session.stash[NVME_MULTIFLOW_SUMMARY_KEY]


@pytest.fixture()
def nvme_multiflow_summary(request) -> dict:
    return _get_nvme_multiflow_summary(request.session)


def _is_nvme_host(name: str, cfg: dict | None = None) -> bool:
    return bool(cfg and cfg.get("nvme_mount"))


@pytest.fixture
def nvme_target(request):
    return request.param


@pytest.fixture
def nvme_target_name(nvme_target):
    return nvme_target[0]


@pytest.fixture
def nvme_host(nvme_target):
    return nvme_target[1]


@pytest.fixture
def nvme_mount(nvme_target):
    return nvme_target[2]
