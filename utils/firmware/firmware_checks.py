"""
Проверка результатов firmware update.
Не знает про pytest, Allure или SSH.
"""


def check_upgrade_tool_available(tool_info: dict) -> list[str]:
    if not tool_info.get("available"):
        return [f"upgrade_tool недоступен: {tool_info.get('error')}"]
    return []


def check_firmware_zip(zip_info: dict) -> list[str]:
    errors = []
    if not zip_info.get("valid"):
        errors.append(f"ZIP-архив невалиден: {zip_info.get('error')}")
    elif not zip_info.get("img_found"):
        errors.append(f"IMG не найден в архиве: {zip_info.get('error')}")
    return errors


def check_device_detected(ld_result: dict) -> list[str]:
    """
    Проверяет что upgrade_tool LD обнаружил устройство в loader mode.
    DevNo=1 или dev_count >= 1 → устройство найдено.
    """
    if not ld_result.get("detected") and ld_result.get("dev_count", 0) < 1:
        raw = ld_result.get("stdout", "") + ld_result.get("stderr", "")
        return [
            f"Устройство не обнаружено в loader mode.\n"
            f"Вывод upgrade_tool LD:\n{raw[:500]}"
        ]
    return []


def check_flash_success(uf_result: dict) -> list[str]:
    """
    Проверяет успешность прошивки.
    Признак: слово 'success' в выводе и exit_code == 0.
    """
    errors = []
    if uf_result.get("exit_code") != 0:
        errors.append(
            f"upgrade_tool UF завершился с ошибкой "
            f"(exit={uf_result.get('exit_code')})"
        )
    if not uf_result.get("success"):
        raw = uf_result.get("stdout", "") + uf_result.get("stderr", "")
        errors.append(
            f"Признак успеха 'success' не найден в выводе.\n"
            f"Вывод:\n{raw[:500]}"
        )
    return errors


def check_host_up(up_info: dict) -> list[str]:
    if not up_info.get("up"):
        return [f"Таргет не поднялся: {up_info.get('error')}"]
    return []


def check_version(uname_before: dict, uname_after: dict,
                  expected_version: str | None) -> list[str]:
    """
    Сравнивает версию до и после прошивки.
    Если expected_version не задан — только проверяет что uname после не пустой
    и версия изменилась.
    """
    errors = []

    after_raw = uname_after.get("raw", "")
    if not after_raw:
        errors.append("uname -a после прошивки вернул пустой вывод")
        return errors

    if expected_version:
        if expected_version not in after_raw:
            errors.append(
                f"Ожидаемая версия '{expected_version}' не найдена в uname:\n{after_raw}"
            )
    else:
        # expected_version не задан — проверяем что версия хотя бы изменилась
        before_raw = uname_before.get("raw", "")
        if before_raw and after_raw == before_raw:
            errors.append(
                f"Версия после прошивки не изменилась:\n{after_raw}"
            )

    return errors


def check_serial_log(lines: list[str]) -> list[str]:
    """
    Проверяет serial-лог на наличие критических ошибок.
    Возвращает найденные тревожные строки (не падает, только информирует).
    """
    patterns = ("panic", "oops", "error", "failed", "abort")
    found = [
        line for line in lines
        if any(p in line.lower() for p in patterns)
    ]
    return found