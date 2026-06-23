import dataclasses
import json

import allure
import pytest

from utils.power import SerialDependencyError, run_power_voltage_check
from utils.targets import get_all_targets


@dataclasses.dataclass(frozen=True)
class VoltageScenario:
    voltage: float
    label: str
    config_overrides: dict | None = None

    def __str__(self) -> str:
        return self.label


POWER_VOLTAGE_SCENARIOS = (
    VoltageScenario(voltage=12, label="12V"),
    VoltageScenario(voltage=28, label="28V"),
    # Example for future extension:
    # VoltageScenario(voltage=18, label="18V-long-boot", config_overrides={"boot_wait_sec": 20}),
)


def _short(value: str, limit: int = 300) -> str:
    value = " ".join((value or "").split())
    if len(value) <= limit:
        return value
    return value[: limit - 3] + "..."


def _format_cycle_failure(label: str, cycle) -> tuple[str, list[str]]:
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
                    f"stage: {label}",
                    f"device: {device.name}",
                    f"host: {device.host}",
                    f"exit code: {device.exit_code}",
                    f"stdout:\n{device.stdout}",
                    f"stderr:\n{device.stderr}",
                ]
            )
        )

    if not summary_parts:
        summary_parts.append("cycle marked failed without errors; see power voltage result attachment")

    return f"{label}: " + "; ".join(summary_parts), details


@allure.feature("Power reboot")
@allure.story("AKIP-1160 voltage levels")
@allure.title("AKIP-1160 voltage check: {scenario}, restore 24V")
@pytest.mark.power
@pytest.mark.destructive
@pytest.mark.long
@pytest.mark.parametrize("scenario", POWER_VOLTAGE_SCENARIOS, ids=lambda item: item.label)
def test_akip_voltage_levels(config, jump, scenario: VoltageScenario):
    power_config = config.get("power_reboot")
    if not power_config:
        pytest.skip("power_reboot config is not defined")

    if scenario.config_overrides:
        power_config = {**power_config, **scenario.config_overrides}

    try:
        result = run_power_voltage_check(
            power_config,
            test_voltage=float(scenario.voltage),
            targets_config=get_all_targets(config),
            usb_serial_config=config.get("usb_serial", {}),
            jump=jump,
        )
    except SerialDependencyError as exc:
        pytest.skip(str(exc))

    allure.attach(
        json.dumps(dataclasses.asdict(result), indent=2, ensure_ascii=False),
        name=f"power voltage result {scenario.label}",
        attachment_type=allure.attachment_type.JSON,
    )

    failed = []
    details = []
    if not result.test_cycle.success:
        summary, cycle_details = _format_cycle_failure(scenario.label, result.test_cycle)
        failed.append(summary)
        details.extend(cycle_details)
    if not result.restore_cycle.success:
        summary, cycle_details = _format_cycle_failure("restore 24V", result.restore_cycle)
        failed.append(summary)
        details.extend(cycle_details)

    if failed:
        pytest.fail(
            "AKIP voltage check failed: "
            + " | ".join(failed)
            + "\n\n"
            + "\n\n".join(details)
        )
