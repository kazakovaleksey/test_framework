import allure

from utils.logger import LOG_FILE


def attach_log_to_allure():

    allure.attach.file(
        LOG_FILE,
        name="test_log",
        attachment_type=allure.attachment_type.TEXT
    )