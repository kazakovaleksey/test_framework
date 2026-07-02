import pytest

from utils.logger import logger
from utils.power import SerialDependencyError, measure_akip_current, run_power_reboot_cycles
from utils.targets import get_all_targets


def _run_single_reboot(power_config, config, jump, label: str):
    logger.info("AKIP reboot-current-reboot: %s reboot start", label)
    result = run_power_reboot_cycles(
        power_config,
        cycles=1,
        targets_config=get_all_targets(config),
        jump_interfaces=config.get("ssh", {}).get("jump", {}).get("interfaces", []),
        usb_serial_config=config.get("usb_serial", {}),
        jump=jump,
    )
    assert result.success, f"{label} reboot failed: {[cycle.errors for cycle in result.cycles]}"
    logger.info("AKIP reboot-current-reboot: %s reboot done", label)
    return result


@pytest.mark.power
@pytest.mark.destructive
@pytest.mark.long
def test_akip_reboot_current_reboot(config, jump):
    power_config = config.get("test_settings") or config.get("power_reboot")
    if not power_config:
        pytest.skip("test_settings config is not defined")

    try:
        _run_single_reboot(power_config, config, jump, "first")
        current_error = None
        current_a = None
        try:
            current_a = measure_akip_current(
                power_config,
                usb_serial_config=config.get("usb_serial", {}),
                jump=jump,
            )
        except SerialDependencyError:
            raise
        except Exception as exc:
            current_error = exc
        _run_single_reboot(power_config, config, jump, "second")
    except SerialDependencyError as exc:
        pytest.skip(str(exc))

    if current_error is not None:
        pytest.fail(f"AKIP current check failed: {type(current_error).__name__}: {current_error}")

    current_cfg = (power_config.get("power") or power_config).get("current", {})
    min_a = float(current_cfg.get("min_a", 0))
    max_a = current_cfg.get("max_a")

    assert current_a >= min_a, f"AKIP current {current_a:.6f} A is below {min_a:.6f} A"
    if max_a is not None:
        max_a = float(max_a)
        assert current_a <= max_a, f"AKIP current {current_a:.6f} A is above {max_a:.6f} A"
