import allure
import pytest

from utils.firmware import run_update_util, wait_for_host_down, wait_for_host_up
from utils.firmware.firmware_checks import check_update_util
from utils.firmware.firmware_config import get_mode_expected_version, get_mode_img_zip
from utils.firmware.firmware_report import attach_host_down, attach_host_up, attach_update_util_output
from utils.firmware.scenarios import (
    collect_uname,
    extract_firmware_image,
    precheck_firmware_target,
    validate_firmware_zip,
    verify_firmware_version,
)
from utils.firmware.upgrade_tool import scp_to_target
from utils.logger import logger
from utils.test_steps import assert_no_errors


@allure.feature("Firmware")
@allure.story("OTA update")
@allure.title("OTA firmware update: {firmware_target_name}")
def test_ota_firmware_update(
    jump,
    firmware_target_name,
    firmware_cfg,
    firmware_host,
    firmware_tmp_dir,
    jump_sudo_password,
):
    img_zip = get_mode_img_zip(firmware_cfg, "OTA")
    if not img_zip:
        pytest.skip(f"[{firmware_target_name}] OTA firmware ZIP is not configured")
    img_name = firmware_cfg["img_name"]
    expected_version = get_mode_expected_version(firmware_cfg, "OTA")
    reboot_down_wait_sec = firmware_cfg.get("reboot_down_wait_sec", 60)
    reboot_wait_sec = firmware_cfg.get("reboot_wait_sec", 300)
    sudo_password = jump_sudo_password

    allure.dynamic.parameter("update_mode", "OTA")
    allure.dynamic.parameter("img_zip", img_zip)
    allure.dynamic.parameter("expected_version_OTA", expected_version or "")

    precheck_firmware_target(jump, firmware_host, firmware_target_name)
    validate_firmware_zip(target_name=firmware_target_name, img_zip=img_zip, img_name=img_name)

    uname_before = collect_uname(jump, firmware_host, label="uname before")
    img_path = extract_firmware_image(
        jump=jump,
        target_name=firmware_target_name,
        img_zip=img_zip,
        img_name=img_name,
        firmware_tmp_dir=firmware_tmp_dir,
    )

    with allure.step("Copy firmware image to /userdata/update.img"):
        scp_result = scp_to_target(
            jump=jump,
            source_path=img_path,
            host=firmware_host,
            remote_path="/userdata/update.img",
        )
        assert scp_result["success"], f"scp failed: {scp_result['output']}"

    with allure.step("Run update_util update on target"):
        update_result = run_update_util(
            jump=jump,
            host=firmware_host,
            sudo_password=sudo_password,
        )
        attach_update_util_output(update_result, "update_util output")
        assert_no_errors(check_update_util(update_result), "update_util")

    with allure.step(f"Wait for target down after OTA update start ({reboot_down_wait_sec}s)"):
        down_result = wait_for_host_down(
            jump,
            firmware_host,
            timeout_sec=reboot_down_wait_sec,
            poll_interval=2.0,
        )
        attach_host_down(down_result)
        assert down_result.down, (
            f"target did not lose SSH connection after update_util start: {down_result.error}"
        )

    with allure.step(f"Wait for target up after OTA update ({reboot_wait_sec}s)"):
        up_result = wait_for_host_up(jump, firmware_host, timeout_sec=reboot_wait_sec)
        attach_host_up(up_result)
        assert up_result.up, f"target did not come back: {up_result.error}"

    uname_after = collect_uname(jump, firmware_host, label="uname after")
    verify_firmware_version(
        target_name=firmware_target_name,
        uname_before=uname_before,
        uname_after=uname_after,
        expected_version=expected_version,
    )

    logger.info("[%s] OTA firmware update OK: %s", firmware_target_name, uname_after.kernel_version)
