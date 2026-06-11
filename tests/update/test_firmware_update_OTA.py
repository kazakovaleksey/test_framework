import allure
from dataclasses import asdict

from utils.logger import logger
from utils.firmware.firmware_runner import (
    extract_firmware,
    get_uname,
    scp_to_target,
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
@allure.title("OTA firmware update: lte1")
def test_ota_firmware_update(
    jump,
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
      5. Скопировать образ на таргет в /userdata/;
      6. Выполнить 'update_util update' на таргете;
      7. Ожидать перезагрузки SoM;
      8. uname после, сравнение версии.
    """
    img_zip          = firmware_cfg["img_zip"]
    img_name         = firmware_cfg["img_name"]
    expected_version = firmware_cfg.get("expected_version")
    reboot_wait_sec  = 300  # ДЛЯ OTA override (в конфиге 90 для USB)
    sudo_password    = jump_sudo_password

    uname_before  = None
    uname_after   = None

    # 1. Precheck: таргет доступен
    with allure.step("Precheck: таргет доступен"):
        assert_host_reachable(jump, firmware_host, timeout=10, target_name="lte1")

    # 2. Precheck: zip-архив валиден
    with allure.step("Precheck: валидация firmware ZIP"):
        zip_info = check_firmware_zip(img_zip, img_name)
        attach_zip_info(zip_info)
        assert zip_info["valid"], f"ZIP невалиден: {zip_info.get('error')}"

    try:
        # 3. uname до прошивки
        with allure.step("uname -a до прошивки"):
            uname_before = get_uname(jump, firmware_host)
            attach_uname(asdict(uname_before), "uname before")

        # 4. Извлечь firmware на jump
        with allure.step(f"Извлечение firmware: {img_name}"):
            extract = extract_firmware(
                jump=jump,
                zip_path=img_zip,
                img_name=img_name,
                base_tmp_dir=firmware_tmp_dir,
                target_name="lte1",
            )
            assert extract.success, f"Извлечение не удалось: {extract.error}"
            img_path = extract.img_path

        # 5. Скопировать образ на таргет в /userdata/
        with allure.step(f"Копирование: /userdata/{img_name}"):
            remote_path = f"/userdata/{img_name}"
            scp_result = scp_to_target(
                jump=jump,
                local_path=img_path,
                host=firmware_host,
                remote_path=remote_path,
                sudo_password=sudo_password,
            )
            assert scp_result["success"], f"scp не удался: {scp_result['output']}"

        # 6. update_util update на таргете
        with allure.step("update_util update на таргете"):
            update_result = run_update_util(
                jump=jump,
                host=firmware_host,
                img_name=img_name,
                sudo_password=sudo_password,
            )
            attach_update_util_output(update_result, "update_util output")
            _fail(check_update_util(update_result), "update_util")

        # 7. Ожидание подъёма таргета
        with allure.step(f"Ожидание подъёма (до {reboot_wait_sec}с)"):
            up_result = wait_for_host_up(jump, firmware_host, timeout_sec=reboot_wait_sec)
            attach_host_up(asdict(up_result))
            assert up_result.up, f"Таргет не поднялся: {up_result.error}"

        # 8. uname после, сравнение версии
        with allure.step("uname -a после прошивки"):
            uname_after = get_uname(jump, firmware_host)
            attach_uname(asdict(uname_after), "uname after")

        with allure.step("Сравнение версий"):
            attach_version_summary(
                asdict(uname_before) if uname_before else {},
                asdict(uname_after),
                expected_version,
            )

            uname_before_raw = uname_before.raw if uname_before is not None else None
            _fail(
                check_version(uname_before_raw, uname_after.raw, expected_version),
                "version",
            )

        logger.info(f"[lte1] OTA firmware update OK: {uname_after.kernel_version}")

    finally:
        pass