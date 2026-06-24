"""
USB Firmware Update Test

 1.  Precheck: таргет доступен
 2.  Precheck: upgrade_tool на jump
 3.  Precheck: ZIP валиден
 4.  uname -a до прошивки
 5.  Извлечь firmware на jump
 6.  Запустить picocom на jump2
 7.  reboot loader на таргете
 8.  Ожидание loader mode (опрос LD)
 9.  upgrade_tool EF <img>  ← стирание
10.  upgrade_tool UF <img>  ← прошивка
11.  Ожидание подъёма таргета
12.  Остановка picocom, сбор лога
13.  uname -a после, сравнение версии
"""
import allure
import json
import pytest

from utils.logger import logger
from utils.usb_serial import resolve_remote_usb_serial_reference
from utils.firmware import (
    ensure_upgrade_tool,
    extract_firmware,
    get_uname,
    reboot_to_loader,
    wait_for_loader,
    run_upgrade_tool_ef,
    run_upgrade_tool_uf,
    wait_for_host_up,
    SerialLogger,
)
from utils.firmware.firmware_checks import (
    check_firmware_zip,
    check_serial_log,
    check_version,
)
from utils.firmware.firmware_report import (
    attach_uname,
    attach_upgrade_tool_output,
    attach_zip_info,
    attach_tool_info,
    attach_extract_info,
    attach_serial_log,
    attach_version_summary,
    attach_host_up,
)
from utils.error_handling.host_errors import assert_host_reachable


