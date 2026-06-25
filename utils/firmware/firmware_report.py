import json
from dataclasses import asdict

import allure

from utils.firmware.models import (
    HostDownResult,
    ToolCheckResult,
    UpgradeResult,
    HostUpResult,
    UnameResult,
    ZipCheckResult,
    ExtractResult,
)


def _attach_json(data: dict, name: str) -> None:
    allure.attach(
        body=json.dumps(
            data,
            indent=2,
            ensure_ascii=False,
        ),
        name=name,
        attachment_type=allure.attachment_type.JSON,
    )


def attach_uname(
    result: UnameResult,
    label: str = "uname",
) -> None:
    allure.attach(
        body=result.raw or "(нет данных)",
        name=label,
        attachment_type=allure.attachment_type.TEXT,
    )


def attach_tool_info(result: ToolCheckResult) -> None:
    allure.attach(
        f"tool_path: {result.tool_path}\n"
        f"available: {result.available}\n"
        f"cloned: {result.cloned}\n"
        f"error: {result.error}",
        name="Tool info",
        attachment_type=allure.attachment_type.TEXT,
    )


def attach_upgrade_tool_output(
    result: UpgradeResult,
    name: str,
) -> None:
    body = "\n".join(
        part
        for part in (
            result.stdout,
            result.stderr,
            result.diagnostics,
        )
        if part
    ).strip()

    allure.attach(
        body=body or "(нет вывода)",
        name=name,
        attachment_type=allure.attachment_type.TEXT,
    )


def attach_host_up(
    result: HostUpResult,
) -> None:
    _attach_json(
        asdict(result),
        "host up",
    )


def attach_host_down(
    result: HostDownResult,
) -> None:
    _attach_json(
        asdict(result),
        "host down",
    )


def attach_serial_log(
    lines: list[str],
    warnings: list[str] | None = None,
) -> None:
    body = "\n".join(lines) if lines else "(нет serial-лога)"

    if warnings:
        body += "\n\nWarnings:\n"
        body += "\n".join(warnings)

    allure.attach(
        body=body,
        name="serial log",
        attachment_type=allure.attachment_type.TEXT,
    )


def attach_version_summary(
    uname_before: UnameResult | None,
    uname_after: UnameResult,
    expected_version: str | None,
) -> None:
    body = (
        f"Before: {uname_before.raw if uname_before else ''}\n"
        f"After: {uname_after.raw}"
    )

    if expected_version:
        body += f"\nExpected: {expected_version}"

    allure.attach(
        body=body,
        name="version summary",
        attachment_type=allure.attachment_type.TEXT,
    )


def attach_zip_info(zip_info: ZipCheckResult) -> None:
    allure.attach(
        f"valid: {zip_info.valid}\n"
        f"img_found: {zip_info.img_found}\n"
        f"members count: {len(zip_info.members)}\n"
        f"error: {zip_info.error}",
        name="ZIP info",
        attachment_type=allure.attachment_type.TEXT,
    )


def attach_extract_info(result: ExtractResult, name: str = "firmware extraction info") -> None:
    _attach_json(
        {
            "success": result.success,
            "img_path": result.img_path,
            "work_dir": result.work_dir,
            "error": result.error,
            "diagnostics": result.diagnostics or {},
        },
        name,
    )


def attach_update_util_output(
    result: UpgradeResult,
    name: str = "update_util output",
) -> None:
    body = (
        f"exit_code: {result.exit_code}\n"
        f"success: {result.success}\n"
        f"stdout:\n{result.stdout or '(нет stdout)'}\n"
        f"stderr:\n{result.stderr or '(нет stderr)'}"
    )

    allure.attach(
        body=body,
        name=name,
        attachment_type=allure.attachment_type.TEXT,
    )
