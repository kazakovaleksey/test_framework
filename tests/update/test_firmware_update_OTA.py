# tests/update/test_firmware_update_OTA.py

import allure

from utils.firmware.upgrade_tool import scp_to_target
from utils.logger import logger
from utils.firmware import (
    extract_firmware,
    get_uname,
    run_update_util,
    wait_for_host_up,
)
from utils.firmware.firmware_checks import (
    check_firmware_zip,
    check_update_util,
    check_version,
)
from utils.firmware.firmware_report import (
    attach_uname,
    attach_update_util_output,
    attach_zip_info,
    attach_extract_info,
    attach_version_summary,
    attach_host_up,
)
from utils.error_handling.host_errors import assert_host_reachable


def _fail(errors: list[str], context: str = "") -> None:
    if errors:
        prefix = f"[{context}] " if context else ""
        raise AssertionError(prefix + "\n".join(errors))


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
    """
    Прошивка firmware через OTA (network):
      1. Precheck: таргет доступен;
      2. Precheck: zip-архив валиден;
      3. uname до прошивки;
      4. Извлечь firmware на jump;
      5. Выполнить 'update_util update' на таргете;
      6. Ожидать перезагрузки SoM;
      7. uname после, сравнение версии.
    """
    img_zip = firmware_cfg["img_zip"]
    img_name = firmware_cfg["img_name"]
    expected_version = firmware_cfg.get("expected_version")
    reboot_wait_sec = 300
    sudo_password = jump_sudo_password

    uname_before = None
    uname_after = None

    with allure.step("Precheck: таргет доступен"):
        assert_host_reachable(jump, firmware_host, timeout=10, target_name=firmware_target_name)

    with allure.step("Precheck: валидация firmware ZIP"):
        zip_info = check_firmware_zip(img_zip, img_name)
        attach_zip_info(zip_info)
        assert zip_info.valid, f"ZIP невалиден: {zip_info.error}"

    try:
        with allure.step("uname -a до прошивки"):
            uname_before = get_uname(jump, firmware_host)
            attach_uname(uname_before, "uname before")

        with allure.step(f"Извлечение firmware: {img_name}"):
            extract = extract_firmware(
                jump=jump,
                zip_path=img_zip,
                img_name=img_name,
                base_tmp_dir=firmware_tmp_dir,
                target_name=firmware_target_name,
            )
            attach_extract_info(extract)
            assert extract.success, f"Извлечение не удалось: {extract.error}"
            img_path = extract.img_path

        with allure.step("Копирование: /userdata/update.img"):
            scp_result = scp_to_target(
                jump=jump,
                source_path=img_path,
                host=firmware_host,
                remote_path="/userdata/update.img",
            )
            assert scp_result["success"], f"scp не удался: {scp_result['output']}"

        with allure.step("update_util update на таргете"):
            update_result = run_update_util(
                jump=jump,
                host=firmware_host,
                sudo_password=sudo_password,
            )
            attach_update_util_output(update_result, "update_util output")
            _fail(check_update_util(update_result), "update_util")

        with allure.step(f"Ожидание подъёма (до {reboot_wait_sec}с)"):
            up_result = wait_for_host_up(jump, firmware_host, timeout_sec=reboot_wait_sec)
            attach_host_up(up_result)
            assert up_result.up, f"Таргет не поднялся: {up_result.error}"

        with allure.step("uname -a после прошивки"):
            uname_after = get_uname(jump, firmware_host)
            attach_uname(uname_after, "uname after")

        with allure.step("Сравнение версий"):
            attach_version_summary(uname_before, uname_after, expected_version)
            version_errors = check_version(uname_before, uname_after, expected_version)
            if expected_version:
                _fail(version_errors, "version")
            elif version_errors:
                message = "\n".join(version_errors)
                logger.warning("[%s] %s", firmware_target_name, message)
                allure.attach(
                    message,
                    name="version warning",
                    attachment_type=allure.attachment_type.TEXT,
                )

        logger.info(f"[{firmware_target_name}] OTA firmware update OK: {uname_after.kernel_version}")

    finally:
        pass
