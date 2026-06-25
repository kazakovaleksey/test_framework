import allure

from utils.error_handling.host_errors import assert_host_reachable
from utils.logger import logger
from utils.connectivity.models import CommandMarkerCheck, CommandResult
from utils.ssh_command import ssh_command


def run_target_command(
    jump,
    host: str,
    command: str,
    timeout: int = 20,
    connect_timeout: int = 5,
) -> CommandResult:
    code, out, err = jump.run(
        ssh_command(
            user="root",
            host=host,
            remote_command=command,
            connect_timeout=connect_timeout,
        ),
        timeout=timeout,
    )
    return CommandResult(
        host=host,
        command=command,
        exit_code=code,
        stdout=out,
        stderr=err,
    )


def attach_command_result(result: CommandResult, name: str) -> None:
    allure.attach(
        result.format(),
        name=name,
        attachment_type=allure.attachment_type.TEXT,
    )


def validate_command_marker(
    *,
    target_name: str,
    result: CommandResult,
    success_marker: str,
    description: str = "command",
) -> list[str]:
    errors: list[str] = []

    if result.exit_code != 0:
        errors.append(
            f"[{target_name}] {description} failed with exit={result.exit_code}\n"
            f"{result.format()}"
        )

    if success_marker not in result.raw:
        errors.append(
            f"[{target_name}] {description} success marker '{success_marker}' not found\n"
            f"{result.format()}"
        )

    return errors


def run_command_marker_check(
    *,
    jump,
    target_name: str,
    host: str,
    check: CommandMarkerCheck,
    description: str,
) -> tuple[CommandResult, list[str]]:
    logger.info("[%s] %s on host=%s", target_name, description, host)

    with allure.step("Precheck: target host reachable"):
        assert_host_reachable(
            jump,
            host,
            timeout=10,
            target_ssh=jump,
            target_name=target_name,
        )

    with allure.step(check.step_name or f"Run {description}: {check.command}"):
        result = run_target_command(
            jump,
            host,
            check.command,
            timeout=check.timeout,
            connect_timeout=check.connect_timeout,
        )
        attach_command_result(result, check.attachment_name)
        logger.info(
            "[%s] %s exit=%s output=%r error=%r",
            target_name,
            description,
            result.exit_code,
            result.stdout.strip(),
            result.stderr.strip(),
        )

    errors = validate_command_marker(
        target_name=target_name,
        result=result,
        success_marker=check.success_marker,
        description=description,
    )
    if not errors:
        logger.info(
            "[%s] %s OK: marker %r found",
            target_name,
            description,
            check.success_marker,
        )
    return result, errors
