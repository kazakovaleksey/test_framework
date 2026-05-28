import allure
import pytest

from utils.logger import LOG_FILE


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    if report.when == "call":
        allure.attach.file(
            LOG_FILE,
            name=f"{item.name}_log",
            attachment_type=allure.attachment_type.TEXT,
        )
