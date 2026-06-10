"""
Проверка результатов firmware update.
Не знает про pytest, Allure или SSH.
"""

from pathlib import Path
import zipfile


def check_firmware_zip(zip_path: str, img_name: str) -> dict:
    p = Path(zip_path)
    if not p.exists():
        return {
            "valid": False, "img_found": False,
            "members": [], "error": f"Файл не найден: {zip_path}",
        }
    try:
        with zipfile.ZipFile(zip_path) as zf:
            members = zf.namelist()
            img_found = any(
                img_name.lower() in name.lower() and ".tar.zst" in name.lower()
                for name in members
            )
            return {
                "valid": True, "img_found": img_found,
                "members": members,
                "error": None if img_found else (
                    f"Файл с '{img_name}' и '.tar.zst' не найден в .zip"
                ),
            }
    except zipfile.BadZipFile as exc:
        return {
            "valid": False, "img_found": False,
            "members": [], "error": f"Повреждённый .zip: {exc}",
        }


def check_version(
    uname_before_raw: str | None,
    uname_after_raw: str,
    expected_version: str | None,
) -> list[str]:
    """
    Принимает raw-строки uname (не dict и не dataclass).
    Тест передаёт: uname_before.raw, uname_after.raw, expected_version.
    """
    if not uname_after_raw:
        return ["uname -a после прошивки вернул пустой вывод"]

    if expected_version:
        if expected_version not in uname_after_raw:
            return [
                f"Ожидаемая версия '{expected_version}' "
                f"не найдена в uname:\n{uname_after_raw}"
            ]
        return []

    # expected_version не задан — проверяем что версия изменилась
    if uname_before_raw and uname_after_raw == uname_before_raw:
        return [f"Версия после прошивки не изменилась:\n{uname_after_raw}"]

    return []


def check_serial_log(lines: list[str]) -> list[str]:
    """
    Ищет критические ошибки в serial-логе.
    Паттерны точечные чтобы избежать ложных срабатываний на "error: -22" и т.п.
    """
    patterns = (
        "kernel panic",
        "oops:",
        "call trace",
        "hard lockup",
        "soft lockup",
        "rcu_sched",
        "out of memory",
    )
    return [
        line for line in lines
        if any(p in line.lower() for p in patterns)
    ]


def check_update_util(update_result: dict) -> list[str]:
    """Проверяет результат update_util update."""
    errors = []

    code = update_result.get("exit_code")
    if code != 0:
        errors.append(f"update_util exit_code != 0: {code}")

    if not update_result.get("success"):
        errors.append("update_util success == False")

    stdout = update_result.get("stdout", "")
    if code == 0 and not stdout.strip():
        errors.append("update_util exit=0 но stdout пустой")

    return errors