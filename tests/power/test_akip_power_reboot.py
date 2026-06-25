import allure
import pytest

from utils.power import SerialDependencyError, run_power_reboot_cycles
from utils.power.assertions import (
    attach_power_result,
    fail_power_reboot_if_needed,
)
from utils.targets import get_all_targets


@allure.feature("Power reboot")
@allure.story("AKIP-1160 power-cycle")
@allure.title("AKIP-1160 power reboot: 24V cycle and device availability")
@pytest.mark.power
@pytest.mark.destructive
@pytest.mark.long
def test_akip_power_reboot(config, jump):
    power_config = config.get("test_settings") or config.get("power_reboot")
    if not power_config:
        pytest.skip("test_settings config is not defined")

    try:
        result = run_power_reboot_cycles(
            power_config,
            targets_config=get_all_targets(config),
            jump_interfaces=config.get("ssh", {}).get("jump", {}).get("interfaces", []),
            usb_serial_config=config.get("usb_serial", {}),
            jump=jump,
        )
    except SerialDependencyError as exc:
        pytest.skip(str(exc))

    attach_power_result(result, "power reboot result")
    fail_power_reboot_if_needed(result)
