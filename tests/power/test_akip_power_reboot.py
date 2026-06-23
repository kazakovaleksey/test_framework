import dataclasses
import json

import allure
import pytest

from utils.power import SerialDependencyError, run_power_reboot_cycles
from utils.targets import get_all_targets


def _short(value: str, limit: int = 300) -> str:
    value = " ".join((value or "").split())
    if len(value) <= limit:
        return value
    return value[: limit - 3] + "..."


def _format_cycle_failure(cycle) -> tuple[str, list[str]]:
    summary_parts = list(cycle.errors)
    details = []

    for device in cycle.devices:
        if device.success:
            continue
        device_summary = f"{device.name}({device.host}) exit={device.exit_code}"
        if device.stderr.strip():
            device_summary += f" stderr={_short(device.stderr, 120)}"
        elif device.stdout.strip():
            device_summary += f" stdout={_short(device.stdout, 120)}"
        summary_parts.append(device_summary)
        details.append(
            "\n".join(
                [
                    f"device: {device.name}",
                    f"host: {device.host}",
                    f"exit code: {device.exit_code}",
                    f"stdout:\n{device.stdout}",
                    f"stderr:\n{device.stderr}",
                ]
            )
        )

    if not summary_parts:
        summary_parts.append("cycle marked failed without errors; see power reboot result attachment")

    return f"cycle {cycle.index}: " + "; ".join(summary_parts), details


@allure.feature("Power reboot")
@allure.story("AKIP-1160 power-cycle")
@allure.title("AKIP-1160 power reboot: 24V cycle and device availability")
@pytest.mark.power
@pytest.mark.destructive
@pytest.mark.long
def test_akip_power_reboot(config, jump):
    power_config = config.get("power_reboot")
    if not power_config:
        pytest.skip("power_reboot config is not defined")

    try:
        result = run_power_reboot_cycles(
            power_config,
            targets_config=get_all_targets(config),
            usb_serial_config=config.get("usb_serial", {}),
            jump=jump,
        )
    except SerialDependencyError as exc:
        pytest.skip(str(exc))

    allure.attach(
        json.dumps(dataclasses.asdict(result), indent=2, ensure_ascii=False),
        name="power reboot result",
        attachment_type=allure.attachment_type.JSON,
    )

    failed_cycles = [cycle for cycle in result.cycles if not cycle.success]
    if failed_cycles:
        summaries = []
        details = []
        for cycle in failed_cycles:
            summary, cycle_details = _format_cycle_failure(cycle)
            summaries.append(summary)
            details.extend(cycle_details)

        first_line = " | ".join(summaries)
        pytest.fail(
            "AKIP power reboot failed: "
            + first_line
            + "\n\n"
            + "\n\n".join(details)
        )
