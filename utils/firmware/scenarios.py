import json

import allure
import pytest

from utils.firmware import (
    ensure_upgrade_tool,
    extract_firmware,
    get_uname,
)
from utils.firmware.firmware_checks import (
    check_firmware_zip,
    check_version,
)
from utils.firmware.firmware_report import (
    attach_extract_info,
    attach_tool_info,
    attach_uname,
    attach_version_summary,
    attach_zip_info,
)
from utils.test_steps import assert_no_errors, precheck_target_reachable
from utils.usb_serial import resolve_remote_usb_serial_reference


def precheck_firmware_target(jump, host: str, target_name: str) -> None:
    precheck_target_reachable(
        jump,
        host,
        target_name,
        step_name="Precheck: target host reachable",
    )


def ensure_upgrade_tool_available(
    *,
    jump,
    target_name: str,
    upgrade_tool_dir: str,
    sudo_password: str | None,
) -> str:
    with allure.step("Precheck: upgrade_tool on jump host"):
        tool_info = ensure_upgrade_tool(
            jump,
            upgrade_tool_dir,
            sudo_password=sudo_password,
        )
        attach_tool_info(tool_info)
        assert tool_info.available, f"[{target_name}] upgrade_tool is unavailable: {tool_info.error}"
        return tool_info.tool_path


def validate_firmware_zip(*, target_name: str, img_zip: str, img_name: str):
    with allure.step("Precheck: firmware ZIP validation"):
        zip_info = check_firmware_zip(img_zip, img_name)
        attach_zip_info(zip_info)
        assert zip_info.valid, f"[{target_name}] ZIP is invalid: {zip_info.error}"
        return zip_info


def collect_uname(jump, host: str, *, label: str):
    with allure.step(label):
        uname = get_uname(jump, host)
        attach_uname(uname, label)
        return uname


def extract_firmware_image(
    *,
    jump,
    target_name: str,
    img_zip: str,
    img_name: str,
    firmware_tmp_dir: str,
) -> str:
    with allure.step(f"Firmware extraction: {img_name}"):
        extract = extract_firmware(
            jump=jump,
            zip_path=img_zip,
            img_name=img_name,
            base_tmp_dir=firmware_tmp_dir,
            target_name=target_name,
        )
        attach_extract_info(extract)
        assert extract.success, f"[{target_name}] firmware extraction failed: {extract.error}"
        return extract.img_path


def verify_firmware_version(
    *,
    target_name: str,
    uname_before,
    uname_after,
    expected_version: str | None,
) -> None:
    with allure.step("Firmware version comparison"):
        attach_version_summary(uname_before, uname_after, expected_version)
        version_errors = check_version(uname_before, uname_after, expected_version)
        if expected_version:
            assert_no_errors(version_errors, "version")
        elif version_errors:
            message = "\n".join(version_errors)
            allure.attach(
                message,
                name="version warning",
                attachment_type=allure.attachment_type.TEXT,
            )


def resolve_serial_port_on_jump(
    *,
    jump_serial,
    target_name: str,
    serial_reference: str,
    usb_serial_config: dict,
) -> str:
    with allure.step(f"Precheck: resolve serial port {serial_reference} on jump"):
        try:
            serial_resolution = resolve_remote_usb_serial_reference(
                jump_serial,
                str(serial_reference),
                usb_serial_config,
            )
        except Exception as exc:
            pytest.fail(f"[{target_name}] serial port resolve failed: {exc}")

        allure.attach(
            json.dumps(serial_resolution.as_dict(), indent=2, ensure_ascii=False),
            name=f"{target_name} serial port",
            attachment_type=allure.attachment_type.JSON,
        )
        return serial_resolution.path
