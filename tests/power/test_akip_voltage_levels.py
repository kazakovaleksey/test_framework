import allure
import pytest

from utils.power import SerialDependencyError, run_power_voltage_check
from utils.power.assertions import (
    attach_power_result,
    fail_power_voltage_if_needed,
)
from utils.power.models import VoltageScenario
from utils.targets import get_all_targets
from utils.test_cases import power_voltage_scenarios


POWER_VOLTAGE_SCENARIOS = power_voltage_scenarios()


@allure.feature("Power reboot")
@allure.story("AKIP-1160 voltage levels")
@allure.title("AKIP-1160 voltage check: {scenario}, restore 24V")
@pytest.mark.power
@pytest.mark.destructive
@pytest.mark.long
@pytest.mark.parametrize("scenario", POWER_VOLTAGE_SCENARIOS, ids=lambda item: item.label)
def test_akip_voltage_levels(config, jump, scenario: VoltageScenario):
    power_config = config.get("test_settings") or config.get("power_reboot")
    if not power_config:
        pytest.skip("test_settings config is not defined")

    if scenario.config_overrides:
        power_config = {**power_config, **scenario.config_overrides}

    try:
        result = run_power_voltage_check(
            power_config,
            test_voltage=float(scenario.voltage),
            targets_config=get_all_targets(config),
            jump_interfaces=config.get("ssh", {}).get("jump", {}).get("interfaces", []),
            usb_serial_config=config.get("usb_serial", {}),
            jump=jump,
        )
    except SerialDependencyError as exc:
        pytest.skip(str(exc))

    attach_power_result(result, f"power voltage result {scenario.label}")
    fail_power_voltage_if_needed(result, scenario_label=scenario.label)
