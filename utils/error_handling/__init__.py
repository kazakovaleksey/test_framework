from .common import fail_test
from .interface_errors import (
    InterfaceError,
    classify_interface_error,
    fail_interface_error,
    fail_ssh_error,
    assert_interface_up
)
from .host_errors import (
    HostError,
    classify_host_state_tuple,
    classify_ssh_exception,
    fail_host_error,
    assert_host_reachable,
    assert_host_unreachable,
)

__all__ = [
    "fail_test",
    "InterfaceError",
    "classify_interface_error",
    "fail_interface_error",
    "fail_ssh_error",
    "HostError",
    "classify_host_state_tuple",  # вместо classify_host_state
    "classify_ssh_exception",
    "fail_host_error",
    "assert_host_reachable",
    "assert_host_unreachable",
]