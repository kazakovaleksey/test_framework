import allure
import pytest

from utils.connectivity.command import attach_command_result
from utils.connectivity.lte_modem import (
    build_lte_summary,
    get_modem_info,
    list_modems,
    validate_lte_modems,
)
from utils.connectivity.models import ConnectivityTarget
from utils.logger import logger
from utils.test_steps import assert_no_errors, precheck_target_reachable


@allure.feature("Connectivity")
@allure.story("LTE USB modems")
@allure.title("LTE USB modem (mmcli): {usb_modem_target_name}")
def test_lte_modem_mmcli(
    jump,
    usb_modem_target: ConnectivityTarget,
    usb_modem_target_name: str,
):
    target = usb_modem_target
    expected_count = target.check("lte").get("modems")
    if expected_count is None:
        pytest.skip(f"[{target.name}] expected LTE modem count is not configured")
    expected_count = int(expected_count)

    logger.info(
        "[%s] host=%s expected_lte_modems=%s",
        target.name,
        target.host,
        expected_count,
    )

    precheck_target_reachable(jump, target.host, target.name, target_ssh=jump)

    with allure.step("mmcli -L: list modems"):
        list_result, modem_indices = list_modems(jump, target.host)
        attach_command_result(list_result, "mmcli -L output")
        logger.info(
            "[%s] mmcli -L exit=%s modem_indices=%s",
            target.name,
            list_result.exit_code,
            modem_indices,
        )
        if list_result.exit_code != 0:
            pytest.fail(
                f"[{target.name}] mmcli -L failed with exit={list_result.exit_code}\n"
                f"{list_result.format()}"
            )

    modem_infos = []
    for index in modem_indices:
        with allure.step(f"mmcli -m {index}: modem details"):
            modem = get_modem_info(jump, target.host, index)
            attach_command_result(modem.raw, f"mmcli -m {index}")
            if modem.raw.exit_code != 0:
                pytest.fail(
                    f"[{target.name}] mmcli -m {index} failed with exit={modem.raw.exit_code}\n"
                    f"{modem.raw.format()}"
                )
            modem_infos.append(modem)
            logger.info("[%s] modem %s fields=%s", target.name, index, modem.fields)

    with allure.step("Validate LTE modem count and equipment identifiers"):
        errors = validate_lte_modems(
            target_name=target.name,
            expected_count=expected_count,
            indices=modem_indices,
            modem_infos=modem_infos,
        )
        assert_no_errors(errors)

    summary = build_lte_summary(modem_infos)
    allure.attach(
        summary,
        name="LTE modem summary",
        attachment_type=allure.attachment_type.TEXT,
    )
    logger.info(
        "[%s] LTE USB modem OK: %s/%s modems detected",
        target.name,
        len(modem_indices),
        expected_count,
    )
