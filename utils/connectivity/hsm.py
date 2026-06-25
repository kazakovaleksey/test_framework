from utils.connectivity.command import run_command_marker_check
from utils.connectivity.models import CommandMarkerCheck, CommandResult


HSM_COMMAND = "cd /usr/bin && main2 07"
HSM_SUCCESS_MARKER = "Test ok"
HSM_CHECK = CommandMarkerCheck(
    command=HSM_COMMAND,
    success_marker=HSM_SUCCESS_MARKER,
    timeout=30,
    attachment_name="HSM main2 07 output",
    step_name="Run HSM self-test: cd /usr/bin && main2 07",
)


def check_hsm_available(jump, *, target_name: str, host: str) -> tuple[CommandResult, list[str]]:
    return run_command_marker_check(
        jump=jump,
        target_name=target_name,
        host=host,
        check=HSM_CHECK,
        description="HSM check",
    )
