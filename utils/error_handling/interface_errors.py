from enum import Enum

from utils.error_handling.common import fail_test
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


def _get_endpoint(obj):
    return getattr(obj, "target_endpoint", None) or getattr(obj, "host", None) or "unknown"


def fail_interface_error(
    ifname: str,
    reason: InterfaceError,
    details: str = "",
    *,
    target_ssh=None,
):
    dump_fn = None
    if target_ssh is not None:
        endpoint = _get_endpoint(target_ssh)

        def dump_fn():
            dump_all_interfaces(
                target_ssh,
                target_endpoint=endpoint,
            )

    fail_test(
        "INTERFACE ERROR",
        f"Interface : {ifname}\nReason    : {reason}\nDetails   : {details}",
        dump_fn=dump_fn,
        summary=f"{ifname} {reason.value}",
    )


def fail_ssh_error(ifname: str, exc: BaseException, *, target_ssh=None):
    fail_interface_error(
        ifname,
        InterfaceError.SSH,
        repr(exc),
        target_ssh=target_ssh,
    )

def assert_interface_up(ifname: str, result: CommandResult, *, target_ssh=None):
    if result.returncode != 0:
        fail_interface_error(
            ifname,
            classify_interface_error(result),
            result.output,
            target_ssh=target_ssh,
        )

    if ",UP," not in result.output:
        fail_interface_error(
            ifname,
            InterfaceError.DOWN,
            f"interface is not UP\n{result.output}",
            target_ssh=target_ssh,
        )
