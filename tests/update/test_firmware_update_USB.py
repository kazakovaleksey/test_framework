import allure
import pytest

from utils.firmware import (
    SerialLogger,
    reboot_to_loader,
    run_upgrade_tool_ef,
    run_upgrade_tool_uf,
    wait_for_host_up,
    wait_for_loader,
)
from utils.firmware.firmware_checks import check_serial_log
from utils.firmware.firmware_config import get_mode_expected_version, get_mode_img_zip
from utils.firmware.firmware_report import (
    attach_host_up,
    attach_serial_log,
    attach_upgrade_tool_output,
)
from utils.firmware.scenarios import (
    collect_uname,
    ensure_upgrade_tool_available,
    extract_firmware_image,
    precheck_firmware_target,
    resolve_serial_port_on_jump,
    validate_firmware_zip,
    verify_firmware_version,
)
from utils.logger import logger


@allure.feature("Firmware")
@allure.story("USB update")
@allure.title("USB firmware update: {firmware_target_name}")
def test_usb_firmware_update(
    jump,
    jump2,
    firmware_target_name,
    firmware_cfg,
    firmware_host,
    config,
    upgrade_tool_dir,
    firmware_tmp_dir,
    jump_sudo_password,
):
    img_zip = get_mode_img_zip(firmware_cfg, "USB")
    if not img_zip:
        pytest.skip(f"[{firmware_target_name}] USB firmware ZIP is not configured")
    img_name = firmware_cfg["img_name"]
    serial_reference = firmware_cfg["serial_port"]
    loader_wait_sec = firmware_cfg.get("loader_wait_sec", 120)
    reboot_wait_sec = firmware_cfg.get("reboot_wait_sec", 300)
    expected_version = get_mode_expected_version(firmware_cfg, "USB")
    reboot_cmd = firmware_cfg.get("reboot_cmd", "reboot loader")
    sudo_password = jump_sudo_password

    allure.dynamic.parameter("update_mode", "USB")
    allure.dynamic.parameter("img_zip", img_zip)
    allure.dynamic.parameter("expected_version_USB", expected_version or "")

    serial_logger: SerialLogger | None = None

    precheck_firmware_target(jump, firmware_host, firmware_target_name)
    tool_path = ensure_upgrade_tool_available(
        jump=jump,
        target_name=firmware_target_name,
        upgrade_tool_dir=upgrade_tool_dir,
        sudo_password=sudo_password,
    )
    serial_port = resolve_serial_port_on_jump(
        jump_serial=jump2,
        target_name=firmware_target_name,
        serial_reference=str(serial_reference),
        usb_serial_config=config.get("usb_serial", {}),
    )
    validate_firmware_zip(target_name=firmware_target_name, img_zip=img_zip, img_name=img_name)

    try:
        uname_before = collect_uname(jump, firmware_host, label="uname before")
        img_path = extract_firmware_image(
            jump=jump,
            target_name=firmware_target_name,
            img_zip=img_zip,
            img_name=img_name,
            firmware_tmp_dir=firmware_tmp_dir,
        )

        with allure.step(f"Start serial log: picocom {serial_port} @ 1500000"):
            serial_logger = SerialLogger(
                jump_serial=jump2,
                port=serial_port,
                baud=1500000,
                sudo_password=sudo_password,
            )
            serial_logger.start()

        with allure.step("Reboot target to loader"):
            reboot_to_loader(jump, firmware_host, reboot_cmd=reboot_cmd)
            logger.info("[%s] reboot loader command sent", firmware_target_name)

        with allure.step(f"Wait for loader mode ({loader_wait_sec}s)"):
            try:
                wait_for_loader(
                    jump,
                    tool_path,
                    timeout_sec=loader_wait_sec,
                    poll_interval=3.0,
                    sudo_password=sudo_password,
                )
            except TimeoutError as exc:
                pytest.fail(
                    f"[{firmware_target_name}] {exc}\n"
                    f"Check USB cable, reboot_cmd, loader_wait_sec"
                )

        with allure.step(f"upgrade_tool EF: erase {img_name}"):
            ef_result = run_upgrade_tool_ef(
                jump,
                tool_path,
                img_path,
                sudo_password=sudo_password,
            )
            attach_upgrade_tool_output(ef_result, "upgrade_tool EF output")
            assert ef_result.success, (
                f"[{firmware_target_name}] EF failed.\n"
                f"exit={ef_result.exit_code}\n"
                f"stdout: {ef_result.stdout[:500]}\n"
                f"stderr: {ef_result.stderr[:200]}"
            )

        with allure.step(f"upgrade_tool EF: erase second attempt {img_name}"):
            ef_result = run_upgrade_tool_ef(
                jump,
                tool_path,
                img_path,
                sudo_password=sudo_password,
            )
            attach_upgrade_tool_output(ef_result, "upgrade_tool EF output")
            assert ef_result.success, (
                f"[{firmware_target_name}] second EF failed.\n"
                f"exit={ef_result.exit_code}\n"
                f"stdout: {ef_result.stdout[:500]}\n"
                f"stderr: {ef_result.stderr[:200]}"
            )

        with allure.step(f"upgrade_tool UF: flash {img_name}"):
            uf_result = run_upgrade_tool_uf(
                jump,
                tool_path,
                img_path,
                sudo_password=sudo_password,
            )
            attach_upgrade_tool_output(uf_result, "upgrade_tool UF output")
            assert uf_result.success, (
                f"[{firmware_target_name}] UF failed.\n"
                f"exit={uf_result.exit_code}\n"
                f"stdout: {uf_result.stdout[:500]}\n"
                f"stderr: {uf_result.stderr[:200]}\n"
                f"diagnostics:\n{uf_result.diagnostics[:3000]}"
            )

        with allure.step(f"Wait for target up after USB update ({reboot_wait_sec}s)"):
            up_result = wait_for_host_up(
                jump,
                firmware_host,
                timeout_sec=reboot_wait_sec,
            )
            attach_host_up(up_result)
            assert up_result.up, f"[{firmware_target_name}] target did not come back: {up_result.error}"

        with allure.step("Stop picocom and collect serial log"):
            serial_lines = serial_logger.stop()
            serial_logger = None
            serial_warnings = check_serial_log(serial_lines)
            attach_serial_log(serial_lines, serial_warnings)
            if serial_warnings:
                logger.warning("[%s] serial warnings: %s", firmware_target_name, serial_warnings[:5])

        uname_after = collect_uname(jump, firmware_host, label="uname after")
        verify_firmware_version(
            target_name=firmware_target_name,
            uname_before=uname_before,
            uname_after=uname_after,
            expected_version=expected_version,
        )

        logger.info("[%s] USB firmware update OK: %s", firmware_target_name, uname_after.kernel_version)

    finally:
        if serial_logger is not None:
            try:
                serial_logger.stop()
            except Exception as exc:
                logger.warning("[%s] failed to stop picocom: %r", firmware_target_name, exc)
