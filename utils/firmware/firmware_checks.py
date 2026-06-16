# utils/firmware/checks.py

from pathlib import Path
import zipfile

from utils.firmware.models import (
    ZipCheckResult,
    UnameResult,
    UpgradeResult,
)


def check_firmware_zip(
    zip_path: str,
    img_name: str,
) -> ZipCheckResult:

    p = Path(zip_path)

    if not p.exists():
        return ZipCheckResult(
            valid=False,
            img_found=False,
            members=[],
            error=f"Файл не найден: {zip_path}",
        )

    try:
        with zipfile.ZipFile(zip_path) as zf:
            members = zf.namelist()

            img_found = any(
                img_name.lower() in member.lower()
                and ".tar.zst" in member.lower()
                for member in members
            )

            return ZipCheckResult(
                valid=True,
                img_found=img_found,
                members=members,
                error=None if img_found else (
                    f"Файл с '{img_name}' и '.tar.zst' не найден в .zip"
                ),
            )

    except zipfile.BadZipFile as exc:
        return ZipCheckResult(
            valid=False,
            img_found=False,
            members=[],
            error=f"Повреждённый .zip: {exc}",
        )


def check_version(
    uname_before: UnameResult | None,
    uname_after: UnameResult,
    expected_version: str | None,
) -> list[str]:

    if not uname_after.raw:
        return [
            "uname -a после прошивки вернул пустой вывод"
        ]

    if expected_version:
        if expected_version not in uname_after.raw:
            return [
                f"Ожидаемая версия '{expected_version}' "
                f"не найдена в uname:\n"
                f"{uname_after.raw}"
            ]
        return []

    if (
        uname_before is not None
        and uname_after.raw == uname_before.raw
    ):
        return [
            f"Версия после прошивки не изменилась:\n"
            f"{uname_after.raw}"
        ]

    return []


def check_serial_log(
    lines: list[str],
) -> list[str]:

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
        line
        for line in lines
        if any(
            pattern in line.lower()
            for pattern in patterns
        )
    ]


def check_update_util(result: UpgradeResult) -> list[str]:
    errors = []

    raw = f"{result.stdout or ''}\n{result.stderr or ''}".lower()

    if result.exit_code != 0:
        errors.append(f"update_util exit={result.exit_code}")

    fatal = ["error", "fail", "failed", "panic", "timeout"]
    if any(x in raw for x in fatal):
        errors.append("update_util содержит фатальную ошибку в выводе")

    return errors