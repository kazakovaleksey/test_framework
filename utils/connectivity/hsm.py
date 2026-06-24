from utils.connectivity.command import CommandResult, run_target_command


HSM_COMMAND = "cd /usr/bin && main2 07"
HSM_SUCCESS_MARKER = "Test ok"


def run_hsm_check(jump, host: str) -> CommandResult:
    return run_target_command(jump, host, HSM_COMMAND, timeout=30)


def validate_hsm_available(target_name: str, result: CommandResult) -> list[str]:
    errors: list[str] = []

    if result.exit_code != 0:
        errors.append(
            f"[{target_name}] HSM check command failed with exit={result.exit_code}\n"
            f"{result.format()}"
        )

    if HSM_SUCCESS_MARKER not in result.raw:
        errors.append(
            f"[{target_name}] HSM success marker '{HSM_SUCCESS_MARKER}' not found\n"
            f"{result.format()}"
        )

    return errors
