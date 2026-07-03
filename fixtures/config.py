import pytest
from utils.config_loader import load_config
from utils.targets import get_all_targets


@pytest.fixture(scope="session")
def config() -> dict:
    try:
        return load_config()
    except FileNotFoundError as e:
        pytest.fail(str(e))


@pytest.fixture(scope="session")
def jump_config(config):
    """Возвращает конфигурацию jump хоста"""
    return config.get("ssh", {}).get("jump", {})


@pytest.fixture(scope="session")
def targets_config(config):
    """Возвращает все конфигурации таргетов (lte1, lte2, nvme1 и т.д.)"""
    return get_all_targets(config)


@pytest.fixture
def target_names(targets_config):
    """Возвращает список имен таргетов"""
    return list(targets_config.keys())


@pytest.fixture(scope="session")
def device_id(request):
    """Один раз за сессию — device_id из командной строки."""
    return request.config.getoption("--device-id")


@pytest.fixture(scope="session")
def selected_targets(request) -> set[str]:
    from utils.target_filter import get_selected_targets

    return get_selected_targets(request.config)


def pytest_addoption(parser):
    parser.addoption(
        "--device-id",
        action="store",
        default="default",
        help="Идентификатор устройства",
    )
    parser.addoption(
        "--target",
        action="append",
        default=[],
        metavar="NAME[,NAME...]",
        help="Run only tests parametrized for selected target host(s), e.g. --target lte1 or --target lte1,nvme1",
    )

@pytest.fixture(scope="session")
def jumps_config(config):
    ssh = config.get("ssh", {})
    if "jumps" in ssh:
        return ssh["jumps"]
    if "jump" in ssh and ssh["jump"]:
        return {"jump": ssh["jump"]}
    return {}


def pytest_sessionstart(session):
    from utils.logger import logger

    device_id = session.config.getoption("--device-id")

    logger.info(f"[{device_id}]")


def pytest_sessionfinish(session, exitstatus):
    from pathlib import Path
    from fixtures.iperf import _get_summary as _get_iperf_summary
    from fixtures.nvme import _get_nvme_summary, _get_nvme_fio_summary, _get_nvme_multiflow_summary
    from utils.iperf.iperf_report import build_summary_html
    from utils.nvme.nvme_report import (
        build_nvme_summary_html,
        build_nvme_fio_summary_html,
        build_nvme_multiflow_summary_html,
    )
    from utils.logger import logger

    device_id = session.config.getoption("--device-id")
    iperf_summary = _get_iperf_summary(session)
    nvme_summary = _get_nvme_summary(session)
    nvme_fio_summary = _get_nvme_fio_summary(session)
    nvme_multiflow_summary = _get_nvme_multiflow_summary(session)

    report_dir = Path(session.config.rootpath) / "report"
    report_dir.mkdir(parents=True, exist_ok=True)

    # ── iperf ──────────────────────────────────────────────────────────
    if iperf_summary:
        labelled = {
            f"[{device_id}] {k}": v
            for k, v in iperf_summary.items()
        }
        path = report_dir / f"iperf_summary_{device_id}.html"
        path.write_text(build_summary_html(labelled), encoding="utf-8")
        logger.info(f"iperf сводка: {path}")
    else:
        logger.info("iperf_summary пустой, файл не создаётся")

    # ── nvme ───────────────────────────────────────────────────────────
    if nvme_summary:
        path = report_dir / f"nvme_summary_{device_id}.html"
        path.write_text(
            build_nvme_summary_html(nvme_summary, device_id),
            encoding="utf-8",
        )
        logger.info(f"nvme сводка: {path}")
    else:
        logger.info("nvme_summary пустой, файл не создаётся")

    # ── nvme fio ───────────────────────────────────────────────────────
    if nvme_fio_summary:
        path = report_dir / f"nvme_fio_summary_{device_id}.html"
        path.write_text(
            build_nvme_fio_summary_html(nvme_fio_summary, device_id),
            encoding="utf-8",
        )
        logger.info(f"nvme fio сводка: {path}")
    else:
        logger.info("nvme_fio_summary пустой, файл не создаётся")

    # ── nvme multiflow ─────────────────────────────────────────────────
    if nvme_multiflow_summary:
        path = report_dir / f"nvme_multiflow_summary_{device_id}.html"
        path.write_text(
            build_nvme_multiflow_summary_html(nvme_multiflow_summary, device_id),
            encoding="utf-8",
        )
        logger.info(f"nvme multiflow сводка: {path}")
    else:
        logger.info("nvme_multiflow_summary пустой, файл не создаётся")
