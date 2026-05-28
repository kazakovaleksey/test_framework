from enum import Enum

import pytest
from paramiko.ssh_exception import SSHException

from utils.logger import logger
from utils.network import CommandResult, dump_all_interfaces


class InterfaceError(str, Enum):
    NOT_FOUND = "interface does not exist"
    DOWN = "interface is DOWN"
    SSH = "ssh / connection error"


def classify_interface_error(result: CommandResult) -> InterfaceError:
    text = result.output.lower()
    if "does not exist" in text or "not found" in text:
        return InterfaceError.NOT_FOUND
    if result.returncode != 0:
        return InterfaceError.SSH
    return InterfaceError.DOWN


def fail_interface_error(
    ifname: str,
    reason: InterfaceError,
    details: str = "",
    *,
    target_ssh=None,
):
    if target_ssh is not None:
        dump_all_interfaces(
            target_ssh,
            target_endpoint=target_ssh.target_endpoint,
        )

    error_message = (
        "\n"
        "========================== INTERFACE ERROR ==========\n"
        f"Interface : {ifname}\n"
        f"Reason    : {reason}\n"
        f"Details   : {details}\n"
        "======================================================="
    )
    logger.error(error_message)
    pytest.fail(error_message)


def fail_ssh_error(ifname: str, exc: BaseException, *, target_ssh=None):
    if target_ssh is not None:
        dump_all_interfaces(
            target_ssh,
            target_endpoint=target_ssh.target_endpoint,
        )
    fail_interface_error(
        ifname,
        InterfaceError.SSH,
        repr(exc),
        target_ssh=None,
    )
