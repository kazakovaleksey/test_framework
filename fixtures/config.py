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


def pytest_addoption(parser):
    parser.addoption(
        "--device-id",
        action="store",
        default="default",
        help="Идентификатор устройства (например: lab-1, office-2)",
    )


def pytest_sessionstart(session):
    """Вызывается ОДИН РАЗ в начале всего тестового запуска."""
    from utils.logger import logger

    device_id = session.config.getoption("--device-id")

    # Логируем один раз
    logger.info(f"[{device_id}]")


def pytest_sessionfinish(session, exitstatus):
    from pathlib import Path
    from fixtures.iperf import _get_summary as _get_iperf_summary
    from fixtures.nvme import _get_nvme_summary
    from utils.iperf.iperf_report import build_summary_html
    from utils.logger import logger

    device_id     = session.config.getoption("--device-id")
    iperf_summary = _get_iperf_summary(session)
    nvme_summary  = _get_nvme_summary(session)

    if not iperf_summary:
        logger.info("iperf_summary пустой, файл не создаётся")
        return

    labelled_summary = {
        f"[{device_id}] {key}": results
        for key, results in iperf_summary.items()
    }

    report_dir = Path(session.config.rootpath) / "report"
    report_dir.mkdir(parents=True, exist_ok=True)

    report_path = report_dir / f"iperf_summary_{device_id}.html"
    report_path.write_text(build_summary_html(labelled_summary), encoding="utf-8")

    logger.info(f"Сводка сохранена: {report_path}")
    logger.info(f"device_id={device_id}, summary_size={len(labelled_summary)}")