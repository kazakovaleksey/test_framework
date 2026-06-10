import json
import allure


def attach_uname(uname_info: dict, label: str = "uname") -> None:
    allure.attach(
        body=uname_info.get("raw", "(нет данных)"),
        name=label,
        attachment_type=allure.attachment_type.TEXT,
    )


def attach_upgrade_tool_output(result: dict, name: str) -> None:
    stdout = result.get("stdout", "") or ""
    stderr = result.get("stderr", "") or ""
    body = "\n".join(part for part in [stdout, stderr] if part).strip()
    allure.attach(
        body=body or "(нет вывода)",
        name=name,
        attachment_type=allure.attachment_type.TEXT,
    )


def attach_zip_info(zip_info: dict) -> None:
    allure.attach(
        body=json.dumps(
            {
                "valid": zip_info.get("valid"),
                "img_found": zip_info.get("img_found"),
                "members": zip_info.get("members", []),
                "error": zip_info.get("error"),
            },
            indent=2,
            ensure_ascii=False,
        ),
        name="Firmware ZIP info",
        attachment_type=allure.attachment_type.JSON,
    )


def attach_tool_info(tool_info: dict) -> None:
    allure.attach(
        body=json.dumps(tool_info, indent=2, ensure_ascii=False),
        name="upgrade_tool info",
        attachment_type=allure.attachment_type.JSON,
    )


def attach_serial_log(lines: list[str], warnings: list[str] | None = None) -> None:
    body = "\n".join(lines) if lines else "(нет serial-лога)"
    if warnings:
        body += "\n\nWarnings:\n" + "\n".join(warnings)
    allure.attach(
        body=body,
        name="serial log",
        attachment_type=allure.attachment_type.TEXT,
    )


def attach_host_up(up_info: dict) -> None:
    allure.attach(
        body=json.dumps(up_info, indent=2, ensure_ascii=False),
        name="host up",
        attachment_type=allure.attachment_type.JSON,
    )


def attach_version_summary(
    uname_before: dict,
    uname_after: dict,
    expected_version: str | None,
) -> None:
    body = (
        f"Before: {uname_before.get('raw', '')}\n"
        f"After: {uname_after.get('raw', '')}"
    )
    if expected_version:
        body += f"\nExpected: {expected_version}"
    allure.attach(
        body=body,
        name="version summary",
        attachment_type=allure.attachment_type.TEXT,
    )


def attach_update_util_output(result: dict, name: str) -> None:
    """Прикрепляет вывод update_util в Allure."""
    stdout = result.get("stdout", "") or ""
    stderr = result.get("stderr", "") or ""
    body = "\n".join(part for part in [stdout, stderr] if part).strip()

    allure.attach(
        body=body or "(нет вывода)",
        name=name,
        attachment_type=allure.attachment_type.TEXT,
    )