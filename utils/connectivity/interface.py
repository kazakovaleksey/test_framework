import allure

from utils.connectivity.models import Interface
from utils.error_handling import assert_interface_up
from utils.network import CommandResult, show_interface


def get_interface_status(target_ssh, interface: Interface) -> CommandResult:
    return show_interface(target_ssh, interface.ifname)


def attach_interface_status(result: CommandResult, name: str = "ip link output") -> None:
    allure.attach(
        result.output,
        name=name,
        attachment_type=allure.attachment_type.TEXT,
    )


def validate_interface_is_up(interface: Interface, result: CommandResult, *, target_ssh=None) -> None:
    assert_interface_up(
        interface.ifname,
        result,
        target_ssh=target_ssh,
    )
