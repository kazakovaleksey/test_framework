import allure
import pytest

from utils.connectivity.command import attach_command_result
from utils.connectivity.ping import (
    resolve_ping_target,
    run_ping_from_jump,
    validate_ping_success,
)
from utils.logger import logger
from utils.test_steps import assert_no_errors


@allure.feature("Ping targets")
@allure.story("Target availability from jump host")
@pytest.mark.multi_ping
def test_ping_target(jump, config, jump_iface_name, target_name, host):
    ping_target = resolve_ping_target(config, jump_iface_name, target_name, host)

    logger.info(
        "[%s -> %s] Ping %s from jump (%s), iface=%s",
        ping_target.jump_iface_name,
        ping_target.target_name,
        ping_target.host,
        jump.endpoint,
        ping_target.jump_ifname,
    )

    with allure.step(f"Ping {ping_target.host} from jump via {ping_target.jump_iface_name}"):
        result = run_ping_from_jump(jump, ping_target, count=10)
        logger.info("exit code: %s", result.exit_code)
        logger.info("stdout: %s", result.stdout.strip())
        if result.stderr:
            logger.warning("stderr: %s", result.stderr.strip())
        attach_command_result(result, "ping output")

    errors = validate_ping_success(ping_target, result)
    assert_no_errors(errors)