def _fail(errors: list[str], context: str = "") -> None:
    if errors:
        prefix = f"[{context}] " if context else ""
        raise AssertionError(prefix + "\n".join(errors))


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
    img_zip          = firmware_cfg["img_zip"]
    img_name         = firmware_cfg["img_name"]
    serial_reference = firmware_cfg["serial_port"]
    loader_wait_sec  = firmware_cfg.get("loader_wait_sec", 120)
    reboot_wait_sec  = firmware_cfg.get("reboot_wait_sec", 300)
    expected_version = firmware_cfg.get("expected_version")
    reboot_cmd       = firmware_cfg.get("reboot_cmd", "reboot loader")
    sudo_password    = jump_sudo_password

    uname_before  = None
    uname_after   = None
    serial_logger: SerialLogger | None = None

    # ------------------------------------------------------------------
    # 1. Precheck: таргет доступен
    # ------------------------------------------------------------------
    with allure.step("Precheck: таргет доступен"):
        assert_host_reachable(
            jump, firmware_host, timeout=10,
            target_name=firmware_target_name,
        )

    # ------------------------------------------------------------------
    # 2. Precheck: upgrade_tool на jump
    # ------------------------------------------------------------------
    with allure.step("Precheck: upgrade_tool на jump-хосте"):
        tool_info = ensure_upgrade_tool(
            jump, upgrade_tool_dir, sudo_password=sudo_password
        )
        attach_tool_info(tool_info)
        assert tool_info.available, (
            f"[{firmware_target_name}] upgrade_tool недоступен: {tool_info.error}"
        )
        tool_path = tool_info.tool_path
        logger.info(f"[{firmware_target_name}] tool_path={tool_path}")

    with allure.step(f"Precheck: resolve serial port {serial_reference} on jump2"):
        try:
            serial_resolution = resolve_remote_usb_serial_reference(
                jump2,
                str(serial_reference),
                config.get("usb_serial", {}),
            )
        except Exception as exc:
            pytest.fail(f"[{firmware_target_name}] serial port resolve failed: {exc}")

        serial_port = serial_resolution.path
        logger.info("[%s] serial port resolved: %s", firmware_target_name, serial_resolution.summary())
        allure.attach(
            json.dumps(serial_resolution.as_dict(), indent=2, ensure_ascii=False),
            name=f"{firmware_target_name} serial port",
            attachment_type=allure.attachment_type.JSON,
        )

    # ------------------------------------------------------------------
    # 3. Precheck: ZIP валиден
    # ------------------------------------------------------------------
    with allure.step("Precheck: валидация firmware ZIP"):
        zip_info = check_firmware_zip(img_zip, img_name)
        attach_zip_info(zip_info)
        assert zip_info.valid, (
            f"[{firmware_target_name}] ZIP невалиден: {zip_info.error}"
        )

    try:
        # ------------------------------------------------------------------
        # 4. uname до прошивки
        # ------------------------------------------------------------------
        with allure.step("uname -a до прошивки"):
            uname_before = get_uname(jump, firmware_host)
            attach_uname(uname_before, "uname before")
            logger.info(f"[{firmware_target_name}] До: {uname_before.raw!r}")

        # ------------------------------------------------------------------
        # 5. Извлечь firmware на jump
        # ------------------------------------------------------------------
        with allure.step(f"Загрузка и извлечение firmware: {img_name}"):
            extract = extract_firmware(
                jump=jump,
                zip_path=img_zip,
                img_name=img_name,
                base_tmp_dir=firmware_tmp_dir,
                target_name=firmware_target_name,
            )
            attach_extract_info(extract)
            assert extract.success, (
                f"[{firmware_target_name}] Извлечение не удалось: {extract.error}"
            )
            img_path = extract.img_path
            logger.info(f"[{firmware_target_name}] img_path={img_path}")

        # ------------------------------------------------------------------
        # 6. Запуск picocom на jump2
        # ------------------------------------------------------------------
        with allure.step(f"Запуск serial-лога: picocom {serial_port} @ 1500000"):
            serial_logger = SerialLogger(
                jump_serial=jump2,
                port=serial_port,
                baud=1500000,
                sudo_password=sudo_password,
            )
            serial_logger.start()

        # ------------------------------------------------------------------
        # 7. reboot loader
        # ------------------------------------------------------------------
        with allure.step("reboot loader на таргете"):
            reboot_to_loader(jump, firmware_host, reboot_cmd=reboot_cmd)
            logger.info(f"[{firmware_target_name}] reboot loader отправлен")

        # ------------------------------------------------------------------
        # 8. Ожидание loader mode через активный опрос LD
        # ------------------------------------------------------------------
        with allure.step(f"Ожидание loader mode (до {loader_wait_sec}с)"):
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
                    f"Проверьте: USB-кабель, reboot_cmd, loader_wait_sec"
                )

        # ------------------------------------------------------------------
        # 9. upgrade_tool EF — стирание flash
        # ------------------------------------------------------------------
        with allure.step(f"upgrade_tool EF: стирание {img_name}"):
            ef_result = run_upgrade_tool_ef(
                jump, tool_path, img_path,
                sudo_password=sudo_password,
            )
            attach_upgrade_tool_output(ef_result, "upgrade_tool EF output")
            logger.info(
                f"[{firmware_target_name}] EF: "
                f"exit={ef_result.exit_code} success={ef_result.success}"
            )
            assert ef_result.success, (
                f"[{firmware_target_name}] EF завершился с ошибкой.\n"
                f"exit={ef_result.exit_code}\n"
                f"stdout: {ef_result.stdout[:500]}\n"
                f"stderr: {ef_result.stderr[:200]}"
            )

        with allure.step(f"upgrade_tool EF: стирание вторая попытка {img_name}"):
            ef_result = run_upgrade_tool_ef(
                jump, tool_path, img_path,
                sudo_password=sudo_password,
            )
            attach_upgrade_tool_output(ef_result, "upgrade_tool EF output")
            logger.info(
                f"[{firmware_target_name}] EF: "
                f"exit={ef_result.exit_code} success={ef_result.success}"
            )
            assert ef_result.success, (
                f"[{firmware_target_name}] EF завершился с ошибкой.\n"
                f"exit={ef_result.exit_code}\n"
                f"stdout: {ef_result.stdout[:500]}\n"
                f"stderr: {ef_result.stderr[:200]}"
            )

        # ------------------------------------------------------------------
        # 10. upgrade_tool UF — прошивка
        # ------------------------------------------------------------------
        with allure.step(f"upgrade_tool UF: прошивка {img_name}"):
            uf_result = run_upgrade_tool_uf(
                jump, tool_path, img_path,
                sudo_password=sudo_password,
            )
            attach_upgrade_tool_output(uf_result, "upgrade_tool UF output")
            logger.info(
                f"[{firmware_target_name}] UF: "
                f"exit={uf_result.exit_code} success={uf_result.success}"
            )
            assert uf_result.success, (
                f"[{firmware_target_name}] Прошивка не удалась.\n"
                f"exit={uf_result.exit_code}\n"
                f"stdout: {uf_result.stdout[:500]}\n"
                f"stderr: {uf_result.stderr[:200]}"
            )

        # ------------------------------------------------------------------
        # 11. Ожидание подъёма таргета
        # ------------------------------------------------------------------
        with allure.step(f"Ожидание подъёма таргета (до {reboot_wait_sec}с)"):
            up_result = wait_for_host_up(
                jump, firmware_host,
                timeout_sec=reboot_wait_sec,
            )
            attach_host_up(up_result)
            assert up_result.up, (
                f"[{firmware_target_name}] Таргет не поднялся: {up_result.error}"
            )
            logger.info(
                f"[{firmware_target_name}] Поднялся за {up_result.elapsed_sec}с"
            )

        # ------------------------------------------------------------------
        # 12. Остановка picocom, сбор лога
        # ------------------------------------------------------------------
        with allure.step("Остановка picocom, сбор serial-лога"):
            serial_lines    = serial_logger.stop()
            serial_logger   = None
            serial_warnings = check_serial_log(serial_lines)
            attach_serial_log(serial_lines, serial_warnings)
            logger.info(
                f"[{firmware_target_name}] Serial: {len(serial_lines)} строк"
            )
            if serial_warnings:
                logger.warning(
                    f"[{firmware_target_name}] Serial warnings: {serial_warnings[:5]}"
                )

        # ------------------------------------------------------------------
        # 13. uname после, сравнение версии
        # ------------------------------------------------------------------
        with allure.step("uname -a после прошивки"):
            uname_after = get_uname(jump, firmware_host)
            attach_uname(uname_after, "uname after")
            logger.info(f"[{firmware_target_name}] После: {uname_after.raw!r}")

        with allure.step("Сравнение версий до / после"):
            attach_version_summary(
                uname_before,
                uname_after,
                expected_version,
            )
            version_errors = check_version(
                uname_before,
                uname_after,
                expected_version,
            )
            if expected_version:
                _fail(version_errors, "version")
            elif version_errors:
                logger.warning(
                    f"[{firmware_target_name}] {version_errors[0]}"
                )

        logger.info(
            f"[{firmware_target_name}] USB firmware update OK: "
            f"{uname_after.kernel_version}"
        )

    finally:
        if serial_logger is not None:
            try:
                serial_logger.stop()
            except Exception as exc:
                logger.warning(
                    f"[{firmware_target_name}] "
                    f"Не удалось остановить picocom: {exc!r}"
                )
